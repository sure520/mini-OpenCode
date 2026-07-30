"""Lifecycle tests for SessionManager — init/save/load/archive/list/title/close.

Complements ``test_session_manager.py`` (which only covers the private
last-session marker helpers) by exercising the async persistence flow with a
temporary ``APP_HOME`` and fake agent objects.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from mini_opencode.models.session import Session
from mini_opencode.services.session_manager import SessionManager


@pytest.fixture
def sm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SessionManager:
    import mini_opencode.models.project_paths as pp

    monkeypatch.setattr(pp, "APP_HOME", tmp_path / ".mini-opencode")
    manager = SessionManager(tmp_path / "proj")
    manager._session = Session(id="20260101_120000", project_root=str(tmp_path / "proj"))
    return manager


def _agent_with_messages(messages: list) -> SimpleNamespace:
    async def aget_state(_config):  # noqa: ANN001
        return SimpleNamespace(values={"messages": messages})

    return SimpleNamespace(aget_state=aget_state)


def _agent_raising() -> SimpleNamespace:
    async def aget_state(_config):  # noqa: ANN001
        raise RuntimeError("checkpointer unavailable")

    return SimpleNamespace(aget_state=aget_state)


class TestInit:
    async def test_init_creates_checkpointer(self, sm: SessionManager) -> None:
        await sm.init(auto_resume=False)
        assert sm.checkpointer is not None
        await sm.close()

    async def test_init_is_idempotent_for_checkpointer(self, sm: SessionManager) -> None:
        await sm.init(auto_resume=False)
        first = sm.checkpointer
        await sm.init(auto_resume=False)
        assert sm.checkpointer is first
        await sm.close()

    async def test_init_resumes_from_marker(self, sm: SessionManager) -> None:
        sm._paths.ensure_dirs()
        sm._write_last_session_id("20259999_000000")
        await sm.init(auto_resume=True)
        assert sm.session_id == "20259999_000000"
        assert sm.is_resuming
        await sm.close()


class TestSaveState:
    async def test_save_state_persists_messages_and_marker(self, sm: SessionManager) -> None:
        sm._paths.ensure_dirs()
        agent = _agent_with_messages([HumanMessage(content="hello world"), AIMessage(content="hi")])
        await sm.save_state(agent)
        assert sm._read_last_session_id() == "20260101_120000"
        # Message archive should be listable
        assert any(s["id"] == "20260101_120000" for s in sm.list_sessions())

    async def test_save_state_sets_title(self, sm: SessionManager) -> None:
        sm._paths.ensure_dirs()
        agent = _agent_with_messages([HumanMessage(content="build a parser\nsecond line")])
        await sm.save_state(agent)
        assert sm.session.title.startswith("build a parser")

    async def test_save_state_survives_agent_error(self, sm: SessionManager) -> None:
        sm._paths.ensure_dirs()
        await sm.save_state(_agent_raising())
        # Marker is still written even when state extraction fails
        assert sm._read_last_session_id() == "20260101_120000"

    async def test_save_state_no_messages_no_history(self, sm: SessionManager) -> None:
        sm._paths.ensure_dirs()
        await sm.save_state(_agent_with_messages([]))
        assert sm.list_sessions() == []


class TestLoadMessages:
    async def test_load_prefers_archive(self, sm: SessionManager) -> None:
        sm._paths.ensure_dirs()
        sm._history.archive_messages([HumanMessage(content="archived")], sm.session_id)
        # Checkpointer returns different content — archive must win
        agent = _agent_with_messages([HumanMessage(content="from-checkpoint")])
        loaded = await sm.load_messages(agent)
        assert any("archived" in str(m.content) for m in loaded)

    async def test_load_from_checkpointer_when_no_archive(self, sm: SessionManager) -> None:
        sm._paths.ensure_dirs()
        agent = _agent_with_messages([HumanMessage(content="from-checkpoint")])
        loaded = await sm.load_messages(agent)
        assert any("from-checkpoint" in str(m.content) for m in loaded)

    async def test_load_from_history_json_fallback(self, sm: SessionManager) -> None:
        sm._paths.ensure_dirs()
        sm._history.save_session([HumanMessage(content="from-json")], sm.session_id)
        agent = _agent_with_messages([])  # checkpointer empty
        loaded = await sm.load_messages(agent)
        assert any("from-json" in str(m.content) for m in loaded)

    async def test_load_returns_empty_when_nothing(self, sm: SessionManager) -> None:
        sm._paths.ensure_dirs()
        loaded = await sm.load_messages(_agent_with_messages([]))
        assert loaded == []


class TestArchiveBeforeCompression:
    async def test_archive_before_compression_writes(self, sm: SessionManager) -> None:
        sm._paths.ensure_dirs()
        await sm.archive_before_compression([HumanMessage(content="pre-compress")])
        restored = sm._history.load_archive(sm.session_id)
        assert any("pre-compress" in str(m.content) for m in restored)

    async def test_archive_before_compression_ignores_empty(self, sm: SessionManager) -> None:
        sm._paths.ensure_dirs()
        await sm.archive_before_compression([])
        assert sm._history.load_archive(sm.session_id) == []


class TestTitleExtraction:
    def test_multimodal_title(self, sm: SessionManager) -> None:
        msg = HumanMessage(content=[{"type": "text", "text": "multimodal task"}, {"type": "image"}])
        sm._extract_title_from_messages([msg])
        assert sm.session.title == "multimodal task"

    def test_title_not_overwritten(self, sm: SessionManager) -> None:
        sm._session.title = "existing"
        sm._extract_title_from_messages([HumanMessage(content="new")])
        assert sm.session.title == "existing"

    def test_long_title_truncated(self, sm: SessionManager) -> None:
        sm._extract_title_from_messages([HumanMessage(content="x" * 200)])
        assert sm.session.title.endswith("...")
        assert len(sm.session.title) <= 83


class TestClose:
    async def test_close_without_checkpointer(self, sm: SessionManager) -> None:
        await sm.close()  # no checkpointer yet — must not raise

    async def test_close_after_init(self, sm: SessionManager) -> None:
        await sm.init(auto_resume=False)
        await sm.close()
