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


@api_router.get("/project-root")
async def get_project_root():
    """Get the current project root directory.

    Returns:
        Dictionary with project root path.
    """
    from mini_opencode import project

    return {
        "project_root": str(project.root_dir),
    }


@api_router.post("/project-root")
async def set_project_root(request: dict):
    """Set the project root directory.

    Args:
        request: Dictionary with 'path' key containing the new project root path.

    Returns:
        Dictionary with updated project root path.

    Raises:
        HTTPException: If path is invalid or not a directory.
    """
    from pathlib import Path

    from fastapi import HTTPException

    from mini_opencode import project

    path = request.get("path")
    if not path:
        raise HTTPException(status_code=400, detail="Path is required")

    try:
        path_obj = Path(path).resolve()
        if not path_obj.exists():
            raise HTTPException(
                status_code=404, detail=f"Path '{path_obj}' does not exist"
            )
        if not path_obj.is_dir():
            raise HTTPException(
                status_code=400, detail=f"Path '{path_obj}' is not a directory"
            )

        project.set_root_dir(path_obj)

        return {
            "project_root": str(project.root_dir),
            "message": f"Project root updated to {project.root_dir}",
        }
    except (FileNotFoundError, NotADirectoryError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
