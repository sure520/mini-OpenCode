"""Tests for middleware stack assembly (build_middleware_stack)."""

from __future__ import annotations

from langchain.agents.middleware.types import AgentMiddleware

from mini_opencode.agents.middleware.stack import (
    build_middleware_stack,
    collect_middleware_tools,
)


class AlphaMiddleware(AgentMiddleware):
    pass


class BetaMiddleware(AgentMiddleware):
    pass


class GammaMiddleware(AgentMiddleware):
    pass


class TailMiddleware(AgentMiddleware):
    pass


class FakeTool:
    def __init__(self, name: str) -> None:
        self.name = name


class ToolContributingMiddleware(AgentMiddleware):
    def __init__(self, tool_names: list[str]) -> None:
        self.tools = [FakeTool(n) for n in tool_names]


def test_empty_inputs() -> None:
    assert build_middleware_stack([], [], []) == []


def test_core_only_preserves_order() -> None:
    a, b = AlphaMiddleware(), BetaMiddleware()
    assert build_middleware_stack([a, b]) == [a, b]


def test_tail_always_last() -> None:
    a, t = AlphaMiddleware(), TailMiddleware()
    result = build_middleware_stack([a], [], [t])
    assert result == [a, t]


def test_same_name_replaces_in_place() -> None:
    a1, b = AlphaMiddleware(), BetaMiddleware()
    a2 = AlphaMiddleware()
    result = build_middleware_stack([a1, b], [a2])
    assert result == [a2, b]
    assert result[0] is a2


def test_new_name_appends_after_core() -> None:
    a, g = AlphaMiddleware(), GammaMiddleware()
    result = build_middleware_stack([a], [g])
    assert result == [a, g]


def test_new_custom_inserted_before_tail() -> None:
    a, g, t = AlphaMiddleware(), GammaMiddleware(), TailMiddleware()
    result = build_middleware_stack([a], [g], [t])
    assert result == [a, g, t]


def test_replace_and_append_combined() -> None:
    a1, b, t = AlphaMiddleware(), BetaMiddleware(), TailMiddleware()
    a2, g = AlphaMiddleware(), GammaMiddleware()
    result = build_middleware_stack([a1, b], [a2, g], [t])
    assert result == [a2, b, g, t]


def test_custom_does_not_replace_tail() -> None:
    a, t1 = AlphaMiddleware(), TailMiddleware()
    t2 = TailMiddleware()
    result = build_middleware_stack([a], [t2], [t1])
    # Tail 层不参与按名称替换，custom 中的同名中间件追加到 core 之后
    assert result == [a, t2, t1]


def test_core_input_not_mutated() -> None:
    a, b = AlphaMiddleware(), BetaMiddleware()
    core = [a, b]
    build_middleware_stack(core, [GammaMiddleware()], [TailMiddleware()])
    assert core == [a, b]


def test_multiple_same_name_customs_last_wins() -> None:
    a1 = AlphaMiddleware()
    a2, a3 = AlphaMiddleware(), AlphaMiddleware()
    result = build_middleware_stack([a1], [a2, a3])
    assert result == [a3]


def test_collect_middleware_tools() -> None:
    mw1 = ToolContributingMiddleware(["read", "write"])
    mw2 = AlphaMiddleware()
    mw3 = ToolContributingMiddleware(["grep"])
    tools = collect_middleware_tools([mw1, mw2, mw3])
    assert [t.name for t in tools] == ["read", "write", "grep"]


def test_collect_middleware_tools_empty() -> None:
    assert collect_middleware_tools([AlphaMiddleware(), BetaMiddleware()]) == []
