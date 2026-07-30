"""Tests for HistoryManager — session save/load/list and pre-compression archive."""

from __future__ import annotations

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from mini_opencode.services.history_manager import HistoryManager


@pytest.fixture
def manager(tmp_path: Path) -> HistoryManager:
    return HistoryManager(tmp_path / "history")


def _msgs() -> list:
    return [HumanMessage(content="implement feature X"), AIMessage(content="done")]


class TestSaveLoad:
    def test_save_and_load_roundtrip(self, manager: HistoryManager) -> None:
        manager.save_session(_msgs(), session_id="s1")
        loaded = manager.load_session("s1")
        assert len(loaded) == 2
        assert isinstance(loaded[0], HumanMessage)

    def test_save_auto_session_id(self, manager: HistoryManager) -> None:
        path = manager.save_session(_msgs())
        assert path.endswith(".json")

    def test_load_missing_raises(self, manager: HistoryManager) -> None:
        with pytest.raises(FileNotFoundError):
            manager.load_session("ghost")

    def test_save_records_project_root(self, manager: HistoryManager, tmp_path: Path) -> None:
        manager.save_session(_msgs(), session_id="s2", project_root=tmp_path)
        sessions = manager.list_sessions(project_root=tmp_path)
        assert any(s["id"] == "s2" for s in sessions)


class TestListSessions:
    def test_lists_saved_sessions(self, manager: HistoryManager) -> None:
        manager.save_session(_msgs(), session_id="a")
        manager.save_session(_msgs(), session_id="b")
        ids = {s["id"] for s in manager.list_sessions()}
        assert {"a", "b"} <= ids

    def test_preview_from_human(self, manager: HistoryManager) -> None:
        manager.save_session(_msgs(), session_id="s")
        session = next(s for s in manager.list_sessions() if s["id"] == "s")
        assert "feature X" in session["preview"]

    def test_project_root_filter_excludes_others(self, manager: HistoryManager, tmp_path: Path) -> None:
        manager.save_session(_msgs(), session_id="mine", project_root=tmp_path / "proj_a")
        manager.save_session(_msgs(), session_id="other", project_root=tmp_path / "proj_b")
        ids = {s["id"] for s in manager.list_sessions(project_root=tmp_path / "proj_a")}
        assert "mine" in ids
        assert "other" not in ids

    def test_empty_history_dir(self, tmp_path: Path) -> None:
        mgr = HistoryManager(tmp_path / "empty")
        assert mgr.list_sessions() == []


class TestArchive:
    def test_archive_and_load_latest(self, manager: HistoryManager) -> None:
        manager.archive_messages(_msgs(), session_id="s1")
        loaded = manager.load_archive("s1")
        assert len(loaded) == 2

    def test_archive_merges_rounds(self, manager: HistoryManager, tmp_path: Path) -> None:
        manager.archive_messages([HumanMessage(content="round1")], session_id="s1")
        manager.archive_messages(
            [HumanMessage(content="round2"), AIMessage(content="r2")], session_id="s1"
        )
        # latest round returned
        loaded = manager.load_archive("s1")
        assert any("round2" in str(m.content) for m in loaded)

    def test_load_archive_missing_returns_empty(self, manager: HistoryManager) -> None:
        assert manager.load_archive("none") == []


class TestPreview:
    def test_no_human_message(self, manager: HistoryManager) -> None:
        assert manager._get_preview([{"type": "ai", "data": {"content": "x"}}]) == "No human message"

    def test_truncates_long(self, manager: HistoryManager) -> None:
        preview = manager._get_preview([{"type": "human", "data": {"content": "y" * 100}}])
        assert preview.endswith("...")


class TestDirFallback:
    def test_creates_history_dir(self, tmp_path: Path) -> None:
        d = tmp_path / "nested" / "history"
        HistoryManager(d)
        assert d.exists()
        assert (d / "archive").exists()
