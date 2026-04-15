"""Session management API endpoints.

Provides CRUD operations for conversation sessions,
including listing, creating, loading, and clearing sessions.
"""

import structlog
from fastapi import APIRouter, HTTPException

from mini_opencode.server.deps import get_history_manager, reset_session
from mini_opencode.server.schemas.session import (
    SessionClearResponse,
    SessionCreateRequest,
    SessionDetail,
    SessionInfo,
    SessionListResponse,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])
logger = structlog.get_logger()


@router.get("", response_model=SessionListResponse)
async def list_sessions(project_root: str | None = None):
    """List all saved conversation sessions.

    Args:
        project_root: Optional filter by project root path.

    Returns:
        List of session summaries.
    """
    history = get_history_manager()
    sessions_data = history.list_sessions(project_root=project_root)

    sessions = [
        SessionInfo(
            id=s["id"],
            timestamp=s.get("timestamp", ""),
            preview=s.get("preview", ""),
            message_count=0,  # Not available from list view
        )
        for s in sessions_data
    ]

    return SessionListResponse(sessions=sessions, total=len(sessions))


@router.post("", response_model=SessionDetail)
async def create_session(request: SessionCreateRequest):
    """Create a new conversation session.

    Resets the current agent and starts a fresh session.

    Args:
        request: Session creation parameters.

    Returns:
        The new session details.
    """
    new_id = reset_session()
    return SessionDetail(
        id=new_id,
        project_root=request.project_root,
    )


@router.get("/{session_id}", response_model=SessionDetail)
async def get_session(session_id: str):
    """Get details of a specific session.

    Args:
        session_id: The session ID to retrieve.

    Returns:
        Session details including messages.

    Raises:
        HTTPException: 404 if session not found.
    """
    history = get_history_manager()
    try:
        messages = history.load_session(session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")

    from langchain_core.messages import message_to_dict

    msg_dicts = [message_to_dict(m) for m in messages]

    # Get metadata from the file
    import json
    from pathlib import Path

    filepath = history.history_dir / f"{session_id}.json"
    project_root = None
    timestamp = ""
    if filepath.exists():
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
                project_root = data.get("project_root")
                timestamp = data.get("timestamp", "")
        except Exception:
            pass

    return SessionDetail(
        id=session_id,
        timestamp=timestamp,
        project_root=project_root,
        messages=msg_dicts,
    )


@router.delete("/{session_id}")
async def delete_session(session_id: str):
    """Delete a session.

    Args:
        session_id: The session ID to delete.

    Returns:
        Confirmation message.

    Raises:
        HTTPException: 404 if session not found.
    """
    history = get_history_manager()
    filepath = history.history_dir / f"{session_id}.json"
    if not filepath.exists():
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")

    filepath.unlink()
    return {"message": f"Session {session_id} deleted"}


@router.post("/{session_id}/clear", response_model=SessionClearResponse)
async def clear_session(session_id: str):
    """Clear a session and reset the agent.

    Args:
        session_id: The session ID to clear.

    Returns:
        The new session ID after reset.
    """
    new_id = reset_session()
    return SessionClearResponse(
        session_id=session_id,
        new_session_id=new_id,
    )
