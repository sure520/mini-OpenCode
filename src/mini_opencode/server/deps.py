"""Dependency injection for the FastAPI server.

This module provides singleton instances of the core components:
- CodingAgent (LangGraph agent)
- MemoryService (flat memory)
- TieredMemoryManager (hierarchical memory)
- MCP tools
- SandboxManager
- HistoryManager

All singletons are lazily initialized on first access.
"""

import datetime
from typing import Any

import structlog
from langgraph.checkpoint.memory import MemorySaver

from mini_opencode import project
from mini_opencode.agents import create_coding_agent
from mini_opencode.cli.history import HistoryManager
from mini_opencode.config import get_config_section
from mini_opencode.config.memory_config import (
    get_tiered_memory_config,
    get_tiered_memory_enabled,
)
from mini_opencode.models.ids import SessionId, generate_session_id
from mini_opencode.services import MemoryService
from mini_opencode.services.memory.tiered_memory import TieredMemoryManager
from mini_opencode.tools.mcp.mcp_manager import get_mcp_manager
from mini_opencode.tools.sandbox.manager import SandboxManager, get_sandbox_manager

logger = structlog.get_logger()

# --- Singleton instances ---
_agent: Any | None = None
_memory_service: MemoryService | None = None
_tiered_memory: TieredMemoryManager | None = None
_mcp_tools: list[Any] | None = None
_checkpointer: MemorySaver | None = None
_history_manager: HistoryManager | None = None
_sandbox_manager: SandboxManager | None = None
_session_id: SessionId = generate_session_id()


def _init_project_root() -> None:
    """Ensure the project root is set from environment or current directory."""
    import os

    # Use the centralized project.set_root_dir() method
    # This will handle validation and environment variable reading
    if not project.root_dir:
        # This case should not happen with lazy initialization,
        # but keep for safety
        project.root_dir = os.getenv('PROJECT_ROOT', os.getcwd())


def get_checkpointer() -> MemorySaver:
    """Get or create the LangGraph checkpointer singleton.

    Returns:
        MemorySaver instance.
    """
    global _checkpointer
    if _checkpointer is None:
        _checkpointer = MemorySaver()
    return _checkpointer


def get_memory_service() -> MemoryService | None:
    """Get or create the flat MemoryService singleton.

    Returns:
        MemoryService instance, or None if tiered memory is active.
    """
    global _memory_service
    if _memory_service is not None:
        return _memory_service

    _init_project_root()

    memory_enabled = get_config_section(['memory', 'enabled'])
    memory_enabled = memory_enabled if isinstance(memory_enabled, bool) else True
    memory_user_id = get_config_section(['memory', 'user_id'])
    memory_user_id = (
        memory_user_id if isinstance(memory_user_id, str) else 'default'
    )

    # If tiered memory is enabled, skip flat service
    tiered_enabled = get_tiered_memory_enabled()
    if tiered_enabled and memory_enabled:
        _memory_service = None  # Will use tiered memory instead
        return None

    _memory_service = MemoryService(
        enabled=memory_enabled, user_id=memory_user_id
    )
    return _memory_service


def get_tiered_memory() -> TieredMemoryManager | None:
    """Get or create the TieredMemoryManager singleton.

    Returns:
        TieredMemoryManager instance, or None if not enabled.
    """
    global _tiered_memory
    if _tiered_memory is not None:
        return _tiered_memory

    _init_project_root()

    memory_enabled = get_config_section(['memory', 'enabled'])
    memory_enabled = memory_enabled if isinstance(memory_enabled, bool) else True
    memory_user_id = get_config_section(['memory', 'user_id'])
    memory_user_id = (
        memory_user_id if isinstance(memory_user_id, str) else 'default'
    )

    tiered_enabled = get_tiered_memory_enabled()
    if not (tiered_enabled and memory_enabled):
        return None

    try:
        tiered_config = get_tiered_memory_config()
        _tiered_memory = TieredMemoryManager(
            config=tiered_config,
            user_id=memory_user_id,
            mem0_enabled=memory_enabled,
        )
        _tiered_memory.short_term.set_session(_session_id)
    except Exception as e:
        logger.error("deps.tiered_memory_init_failed", error=str(e))
        _tiered_memory = None

    return _tiered_memory


def get_active_memory() -> TieredMemoryManager | MemoryService | None:
    """Get the active memory service (tiered or flat).

    Returns:
        The active memory manager instance.
    """
    tiered = get_tiered_memory()
    if tiered is not None:
        return tiered
    return get_memory_service()


async def get_mcp_tools() -> list[Any]:
    """Load MCP tools from the MCP manager.

    Returns:
        List of MCP tool instances.
    """
    global _mcp_tools
    if _mcp_tools is not None:
        return _mcp_tools

    _init_project_root()

    try:
        mcp_manager = get_mcp_manager()
        _mcp_tools = await mcp_manager.load_tools()
        logger.info("deps.mcp_tools_loaded", count=len(_mcp_tools))
    except Exception as e:
        logger.warning("deps.mcp_tools_load_failed", error=str(e))
        _mcp_tools = []

    return _mcp_tools


def get_agent() -> Any:
    """Get or create the CodingAgent singleton.

    The agent is initialized with MCP tools, checkpointer, and memory.

    Returns:
        The LangGraph coding agent.

    Raises:
        RuntimeError: If agent initialization fails.
    """
    global _agent
    if _agent is not None:
        return _agent

    _init_project_root()

    try:
        mcp_tools = _mcp_tools or []
        memory_service = get_memory_service()
        tiered_memory = get_tiered_memory()

        _agent = create_coding_agent(
            plugin_tools=mcp_tools,
            checkpointer=get_checkpointer(),
            memory_service=memory_service,
            tiered_memory=tiered_memory,
        )
        logger.info("deps.agent_initialized")
    except Exception as e:
        logger.error("deps.agent_init_failed", error=str(e))
        raise RuntimeError(f"Failed to initialize coding agent: {e}") from e

    return _agent


def get_history_manager() -> HistoryManager:
    """Get or create the HistoryManager singleton.

    Returns:
        HistoryManager instance.
    """
    global _history_manager
    if _history_manager is None:
        _history_manager = HistoryManager()
    return _history_manager


def get_sandbox_manager() -> SandboxManager | None:
    """Get or create the SandboxManager singleton.

    Returns:
        SandboxManager instance, or None if sandbox is disabled.
    """
    global _sandbox_manager
    if _sandbox_manager is not None:
        return _sandbox_manager

    _init_project_root()

    sandbox_enabled = get_config_section(['sandbox', 'enabled'])
    sandbox_enabled = (
        sandbox_enabled if isinstance(sandbox_enabled, bool) else False
    )
    if not sandbox_enabled:
        return None

    try:
        _sandbox_manager = get_sandbox_manager(
            project_root=str(project.root_dir)
        )
    except Exception as e:
        logger.error("deps.sandbox_init_failed", error=str(e))
        _sandbox_manager = None

    return _sandbox_manager


def get_session_id() -> SessionId:
    """Get the current session ID.

    Returns:
        The session ID string.
    """
    return _session_id


def reset_session() -> str:
    """Reset the session, creating a new session ID and reinitializing the agent.

    Returns:
        The new session ID.
    """
    global _agent, _checkpointer, _session_id

    _checkpointer = MemorySaver()
    _session_id = generate_session_id()

    # Reinitialize agent with new checkpointer
    _agent = None
    get_agent()

    # Reset tiered memory session
    if _tiered_memory:
        _tiered_memory.clear_session()
        _tiered_memory.short_term.set_session(_session_id)

    return _session_id
