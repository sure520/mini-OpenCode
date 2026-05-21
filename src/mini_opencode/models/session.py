"""Session data models — the authoritative representation of a session.

This module defines the core session data structures used across the
entire application, replacing the previous ad-hoc ``Dict[str, Any]``
and bare ``str`` session ID patterns.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .ids import SessionId, generate_session_id


@dataclass
class Session:
    """Core session data model — the single source of truth for session state.

    Attributes:
        id: The session identifier (equivalent to LangGraph ``thread_id``).
        project_root: Absolute path to the project directory.
        created_at: When the session was created.
        is_resuming: True when this session reuses a previous session ID.
    """

    id: SessionId
    project_root: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    is_resuming: bool = False

    # ---- Serialisation ----

    def to_dict(self) -> dict[str, Any]:
        """Convert session to dictionary representation."""
        return {
            "id": self.id,
            "project_root": self.project_root,
            "created_at": self.created_at.isoformat(),
            "is_resuming": self.is_resuming,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Session:
        """Create a Session from dictionary representation."""
        created_at = data.get("created_at")
        if isinstance(created_at, str):
            created_at = datetime.fromisoformat(created_at)
        elif created_at is None:
            created_at = datetime.now()
        return cls(
            id=data["id"],
            project_root=data.get("project_root", ""),
            created_at=created_at,
            is_resuming=data.get("is_resuming", False),
        )

    # ---- LangGraph adapter ----

    @property
    def thread_id(self) -> str:
        """LangGraph config ``thread_id`` (equivalent to ``id``)."""
        return self.id

    @property
    def config(self) -> dict[str, Any]:
        """Generate the LangGraph configurable config directly."""
        return {"configurable": {"thread_id": self.id}}


@dataclass
class SessionEntry:
    """Lightweight session summary for listing screens.

    This is the display-oriented model extracted by ``SessionHistoryReader``
    and shown in the TUI SessionsScreen.

    Attributes:
        thread_id: The session / thread identifier.
        created_at: Human-readable creation timestamp.
        preview: Short preview of the first user message.
    """

    thread_id: SessionId
    created_at: str
    preview: str
