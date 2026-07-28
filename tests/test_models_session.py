"""Tests for models/session.py — Session and SessionEntry data models."""

from datetime import datetime

from mini_opencode.models.ids import SessionId
from mini_opencode.models.session import Session, SessionEntry


class TestSession:
    """Tests for the Session dataclass."""

    def test_default_values(self) -> None:
        s = Session(id="20260101_120000")
        assert s.id == "20260101_120000"
        assert s.title == ""
        assert s.project_root == ""
        assert s.is_resuming is False
        assert s.is_pinned is False
        assert isinstance(s.created_at, datetime)
        assert isinstance(s.updated_at, datetime)

    def test_full_construction(self) -> None:
        now = datetime.now()
        s = Session(
            id="20260101_120000",
            title="Test session",
            project_root="/tmp/project",
            created_at=now,
            updated_at=now,
            is_resuming=True,
            is_pinned=True,
        )
        assert s.title == "Test session"
        assert s.project_root == "/tmp/project"
        assert s.is_resuming is True
        assert s.is_pinned is True

    def test_thread_id_equals_id(self) -> None:
        s = Session(id="20260101_120000")
        assert s.thread_id == s.id

    def test_config_generates_langgraph_format(self) -> None:
        s = Session(id="20260101_120000")
        config = s.config
        assert config == {"configurable": {"thread_id": "20260101_120000"}}

    def test_to_dict_roundtrip(self) -> None:
        now = datetime.now()
        s = Session(
            id="20260101_120000",
            title="Roundtrip test",
            project_root="/tmp",
            created_at=now,
            updated_at=now,
            is_resuming=True,
            is_pinned=False,
        )
        d = s.to_dict()
        assert d["id"] == "20260101_120000"
        assert d["title"] == "Roundtrip test"
        assert d["is_resuming"] is True
        assert d["is_pinned"] is False

    def test_from_dict_roundtrip(self) -> None:
        now = datetime.now()
        original = Session(
            id="20260101_120000",
            title="Roundtrip",
            project_root="/tmp",
            created_at=now,
            updated_at=now,
            is_resuming=False,
            is_pinned=True,
        )
        restored = Session.from_dict(original.to_dict())
        assert restored.id == original.id
        assert restored.title == original.title
        assert restored.project_root == original.project_root
        assert restored.is_resuming == original.is_resuming
        assert restored.is_pinned == original.is_pinned

    def test_from_dict_handles_missing_fields(self) -> None:
        data = {"id": "20260101_120000"}
        s = Session.from_dict(data)
        assert s.title == ""
        assert s.project_root == ""
        assert s.is_resuming is False
        assert s.is_pinned is False

    def test_from_dict_handles_iso_timestamps(self) -> None:
        data = {
            "id": "20260101_120000",
            "created_at": "2026-01-01T12:00:00",
            "updated_at": "2026-01-01T13:00:00",
        }
        s = Session.from_dict(data)
        assert s.created_at.year == 2026
        assert s.updated_at.hour == 13


class TestSessionEntry:
    """Tests for the SessionEntry dataclass."""

    def test_construction(self) -> None:
        entry = SessionEntry(
            thread_id="20260101_120000",
            created_at="2026-01-01 12:00",
            preview="Hello world",
        )
        assert entry.thread_id == "20260101_120000"
        assert entry.created_at == "2026-01-01 12:00"
        assert entry.preview == "Hello world"

    def test_thread_id_is_session_id(self) -> None:
        entry = SessionEntry(
            thread_id="20260101_120000",
            created_at="2026-01-01 12:00",
            preview="Test",
        )
        # SessionId is str at runtime, but the semantic link is clear
        assert isinstance(entry.thread_id, str)
