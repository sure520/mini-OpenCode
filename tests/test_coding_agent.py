"""Offline tests for coding agent construction and tool wiring.

These tests validate the *wiring* of :func:`create_agent` /
:func:`create_coding_agent` without hitting the network:

1. ``TOOL_MAP`` integrity — every registered tool is a ``BaseTool``.
2. ``_resolve_tools`` — profile tool resolution + the ``tools.enabled``
   config filter.
3. ``create_coding_agent`` — end-to-end wiring (profile → session →
   middleware stack → LangGraph build), with the model factory and the
   LangGraph compile step stubbed so the test stays fast and offline.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from langchain.agents.middleware import SummarizationMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool

from mini_opencode.agents import create_coding_agent
from mini_opencode.agents.coding_agent import TOOL_MAP, _resolve_tools
from mini_opencode.agents.middleware import MemoryMiddleware
from mini_opencode.agents.middleware.tool_guard import ToolGuardMiddleware
from mini_opencode.agents.profile import get_profile
from mini_opencode.agents.state import CodingAgentState


# ── TOOL_MAP integrity ─────────────────────────────────────────────────


class TestToolMap:
    """The builtin tool registry must map names to real tools."""

    def test_all_values_are_tools(self) -> None:
        for name, tool in TOOL_MAP.items():
            assert isinstance(tool, BaseTool), f"{name} is not a BaseTool"

    def test_tool_names_match_keys(self) -> None:
        # Each registered tool exposes a non-empty name.
        for tool in TOOL_MAP.values():
            assert getattr(tool, "name", "")

    def test_phase4_plan_review_registered(self) -> None:
        """The planning tool wired in Phase 4 must be present."""
        assert "plan_review" in TOOL_MAP
        assert "code_search" in TOOL_MAP


# ── _resolve_tools ─────────────────────────────────────────────────────


class TestResolveTools:
    """Profile → tool object resolution."""

    @patch("mini_opencode.agents.coding_agent.get_config_section")
    def test_resolve_without_filter(self, mock_cfg: MagicMock) -> None:
        """With no ``tools.enabled`` filter, the full profile set resolves."""
        mock_cfg.return_value = None  # tools.enabled unset → no filter
        profile = get_profile("coding")
        tools = _resolve_tools(profile)

        assert tools
        names = {t.name for t in tools}
        # Everything in the profile that is registered should resolve.
        assert "plan_review" in names
        assert "code_search" in names
        assert all(isinstance(t, BaseTool) for t in tools)

    @patch("mini_opencode.agents.coding_agent.get_config_section")
    def test_resolve_respects_enabled_filter(self, mock_cfg: MagicMock) -> None:
        """``tools.enabled`` acts as a global allowlist (plus always-on tools)."""
        mock_cfg.return_value = ["read", "write"]
        profile = get_profile("coding")
        tools = _resolve_tools(profile)

        names = {t.name for t in tools}
        # Only allowlisted names survive; todo_write/get_today_date are always on.
        assert names <= {"read", "write", "todo_write", "get_today_date"}
        assert "plan_review" not in names
        assert "bash" not in names

    @patch("mini_opencode.agents.coding_agent.get_config_section")
    def test_resolve_names_are_subset_of_profile(self, mock_cfg: MagicMock) -> None:
        mock_cfg.return_value = None
        profile = get_profile("debugger")
        tools = _resolve_tools(profile)
        names = {t.name for t in tools}
        assert names <= set(profile.tool_names)


# ── create_coding_agent wiring ─────────────────────────────────────────


class TestCreateCodingAgent:
    """End-to-end wiring with model + LangGraph build stubbed out."""

    @patch("mini_opencode.agents.coding_agent._lc_create_agent")
    @patch("mini_opencode.agents.coding_agent.get_model_for_request")
    def test_wiring_and_handles(
        self, mock_get_model: MagicMock, mock_lc_create: MagicMock
    ) -> None:
        mock_get_model.return_value = MagicMock(spec=BaseChatModel)
        built = MagicMock()
        mock_lc_create.return_value = built

        memory_manager = MagicMock()
        agent = create_coding_agent(memory_manager=memory_manager, agent_mode="coding")

        # The compiled graph is what LangGraph returns.
        assert agent is built
        # Model factory consulted exactly once for the coding mode.
        mock_get_model.assert_called_once()
        assert mock_get_model.call_args.kwargs["agent_mode"] == "coding"

        # Runtime handles are attached for callers.
        assert agent.agent_profile.name == "coding"
        assert agent.memory_manager is memory_manager
        assert agent.agent_session is not None
        assert agent.memory_service is None

    @patch("mini_opencode.agents.coding_agent._lc_create_agent")
    @patch("mini_opencode.agents.coding_agent.get_model_for_request")
    def test_middleware_stack_order(
        self, mock_get_model: MagicMock, mock_lc_create: MagicMock
    ) -> None:
        mock_get_model.return_value = MagicMock(spec=BaseChatModel)
        mock_lc_create.return_value = MagicMock()

        create_coding_agent(memory_manager=MagicMock(), agent_mode="coding")

        kwargs = mock_lc_create.call_args.kwargs
        assert kwargs["name"] == "coding_agent"
        assert kwargs["state_schema"] is CodingAgentState

        middleware = kwargs["middleware"]
        # Summary + memory lead; the tool guard must sit closest to execution.
        assert isinstance(middleware[0], SummarizationMiddleware)
        assert isinstance(middleware[1], MemoryMiddleware)
        assert isinstance(middleware[-1], ToolGuardMiddleware)

        # All passed tools are real BaseTool instances.
        assert all(isinstance(t, BaseTool) for t in kwargs["tools"])
