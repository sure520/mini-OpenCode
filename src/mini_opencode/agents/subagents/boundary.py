"""Subagent execution boundaries (Phase 4.3).

Three complementary guards keep the Supervisor-Worker system bounded and
debuggable — the same reasons Claude Code caps itself at a single concurrent
subagent rather than fanning out unboundedly:

- **Tool allowlist** — a subagent may only use the tools its spec permits, so
  a read-only explorer can never accidentally acquire write/execute tools.
- **Depth limit** — subagents cannot nest beyond ``max_depth`` (default 1),
  preventing runaway recursion and token blow-up.
- **Concurrency limit** — at most ``workflow.max_concurrent_subagents`` run at
  once (default 1), bounding communication/debugging cost.

All three are exposed as small pure helpers so they can be unit-tested in
isolation and wired into the builder/supervisor at their enforcement points.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from mini_opencode.config import get_config_section

if TYPE_CHECKING:
    from langchain_core.tools import BaseTool

# Default caps (used when config is missing or invalid).
DEFAULT_MAX_DEPTH = 1
DEFAULT_MAX_CONCURRENT = 1


# ---------------------------------------------------------------------------
# Tool allowlist
# ---------------------------------------------------------------------------


def filter_allowed_tools(
    tools: list["BaseTool"], allowed: frozenset[str] | set[str]
) -> list["BaseTool"]:
    """Drop any tool whose name is not in the allowlist.

    An empty ``allowed`` set means "no restriction" (backward compatible):
    every tool passes through. A non-empty set keeps only tools whose ``name``
    is explicitly permitted, so an over-privileged tool is rejected.

    Args:
        tools: The candidate tools declared for a subagent.
        allowed: The permitted tool names (empty = allow all).

    Returns:
        The filtered tool list, preserving order.
    """
    if not allowed:
        return list(tools)
    return [t for t in tools if getattr(t, "name", None) in allowed]


# ---------------------------------------------------------------------------
# Depth limit
# ---------------------------------------------------------------------------


def depth_exceeded(current_depth: int, max_depth: int) -> bool:
    """Whether spawning a child at ``current_depth + 1`` breaks ``max_depth``.

    Args:
        current_depth: The parent's depth (supervisor is depth 0).
        max_depth: The maximum permitted subagent nesting depth.

    Returns:
        ``True`` when the child would exceed the limit.
    """
    return (current_depth + 1) > max_depth


def boundary_error(name: str, current_depth: int, max_depth: int) -> str:
    """Build the standard boundary-violation message for a blocked spawn.

    Args:
        name: The subagent that was blocked.
        current_depth: The parent's depth.
        max_depth: The maximum permitted depth.

    Returns:
        A ``[BOUNDARY]`` error string.
    """
    return (
        f"[BOUNDARY] Subagent '{name}' blocked: depth "
        f"{current_depth + 1} exceeds max_depth {max_depth}."
    )


# ---------------------------------------------------------------------------
# Concurrency limit
# ---------------------------------------------------------------------------


def get_max_concurrent_subagents() -> int:
    """Return the configured concurrent-subagent cap (``>= 1``).

    Reads ``workflow.max_concurrent_subagents`` from config, falling back to
    :data:`DEFAULT_MAX_CONCURRENT` when unset or invalid.
    """
    val = get_config_section(["workflow", "max_concurrent_subagents"])
    if isinstance(val, int) and val >= 1:
        return val
    return DEFAULT_MAX_CONCURRENT


def make_subagent_semaphore(limit: int | None = None) -> asyncio.Semaphore:
    """Create a semaphore bounding concurrent subagent execution.

    Args:
        limit: Explicit concurrency limit; when ``None`` the configured cap is
            used.

    Returns:
        An :class:`asyncio.Semaphore` sized to the (>= 1) limit.
    """
    resolved = limit if isinstance(limit, int) and limit >= 1 else get_max_concurrent_subagents()
    return asyncio.Semaphore(resolved)
