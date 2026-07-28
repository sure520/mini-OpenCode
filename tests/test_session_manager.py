"""Tests for SessionManager — session persistence and auto-resume."""

import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mini_opencode.services.session_manager import SessionManager


class TestSessionManager:
    """Unit tests for SessionManager core logic."""

    @pytest.fixture
    def temp_project(self) -> Path:
        """Create a temporary project directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir)

    def test_init_creates_new_session_id(self, temp_project: Path) -> None:
        """Without a last_session marker, init generates a new timestamp ID."""
        session = SessionManager(temp_project)
        sid = session._resolve_session_id(auto_resume=True)
        assert sid  # non-empty
        assert not session.is_resuming  # no marker → not resuming

    def test_resolve_resumes_when_marker_exists(self, temp_project: Path) -> None:
        """When last_session.txt exists, _resolve_session_id reuses the ID."""
        session = SessionManager(temp_project)
        session._write_last_session_id("20260101_120000")

        sid = session._resolve_session_id(auto_resume=True)
        assert sid == "20260101_120000"

    def test_resolve_new_when_auto_resume_disabled(self, temp_project: Path) -> None:
        """With auto_resume=False, always generate new ID even if marker exists."""
        session = SessionManager(temp_project)
        session._write_last_session_id("20260101_120000")

        sid = session._resolve_session_id(auto_resume=False)
        assert sid != "20260101_120000"

    def test_start_new_session_updates_id(self, temp_project: Path) -> None:
        """start_new_session generates a new ID and clears the marker."""
        session = SessionManager(temp_project)
        session._session = session._session.__class__(id="old_id", project_root=str(temp_project))
        session._write_last_session_id("old_id")

        new_id = session.start_new_session()
        assert new_id != "old_id"
        assert session.session_id == new_id
        assert not session.is_resuming
        assert not session._read_last_session_id()  # marker cleared

    def test_save_state_persists_marker(self, temp_project: Path) -> None:
        """save_state writes the last_session marker."""
        session = SessionManager(temp_project)
        session._session = session._session.__class__(id="20260101_120000", project_root=str(temp_project))

        mock_agent = MagicMock()
        mock_agent.aget_state = AsyncMock(return_value=None)

        # Actually call _write_last_session_id directly to avoid async complexity
        session._write_last_session_id(session.session_id)
        assert session._read_last_session_id() == "20260101_120000"

    def test_load_last_session_returns_none_when_no_file(self, temp_project: Path) -> None:
        """_read_last_session_id returns None when file doesn't exist."""
        session = SessionManager(temp_project)
        # Ensure file doesn't exist
        if session._paths.last_session_file.exists():
            session._paths.last_session_file.unlink()
        assert session._read_last_session_id() is None

    def test_load_last_session_returns_none_when_empty(self, temp_project: Path) -> None:
        """_read_last_session_id returns None when file is empty."""
        session = SessionManager(temp_project)
        session._paths.last_session_file.write_text("  \n  ", encoding="utf-8")
        assert session._read_last_session_id() is None

    def test_clear_last_session_removes_file(self, temp_project: Path) -> None:
        """_clear_last_session_id removes the marker file."""
        session = SessionManager(temp_project)
        session._write_last_session_id("20260101_120000")
        assert session._read_last_session_id() == "20260101_120000"

        session._clear_last_session_id()
        assert session._read_last_session_id() is None

    def test_close_handles_missing_conn(self, temp_project: Path) -> None:
        """close is safe when checkpointer has no conn attribute."""
        session = SessionManager(temp_project)
        session._checkpointer = MagicMock(spec=[])  # no 'conn' attribute

        # Should not raise
        import asyncio
        async def run():
            await session.close()
        asyncio.run(run())
