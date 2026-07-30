"""Tests for SessionHistoryReader — checkpointer-agnostic thread enumeration.

Uses lightweight fake checkpointers/tuples (no real SqliteSaver needed) to cover
thread listing, message extraction, preview/timestamp derivation, deletion paths,
and the sync/async fallbacks.
"""

from __future__ import annotations

from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage

from mini_opencode.services.session_history import SessionHistoryReader


def _tuple(thread_id: str, messages=None, ts: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        config={"configurable": {"thread_id": thread_id}},
        checkpoint={
            "channel_values": {"messages": messages or []},
            "ts": ts,
        },
    )


class _ListCheckpointer:
    def __init__(self, tuples: list) -> None:
        self._tuples = tuples

    def list(self, config):
        return iter(self._tuples)


class TestListThreads:
    def test_distinct_threads_newest_first(self) -> None:
        reader = SessionHistoryReader(_ListCheckpointer([
            _tuple("t1", [HumanMessage(content="first task")]),
            _tuple("t2", [HumanMessage(content="second task")]),
            _tuple("t1", [HumanMessage(content="dup")]),  # duplicate thread
        ]))
        threads = reader.list_threads()
        ids = [t.thread_id for t in threads]
        assert ids == ["t1", "t2"]  # deduped

    def test_limit_respected(self) -> None:
        reader = SessionHistoryReader(_ListCheckpointer([
            _tuple(f"t{i}", [HumanMessage(content=f"q{i}")]) for i in range(10)
        ]))
        assert len(reader.list_threads(limit=3)) == 3

    def test_no_list_method_returns_empty(self) -> None:
        reader = SessionHistoryReader(SimpleNamespace())
        assert reader.list_threads() == []

    def test_preview_from_human_message(self) -> None:
        reader = SessionHistoryReader(_ListCheckpointer([
            _tuple("t1", [AIMessage(content="ai"), HumanMessage(content="the user goal")]),
        ]))
        assert reader.list_threads()[0].preview.startswith("the user goal")

    def test_preview_truncates_long(self) -> None:
        reader = SessionHistoryReader(_ListCheckpointer([
            _tuple("t1", [HumanMessage(content="x" * 100)]),
        ]))
        assert reader.list_threads()[0].preview.endswith("...")

    def test_preview_multimodal(self) -> None:
        reader = SessionHistoryReader(_ListCheckpointer([
            _tuple("t1", [HumanMessage(content=[{"type": "text", "text": "img task"}])]),
        ]))
        assert "img task" in reader.list_threads()[0].preview

    def test_no_user_message_preview(self) -> None:
        reader = SessionHistoryReader(_ListCheckpointer([
            _tuple("t1", [AIMessage(content="only ai")]),
        ]))
        assert reader.list_threads()[0].preview == "(no user message)"


class TestGetMessages:
    def test_extracts_messages(self) -> None:
        msgs = [HumanMessage(content="hi"), AIMessage(content="hello")]

        class _CP:
            def get_tuple(self, config):
                return _tuple("t1", msgs)

        reader = SessionHistoryReader(_CP())
        out = reader.get_messages("t1")
        assert len(out) == 2

    def test_missing_tuple_returns_empty(self) -> None:
        class _CP:
            def get_tuple(self, config):
                return None

        assert SessionHistoryReader(_CP()).get_messages("t1") == []

    def test_get_tuple_error_returns_empty(self) -> None:
        class _CP:
            def get_tuple(self, config):
                raise RuntimeError("db error")

        assert SessionHistoryReader(_CP()).get_messages("t1") == []


class TestDelete:
    def test_delete_via_delete_thread(self) -> None:
        calls = []

        class _CP:
            def delete_thread(self, tid):
                calls.append(tid)

        assert SessionHistoryReader(_CP()).delete_thread("t1") is True
        assert calls == ["t1"]

    def test_delete_error_returns_false(self) -> None:
        class _CP:
            def delete_thread(self, tid):
                raise RuntimeError("fail")

        assert SessionHistoryReader(_CP()).delete_thread("t1") is False

    def test_fallback_delete_from_storage(self) -> None:
        cp = SimpleNamespace(storage={("t1", "x"): 1, ("t2", "y"): 2})
        reader = SessionHistoryReader(cp)
        assert reader.delete_thread("t1") is True
        assert all(k[0] != "t1" for k in cp.storage)

    def test_fallback_no_storage_returns_false(self) -> None:
        assert SessionHistoryReader(SimpleNamespace()).delete_thread("t1") is False


class TestAsync:
    async def test_alist_falls_back_to_sync(self) -> None:
        reader = SessionHistoryReader(_ListCheckpointer([
            _tuple("t1", [HumanMessage(content="q")]),
        ]))
        threads = await reader.alist_threads()
        assert [t.thread_id for t in threads] == ["t1"]

    async def test_aget_messages_uses_aget_tuple(self) -> None:
        msgs = [HumanMessage(content="hi")]

        class _CP:
            async def aget_tuple(self, config):
                return _tuple("t1", msgs)

        out = await SessionHistoryReader(_CP()).aget_messages("t1")
        assert len(out) == 1

    async def test_adelete_thread(self) -> None:
        class _CP:
            async def adelete_thread(self, tid):
                return None

        assert await SessionHistoryReader(_CP()).adelete_thread("t1") is True


class TestTimestamp:
    def test_created_at_from_ts(self) -> None:
        reader = SessionHistoryReader(_ListCheckpointer([
            _tuple("t1", [HumanMessage(content="q")], ts="2026-07-30T12:34:56.789"),
        ]))
        assert reader.list_threads()[0].created_at == "2026-07-30 12:34:56"
