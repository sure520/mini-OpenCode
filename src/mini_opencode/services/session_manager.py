"""Session lifecycle manager — the single source of truth for session state.

Orchestrates three persistence backends transparently:
1. **SqliteSaver** (LangGraph checkpoint) — survives restarts, holds full agent state
2. **HistoryManager** (JSON) — message archives for listing/preview
3. **last_session marker** — remembers which session to auto-resume

No UI dependencies. Purely a data/service layer component.
"""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

import aiosqlite
from langchain_core.messages import (
    AnyMessage,
    BaseMessage,
    message_to_dict,
    messages_from_dict,
)
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from mini_opencode.logging_config import get_logger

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

    CHECKPOINT_DIR = Path.home() / ".mini-opencode"
    CHECKPOINT_DB = CHECKPOINT_DIR / "checkpoints.db"
    LAST_SESSION_FILE = CHECKPOINT_DIR / "last_session.txt"

    def __init__(self, project_root: str | Path) -> None:
        """Initialize the session manager.

        Args:
            project_root: Absolute path to the project directory.
        """
        from mini_opencode.cli.history import HistoryManager  # deferred to avoid circular import

        self._project_root = Path(project_root).resolve()
        self._checkpointer: AsyncSqliteSaver | None = None
        self._history = HistoryManager()
        self._history.configure_project_dir(self._project_root)
        self._session_id: str = ""
        self._is_resuming: bool = False

    # -- Public properties -------------------------------------------------

    @property
    def checkpointer(self) -> AsyncSqliteSaver | None:
        """The shared SqliteSaver instance (None before ``init()``)."""
        return self._checkpointer

    @property
    def session_id(self) -> str:
        """Current session / LangGraph thread ID."""
        return self._session_id

    @property
    def is_resuming(self) -> bool:
        """True when this startup reused a previous session ID."""
        return self._is_resuming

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
            self.CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
            conn = await aiosqlite.connect(str(self.CHECKPOINT_DB))
            self._checkpointer = AsyncSqliteSaver(conn)
            _log.info("checkpointer_initialized", db_path=str(self.CHECKPOINT_DB))

        # 2. Resolve session ID
        self._session_id = self._resolve_session_id(auto_resume)
        _log.info(
            "session_resolved",
            session_id=self._session_id,
            is_resuming=self._is_resuming,
        )

    async def save_state(self, agent: Any) -> None:
        """Persist the current agent state to both backends.

        Extracts messages from the agent's checkpointer (SqliteSaver)
        and saves them as JSON via HistoryManager.  Also updates the
        ``last_session.txt`` marker so the session can be auto-resumed.

        Args:
            agent: A LangGraph compiled graph with ``aget_state()``.
        """
        config = {"configurable": {"thread_id": self._session_id}}
        try:
            state = await agent.aget_state(config)
            if state and hasattr(state, "values"):
                messages = state.values.get("messages", [])
                if messages:
                    self._history.save_session(
                        messages, self._session_id, project_root=self._project_root
                    )
        except Exception:
            pass

        # Always persist the last session marker
        self._write_last_session_id(self._session_id)

    async def load_messages(self, agent: Any) -> list[AnyMessage]:
        """Load messages for the current session.

        **Primary**: Reads from the SqliteSaver checkpointer (survives
        restarts, always consistent with agent state).

        **Fallback**: Reads from HistoryManager JSON archive (useful if
        the checkpointer was recreated or the DB was lost).

        Args:
            agent: A LangGraph compiled graph with ``aget_state()``.

        Returns:
            The message list (may be empty if no state exists).
        """
        config = {"configurable": {"thread_id": self._session_id}}

        # Primary: checkpointer
        try:
            state = await agent.aget_state(config)
            if state and hasattr(state, "values"):
                messages: list[AnyMessage] = state.values.get("messages", [])
                if messages:
                    _log.info(
                        "session_loaded",
                        session_id=self._session_id,
                        message_count=len(messages),
                        source="checkpointer",
                    )
                    return messages
        except Exception as e:
            _log.debug("checkpointer_load_failed", error=str(e))

        # Fallback: JSON history
        try:
            messages = self._history.load_session(self._session_id)
            if messages:
                _log.info(
                    "session_loaded",
                    session_id=self._session_id,
                    message_count=len(messages),
                    source="history_json",
                )
                return messages
        except FileNotFoundError:
            _log.debug("history_file_not_found", session_id=self._session_id)
        except Exception as e:
            _log.warning("history_load_failed", error=str(e))

        return []

    def start_new_session(self) -> str:
        """Generate a fresh session ID and clear the auto-resume marker.

        Returns:
            The new session ID.
        """
        old_id = self._session_id
        self._session_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self._is_resuming = False
        self._clear_last_session_id()
        _log.info("session_new", old_id=old_id, new_id=self._session_id)
        return self._session_id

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

    def _resolve_session_id(self, auto_resume: bool) -> str:
        """Determine which session ID to use.

        If auto_resume is enabled and a last_session marker exists,
        reuse that ID.  Otherwise generate a new timestamp-based ID.
        """
        if auto_resume:
            last_id = self._read_last_session_id()
            if last_id:
                self._is_resuming = True
                return last_id

        return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    # -- Private: last_session marker I/O ----------------------------------

    def _read_last_session_id(self) -> str | None:
        if not self.LAST_SESSION_FILE.exists():
            return None
        content = self.LAST_SESSION_FILE.read_text(encoding="utf-8").strip()
        return content if content else None

    def _write_last_session_id(self, session_id: str) -> None:
        self.LAST_SESSION_FILE.write_text(session_id.strip(), encoding="utf-8")

    def _clear_last_session_id(self) -> None:
        if self.LAST_SESSION_FILE.exists():
            self.LAST_SESSION_FILE.unlink()
