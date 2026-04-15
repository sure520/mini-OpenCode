"""Pydantic schemas for session management API endpoints."""

from typing import Any

from pydantic import BaseModel, Field


class SessionInfo(BaseModel):
    """Schema for session listing/summary.

    Attributes:
        id: The session ID.
        timestamp: ISO timestamp of when the session was created.
        preview: A short preview of the first user message.
        message_count: Number of messages in the session.
    """

    id: str
    timestamp: str = ""
    preview: str = ""
    message_count: int = 0


class SessionListResponse(BaseModel):
    """Response schema for listing sessions.

    Attributes:
        sessions: List of session info objects.
        total: Total number of sessions.
    """

    sessions: list[SessionInfo]
    total: int


class SessionCreateRequest(BaseModel):
    """Request schema for creating a new session.

    Attributes:
        project_root: The project root path for the session.
    """

    project_root: str | None = None


class SessionDetail(BaseModel):
    """Detailed session information including messages.

    Attributes:
        id: The session ID.
        timestamp: ISO timestamp.
        project_root: The project root path.
        messages: List of message dictionaries.
    """

    id: str
    timestamp: str = ""
    project_root: str | None = None
    messages: list[dict[str, Any]] = Field(default_factory=list)


class SessionClearResponse(BaseModel):
    """Response schema for clearing a session.

    Attributes:
        session_id: The cleared session ID.
        new_session_id: The new session ID after reset.
    """

    session_id: str
    new_session_id: str
