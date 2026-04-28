"""FastAPI application entry point for mini-OpenCode server.

This module creates and configures the FastAPI application with:
- CORS middleware for frontend communication
- Lifespan events for agent/memory initialization and cleanup
- API router mounting for all endpoint modules
"""

import os
from contextlib import asynccontextmanager
from typing import Any
from dotenv import load_dotenv
load_dotenv()


import structlog
import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from mini_opencode.server.api.router import api_router

logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifecycle: startup and shutdown.

    On startup, initializes the agent, memory, and MCP tools.
    On shutdown, cleans up resources (sandbox, config watchers).
    """
    log = logger.bind(component="lifespan")
    log.info("starting_backend")

    # Import deps to trigger initialization
    from mini_opencode.server.deps import (  # noqa: F401
        get_agent,
        get_memory_service,
        get_mcp_tools,
    )

    # Pre-initialize the agent
    try:
        agent = get_agent()
        log.info("agent_initialized", agent_type=type(agent).__name__)
    except Exception as e:
        log.error("agent_init_failed", error=str(e))

    # Load MCP tools
    try:
        tools = await get_mcp_tools()
        log.info("mcp_tools_loaded", count=len(tools))
    except Exception as e:
        log.warning("mcp_tools_load_failed", error=str(e))

    yield

    # Shutdown: cleanup resources
    log.info("shutting_down_backend")
    try:
        from mini_opencode.server.deps import get_sandbox_manager

        sandbox = get_sandbox_manager()
        if sandbox:
            await sandbox.cleanup()
            log.info("sandbox_cleaned_up")
    except Exception as e:
        log.warning("sandbox_cleanup_failed", error=str(e))


def create_app() -> FastAPI:
    """Create and configure the FastAPI application.

    Returns:
        Configured FastAPI application instance.
    """
    app = FastAPI(
        title="mini-OpenCode API",
        description="Backend API for mini-OpenCode AI Coding Agent",
        version="0.1.0",
        lifespan=lifespan,
    )

    # CORS middleware - allow frontend dev server
    frontend_url = os.getenv("FRONTEND_URL", "http://localhost:3000")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[frontend_url, "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Request logging middleware for debugging
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        """Log all incoming requests for debugging."""
        log = logger.bind(
            method=request.method,
            path=str(request.url.path),
        )
        log.info("request_received")
        try:
            response = await call_next(request)
            log.info("request_completed", status_code=response.status_code)
            return response
        except Exception as e:
            log.error("request_error", error=str(e))
            return JSONResponse(
                status_code=500,
                content={"detail": str(e)},
            )

    # Mount API routes
    app.include_router(api_router, prefix="/api")

    # Mount AG-UI endpoint at root level (CopilotKit convention)
    from mini_opencode.server.api.agui import agui_router

    app.include_router(agui_router)

    # Mount WebSocket endpoint at root level
    from mini_opencode.server.api.terminal import ws_router

    app.include_router(ws_router)

    return app


app = create_app()


def main():
    """Run the FastAPI server with uvicorn."""
    port = int(os.getenv("PORT", "8000"))
    host = os.getenv("HOST", "0.0.0.0")

    uvicorn.run(
        "mini_opencode.server.main:app",
        host=host,
        port=port,
        reload=True,
    )


if __name__ == "__main__":
    main()
