"""Session lifecycle manager — the single source of truth for session state.

Orchestrates three persistence backends transparently:
1. **SqliteSaver** (LangGraph checkpoint) — survives restarts, holds full agent state
2. **HistoryManager** (JSON) — message archives for listing/preview
3. **last_session marker** — remembers which session to auto-resume

No UI dependencies. Purely a data/service layer component.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import aiosqlite
from langchain_core.messages import (
    AnyMessage,
    HumanMessage,
)
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from mini_opencode.logging_config import get_logger
from mini_opencode.models.ids import SessionId, generate_session_id
from mini_opencode.models.project_paths import ProjectPaths
from mini_opencode.models.session import Session

_log = get_logger(__name__)


class SessionManager:
    """Manages the full session lifecycle: create, save, load, clear, list.

    This is the **only** place that knows about checkpointer internals,
    session ID resolution, and persistence markers. All other components
    interact with sessions exclusively through this manager.

    Usage::

        session = SessionManager(project_root)
        await session.init(auto_resume=True)

        # Pass the checkpointer to agent creation
        agent = create_coding_agent(checkpointer=session.checkpointer)

        # Save current state after each turn
        await session.save_state(agent)

        # On restart: if session.is_resuming, load messages
        if session.is_resuming:
            messages = await session.load_messages(agent)
    """

    def __init__(self, project_root: str | Path) -> None:
        """Initialize the session manager.

        Args:
            project_root: Absolute path to the project directory.
        """
        from mini_opencode.services.history_manager import HistoryManager  # deferred to avoid circular import

        self._project_root = Path(project_root).resolve()
        self._paths = ProjectPaths.from_root(self._project_root)
        self._checkpointer: AsyncSqliteSaver | None = None
        self._history = HistoryManager(self._paths.history_dir)
        self._session: Session = Session(
            id="",
            project_root=str(self._project_root),
        )

    # -- Public properties -------------------------------------------------

    @property
    def checkpointer(self) -> AsyncSqliteSaver | None:
        """The shared SqliteSaver instance (None before ``init()``)."""
        return self._checkpointer

    @property
    def session(self) -> Session:
        """The current Session object."""
        return self._session

    @property
    def session_id(self) -> SessionId:
        """Current session / LangGraph thread ID (backward-compatible shortcut)."""
        return self._session.id

    @property
    def is_resuming(self) -> bool:
        """True when this startup reused a previous session ID."""
        return self._session.is_resuming

    # -- Lifecycle ---------------------------------------------------------

    async def init(self, auto_resume: bool = True) -> None:
        """Initialize storage backends and determine the session ID.

        Must be called once before any other method.  Idempotent —
        the checkpointer is only created on the first call.

        Args:
            auto_resume: If True and a previous session marker exists,
                reuse that session ID (enabling conversation continuity).
        """
        # 1. Initialize checkpointer (once)
        if self._checkpointer is None:
            self._paths.ensure_dirs()
            conn = await aiosqlite.connect(str(self._paths.checkpoints_db))
            self._checkpointer = AsyncSqliteSaver(conn)
            _log.info("checkpointer_initialized", db_path=str(self._paths.checkpoints_db))

        # 2. Resolve session
        resolved_id = self._resolve_session_id(auto_resume)
        self._session = Session(
            id=resolved_id,
            project_root=str(self._project_root),
            is_resuming=auto_resume and self._read_last_session_id() is not None,
        )
        _log.info(
            "session_resolved",
            session_id=self._session.id,
            is_resuming=self._session.is_resuming,
        )

    async def save_state(self, agent: Any) -> None:
        """Persist the current agent state to both backends.

        Extracts messages from the agent's checkpointer (SqliteSaver)
        and saves them as JSON via HistoryManager.  Also updates the
        ``last_session.txt`` marker so the session can be auto-resumed.

        Args:
            agent: A LangGraph compiled graph with ``aget_state()``.
        """
        config = self._session.config
        try:
            state = await agent.aget_state(config)
            if state and hasattr(state, "values"):
                messages = state.values.get("messages", [])
                if messages:
                    self._extract_title_from_messages(messages)
                    self._session.updated_at = datetime.now()
                    self._history.save_session(
                        messages, self._session.id, project_root=self._project_root
                    )
        except Exception as e:
            _log.warning(
                "save_state_failed",
                error=str(e),
                session_id=self._session.id,
            )

        # Always persist the last session marker
        self._write_last_session_id(self._session.id)

    async def archive_before_compression(self, messages: list[AnyMessage]) -> None:
        """Archive complete messages to disk before context compression.

        Called by MemoryMiddleware.abefore_agent when compression is about
        to happen.  Saves a snapshot of the full message list so it can be
        restored later for UI display or recovery.

        Args:
            messages: The complete message list before compression.
        """
        if not messages:
            return
        try:
            self._history.archive_messages(
                messages,
                self._session.id,
                project_root=self._project_root,
            )
            _log.info(
                "pre_compression_archive_saved",
                session_id=self._session.id,
                message_count=len(messages),
            )
        except Exception as e:
            _log.warning(
                "pre_compression_archive_failed",
                error=str(e),
                session_id=self._session.id,
            )

    async def load_messages(self, agent: Any) -> list[AnyMessage]:
        """Load messages for the current session.

        **Priority order**:
        1. Pre-compression archive (complete messages before compression)
        2. SqliteSaver checkpointer (survives restarts, may be compressed)
        3. HistoryManager JSON archive (fallback if checkpointer is lost)

        Args:
            agent: A LangGraph compiled graph with ``aget_state()``.

        Returns:
            The message list (may be empty if no state exists).
        """
        config = self._session.config

        # 1. Priority: pre-compression archive (full messages)
        try:
            archive = self._history.load_archive(self._session.id)
            if archive:
                _log.info(
                    "session_loaded",
                    session_id=self._session.id,
                    message_count=len(archive),
                    source="pre_compression_archive",
                )
                return archive
        except Exception as e:
            _log.debug("archive_load_failed", error=str(e))

        # 2. Fallback: checkpointer (may contain compressed messages)
        try:
            state = await agent.aget_state(config)
            if state and hasattr(state, "values"):
                messages: list[AnyMessage] = state.values.get("messages", [])
                if messages:
                    _log.info(
                        "session_loaded",
                        session_id=self._session.id,
                        message_count=len(messages),
                        source="checkpointer",
                    )
                    return messages
        except Exception as e:
            _log.debug("checkpointer_load_failed", error=str(e))

        # 3. Fallback: JSON history
        try:
            messages = self._history.load_session(self._session.id)
            if messages:
                _log.info(
                    "session_loaded",
                    session_id=self._session.id,
                    message_count=len(messages),
                    source="history_json",
                )
                return messages
        except FileNotFoundError:
            _log.debug("history_file_not_found", session_id=self._session.id)
        except Exception as e:
            _log.warning("history_load_failed", error=str(e))

        return []

    def start_new_session(self) -> SessionId:
        """Generate a fresh session ID and clear the auto-resume marker.

        Returns:
            The new session ID.
        """
        old_id = self._session.id
        self._session = Session(
            id=generate_session_id(),
            project_root=str(self._project_root),
        )
        self._clear_last_session_id()
        _log.info("session_new", old_id=old_id, new_id=self._session.id)
        return self._session.id

    def list_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        """List available sessions for the current project.

        Delegates to HistoryManager for JSON-based listing (fast, no
        checkpointer decoding needed).

        Returns:
            List of session dicts with keys: id, path, timestamp, preview.
        """
        return self._history.list_sessions(project_root=self._project_root)

    # -- Checkpointer lifecycle --------------------------------------------

    async def close(self) -> None:
        """Close the checkpointer database connection."""
        if self._checkpointer and hasattr(self._checkpointer, "conn"):
            try:
                await self._checkpointer.conn.close()
            except Exception:
                pass

    # -- Private: session ID resolution ------------------------------------

    def _resolve_session_id(self, auto_resume: bool) -> SessionId:
        """Determine which session ID to use.

        If auto_resume is enabled and a last_session marker exists,
        reuse that ID.  Otherwise generate a new timestamp-based ID.
        """
        if auto_resume:
            last_id = self._read_last_session_id()
            if last_id:
                return last_id

        return generate_session_id()

    # -- Private: last_session marker I/O ----------------------------------

    def _read_last_session_id(self) -> str | None:
        if not self._paths.last_session_file.exists():
            return None
        content = self._paths.last_session_file.read_text(encoding="utf-8").strip()
        return content if content else None

    def _write_last_session_id(self, session_id: SessionId) -> None:
        self._paths.last_session_file.write_text(session_id.strip(), encoding="utf-8")

    def _clear_last_session_id(self) -> None:
        if self._paths.last_session_file.exists():
            self._paths.last_session_file.unlink()

    def _extract_title_from_messages(self, messages: list[AnyMessage]) -> None:
        """Extract a human-readable title from the first HumanMessage.

        Only sets the title if it is currently empty.
        """
        if self._session.title:
            return
        for msg in messages:
            if isinstance(msg, HumanMessage):
                content = msg.content
                if isinstance(content, list):
                    # Multimodal: take the first text segment
                    for part in content:
                        if isinstance(part, dict) and "text" in part:
                            content = part["text"]
                            break
                text = str(content).strip().splitlines()[0] if content else ""
                self._session.title = text[:80] + ("..." if len(text) > 80 else "") or ""
                return
