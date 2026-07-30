"""DeltaChannel performance benchmark and integration tests.

验证 CodingAgentState 的 messages 通道使用 DeltaChannel 后：
1. 编译图中 messages 通道类型正确、snapshot_frequency 生效
2. get_state 能正确重建消息列表
3. 100 轮对话的 checkpoint 累计体积呈线性增长（R² > 0.95）
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.channels.delta import DeltaChannel
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, MessagesState, StateGraph

from mini_opencode.agents.state import CodingAgentState, _messages_delta_reducer


def _build_graph(checkpointer: InMemorySaver, state_cls: type = CodingAgentState) -> Any:
    def chat(state: Any) -> dict[str, Any]:
        return {"messages": [AIMessage(content="reply " + "x" * 200)]}

    builder = StateGraph(state_cls)
    builder.add_node("chat", chat)
    builder.add_edge(START, "chat")
    return builder.compile(checkpointer=checkpointer)


def _config(thread_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread_id}}


def _linear_r2(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    sxx = sum((x - mean_x) ** 2 for x in xs)
    if sxx == 0:
        return 0.0
    slope = sxy / sxx
    intercept = mean_y - slope * mean_x
    ss_res = sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))
    ss_tot = sum((y - mean_y) ** 2 for y in ys)
    if ss_tot == 0:
        return 1.0
    return 1 - ss_res / ss_tot


class TestDeltaChannelIntegration:
    def test_messages_channel_is_delta(self) -> None:
        graph = _build_graph(InMemorySaver())
        channel = graph.channels.get("messages")
        assert isinstance(channel, DeltaChannel), (
            "messages 必须使用 DeltaChannel，使 checkpoint 增长为 O(N) 而非 O(N²)"
        )

    def test_snapshot_frequency_configured(self) -> None:
        graph = _build_graph(InMemorySaver())
        channel = graph.channels["messages"]
        freq = getattr(channel, "snapshot_frequency", None)
        assert freq == 50

    def test_messages_reconstructed_via_get_state(self) -> None:
        checkpointer = InMemorySaver()
        graph = _build_graph(checkpointer)
        config = _config("t-reconstruct")

        for i in range(3):
            graph.invoke({"messages": [HumanMessage(content=f"turn {i}")]}, config)

        state = graph.get_state(config)
        msgs = state.values["messages"]
        assert len(msgs) == 6  # 3 轮 × (Human + AI)
        assert sum(isinstance(m, HumanMessage) for m in msgs) == 3
        assert sum(isinstance(m, AIMessage) for m in msgs) == 3

    def test_full_messages_not_snapshotted_every_step(self) -> None:
        checkpointer = InMemorySaver()
        graph = _build_graph(checkpointer)
        config = _config("t-blob")

        for i in range(5):
            graph.invoke({"messages": [HumanMessage(content=f"turn {i}")]}, config)

        checkpoint = checkpointer.get(config)
        assert checkpoint is not None
        value = checkpoint["channel_values"].get("messages")
        # DeltaChannel 存储 sentinel/增量而非每步全量消息列表
        is_full_list = isinstance(value, list) and len(value) == 10
        assert not is_full_list, "messages 不应每步全量快照进 channel_values"


class TestDeltaReducer:
    def test_dedup_by_id(self) -> None:
        m1 = AIMessage(content="v1", id="m1")
        m1b = AIMessage(content="v2", id="m1")
        result = _messages_delta_reducer([m1], [[m1b]])
        assert len(result) == 1
        assert result[0].content == "v2"

    def test_append_without_id(self) -> None:
        m1 = AIMessage(content="a", id="m1")
        m2 = AIMessage(content="b")
        result = _messages_delta_reducer([m1], [[m2]])
        assert len(result) == 2

    def test_remove_message_tombstone(self) -> None:
        from langchain_core.messages import RemoveMessage

        m1 = AIMessage(content="a", id="m1")
        m2 = AIMessage(content="b", id="m2")
        result = _messages_delta_reducer([m1, m2], [[RemoveMessage(id="m1")]])
        assert [m.id for m in result] == ["m2"]

    def test_remove_all_messages_reset(self) -> None:
        from langchain_core.messages import RemoveMessage
        from langgraph.graph.message import REMOVE_ALL_MESSAGES

        m1 = AIMessage(content="a", id="m1")
        fresh = AIMessage(content="new", id="m9")
        result = _messages_delta_reducer(
            [m1], [[RemoveMessage(id=REMOVE_ALL_MESSAGES), fresh]]
        )
        assert [m.id for m in result] == ["m9"]

    def test_none_state_treated_as_empty(self) -> None:
        m1 = AIMessage(content="a", id="m1")
        result = _messages_delta_reducer(None, [[m1]])
        assert [m.id for m in result] == ["m1"]

    def test_raw_dict_coerced(self) -> None:
        result = _messages_delta_reducer(None, [[{"role": "user", "content": "hi"}]])
        assert len(result) == 1
        assert result[0].content == "hi"


class TestCheckpointGrowth:
    @staticmethod
    def _run_and_measure(state_cls: type, rounds: int) -> list[int]:
        """运行 N 轮对话，返回每个 checkpoint 的实际存储量（blob + writes）。"""
        checkpointer = InMemorySaver()
        graph = _build_graph(checkpointer, state_cls)
        config = _config(f"t-{state_cls.__name__}")

        for i in range(rounds):
            graph.invoke(
                {"messages": [HumanMessage(content=f"question {i} " + "y" * 100)]},
                config,
            )

        sizes: list[int] = []
        for t in sorted(checkpointer.list(config), key=lambda t: t.checkpoint["ts"]):
            size = len(str(t.checkpoint["channel_values"]))
            size += sum(len(str(w)) for w in (t.pending_writes or []))
            sizes.append(size)
        return sizes

    def test_checkpoint_growth_linear(self) -> None:
        """100 轮对话，剥离周期性全量快照后的增量存储应线性增长（R² > 0.95）。

        DeltaChannel 每 50 个 pregel step 做一次全量快照，快照步体积突增属
        预期行为；剥离快照步后剩余增量步的累计曲线应严格线性。
        """
        sizes = self._run_and_measure(CodingAgentState, rounds=100)
        median = sorted(sizes)[len(sizes) // 2]
        incremental = [s for s in sizes if s < median * 5]
        assert len(incremental) >= 90, "快照步应仅占少数（每 50 step 一次）"

        cumulative: list[float] = []
        total = 0.0
        for s in incremental:
            total += s
            cumulative.append(total)
        xs = [float(i + 1) for i in range(len(cumulative))]
        r2 = _linear_r2(xs, cumulative)
        assert r2 > 0.95, f"checkpoint 增量存储应线性增长，实测 R²={r2:.4f}"

    def test_delta_storage_far_below_full_snapshot(self) -> None:
        """DeltaChannel 总存储量应远低于全量快照基线（实测约 4%）。"""
        delta_total = sum(self._run_and_measure(CodingAgentState, rounds=60))
        full_total = sum(self._run_and_measure(MessagesState, rounds=60))
        ratio = delta_total / full_total
        assert ratio < 0.2, f"DeltaChannel 存储应不足全量基线 20%，实测 {ratio:.1%}"

    def test_per_step_size_bounded(self) -> None:
        """单步 checkpoint 写入体积不应随轮次线性膨胀（对比首尾均值）。"""
        sizes = self._run_and_measure(CodingAgentState, rounds=40)
        median = sorted(sizes)[len(sizes) // 2]
        incremental = [s for s in sizes if s < median * 5]

        head = sum(incremental[:10]) / 10
        tail = sum(incremental[-10:]) / 10
        # 全量快照模式下 tail/head 会接近 4 倍（40轮 vs 10轮），增量模式应远小于此
        assert tail < head * 2, f"单步写入体积疑似线性膨胀: head={head:.0f}, tail={tail:.0f}"
