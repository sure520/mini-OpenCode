"""Shared Mem0 initialization utilities.

This module provides a single entry point for initializing the Mem0 client,
used by both MemoryService and TieredMemoryManager to avoid code duplication.
"""

from __future__ import annotations

from typing import Any


def init_mem0_client() -> Any:
    """Initialize a Mem0 Memory client from config.

    Returns:
        A configured Mem0 Memory client instance.

    Raises:
        ImportError: If mem0ai is not installed.
        Exception: If Mem0 initialization fails.
    """
    from mem0 import Memory  # noqa: PLC0415

    from mini_opencode.config import get_config_section

    mem0_config = get_config_section(["memory", "config"])
    if mem0_config and isinstance(mem0_config, dict):
        # Check if graph_store (neo4j) is configured but dependency is missing
        graph_store = mem0_config.get("graph_store")
        if graph_store and graph_store.get("provider") == "neo4j":
            _handle_neo4j_missing(mem0_config)

        return Memory.from_config(config_dict=mem0_config)

    return Memory()


def _handle_neo4j_missing(mem0_config: dict[str, Any]) -> None:
    """Check neo4j dependency and remove graph_store if missing.

    Args:
        mem0_config: The Mem0 configuration dict (mutated in place).
    """
    import structlog  # noqa: PLC0415

    logger = structlog.get_logger()

    try:
        import langchain_neo4j  # noqa: F401, PLC0415
    except ImportError:
        logger.warning(
            "mem0 graph_store (neo4j) configured but langchain-neo4j not installed, "
            "disabling graph_store. Install with: pip install langchain-neo4j"
        )
        # Remove graph_store key from config
        keys_to_remove = [k for k in mem0_config if k == "graph_store"]
        for k in keys_to_remove:
            del mem0_config[k]
