"""API router that aggregates all endpoint modules."""

from fastapi import APIRouter

from mini_opencode.server.api.files import router as files_router
from mini_opencode.server.api.memory import router as memory_router
from mini_opencode.server.api.sessions import router as sessions_router

api_router = APIRouter()

api_router.include_router(sessions_router)
api_router.include_router(files_router)
api_router.include_router(memory_router)


@api_router.get("/status")
async def get_status():
    """Get the backend service status.

    Returns:
        Status dictionary with service information.
    """
    from mini_opencode.server.deps import get_agent

    agent_ready = False
    try:
        agent = get_agent()
        agent_ready = agent is not None
    except Exception:
        pass

    return {
        "status": "ok",
        "agent_ready": agent_ready,
        "version": "0.1.0",
    }
