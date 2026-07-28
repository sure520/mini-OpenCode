"""Tests for subagent execution boundaries (Phase 4.3).

Covers: tool allowlist filtering (over-privileged tools rejected), depth-limit
enforcement, and the concurrency cap (at most N subagents run at once).
"""

from __future__ import annotations

import asyncio

import pytest

from mini_opencode.agents.subagents.boundary import (
    DEFAULT_MAX_CONCURRENT,
    boundary_error,
    depth_exceeded,
    filter_allowed_tools,
    get_max_concurrent_subagents,
    make_subagent_semaphore,
)
from mini_opencode.agents.subagents.registry import SUBAGENT_SPECS
from mini_opencode.agents.subagents.state import SubagentName


class _StubTool:
    def __init__(self, name: str) -> None:
        self.name = name


# --- Tool allowlist -------------------------------------------------------


def test_filter_allowed_tools_rejects_over_privileged():
    """Tools outside the allowlist are dropped (over-privilege rejected)."""
    tools = [_StubTool("read"), _StubTool("write"), _StubTool("bash")]
    kept = filter_allowed_tools(tools, {"read"})
    assert [t.name for t in kept] == ["read"]


def test_filter_allowed_tools_empty_allowlist_allows_all():
    """An empty allowlist means no restriction (backward compatible)."""
    tools = [_StubTool("read"), _StubTool("write")]
    kept = filter_allowed_tools(tools, set())
    assert [t.name for t in kept] == ["read", "write"]


def test_filter_allowed_tools_preserves_order():
    tools = [_StubTool("a"), _StubTool("b"), _StubTool("c")]
    kept = filter_allowed_tools(tools, {"c", "a"})
    assert [t.name for t in kept] == ["a", "c"]


# --- Depth limit ----------------------------------------------------------


def test_depth_exceeded_boundary():
    """Spawning past max_depth is flagged; within is allowed."""
    assert depth_exceeded(1, 1) is True   # depth 1 -> child depth 2 > 1
    assert depth_exceeded(0, 1) is False  # supervisor -> leaf worker ok
    assert depth_exceeded(0, 0) is True   # max_depth 0 => cannot spawn


def test_boundary_error_message():
    msg = boundary_error("coder", 1, 1)
    assert "[BOUNDARY]" in msg
    assert "coder" in msg
    assert "max_depth 1" in msg


# --- Concurrency limit ----------------------------------------------------


def test_get_max_concurrent_defaults_to_one():
    """Config default (or fallback) caps concurrency at one."""
    assert get_max_concurrent_subagents() == DEFAULT_MAX_CONCURRENT == 1


@pytest.mark.asyncio
async def test_semaphore_enforces_single_concurrency():
    """A limit-1 semaphore never lets two subagents run simultaneously."""
    sem = make_subagent_semaphore(1)
    state = {"active": 0, "max_active": 0}

    async def worker() -> None:
        async with sem:
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
            await asyncio.sleep(0.02)
            state["active"] -= 1

    await asyncio.gather(*(worker() for _ in range(4)))
    assert state["max_active"] == 1


@pytest.mark.asyncio
async def test_semaphore_allows_configured_parallelism():
    """A limit-2 semaphore permits up to two concurrent runners."""
    sem = make_subagent_semaphore(2)
    state = {"active": 0, "max_active": 0}

    async def worker() -> None:
        async with sem:
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
            await asyncio.sleep(0.02)
            state["active"] -= 1

    await asyncio.gather(*(worker() for _ in range(5)))
    assert state["max_active"] == 2


# --- Registry integration -------------------------------------------------


def test_registry_specs_are_leaf_workers_by_default():
    """Every registered subagent defaults to max_depth=1 (leaf worker)."""
    for name, spec in SUBAGENT_SPECS.items():
        assert spec.max_depth == 1, f"{name} should be a leaf worker"


def test_effective_allowed_tools_derives_from_declared_tools():
    """With no explicit allowlist, the boundary derives from declared tools."""
    explore = SUBAGENT_SPECS[SubagentName.EXPLORE]
    allowed = explore.effective_allowed_tools()
    declared = {t.name for t in explore.tools}
    assert allowed == declared
    # Read-only explorer must never be allowed write/edit.
    assert "write" not in allowed
    assert "edit" not in allowed
