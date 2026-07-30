"""三维 Profile 联合组装集成测试（AgentProfile + HarnessProfile + ProviderProfile）。"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from langchain.agents.middleware.types import AgentMiddleware
from langchain_core.language_models import BaseChatModel

from mini_opencode.agents import create_coding_agent
from mini_opencode.agents.profile import (
    HarnessProfile,
    clear_harness_registry,
    register_harness_profile,
)


class ExtraHarnessMiddleware(AgentMiddleware):
    pass


@pytest.fixture(autouse=True)
def _clean_registry():
    clear_harness_registry()
    yield
    clear_harness_registry()


def _build_agent_with_mock_model(model_name: str) -> MagicMock:
    """Run create_coding_agent with model/LangGraph stubbed; return _lc_create_agent mock."""
    with (
        patch("mini_opencode.agents.coding_agent.get_model_for_request") as mock_model,
        patch("mini_opencode.agents.coding_agent._lc_create_agent") as mock_create,
    ):
        model = MagicMock(spec=BaseChatModel)
        model.model_name = model_name
        mock_model.return_value = model
        mock_create.return_value = MagicMock()
        create_coding_agent(memory_manager=MagicMock(), agent_mode="coding")
        return mock_create


class TestHarnessIntegration:
    def test_prompt_suffix_applied_for_matching_model(self) -> None:
        register_harness_profile(
            "deepseek", HarnessProfile(system_prompt_suffix="MARKER-SUFFIX")
        )
        mock_create = _build_agent_with_mock_model("deepseek/deepseek-chat")
        assert mock_create.call_args.kwargs["system_prompt"].endswith("MARKER-SUFFIX")

    def test_no_profile_leaves_prompt_unchanged(self) -> None:
        mock_create = _build_agent_with_mock_model("deepseek/deepseek-chat")
        assert "MARKER-SUFFIX" not in mock_create.call_args.kwargs["system_prompt"]

    def test_excluded_tools_filtered(self) -> None:
        register_harness_profile(
            "deepseek", HarnessProfile(excluded_tools=frozenset({"bash", "grep"}))
        )
        mock_create = _build_agent_with_mock_model("deepseek/deepseek-chat")
        tool_names = {t.name for t in mock_create.call_args.kwargs["tools"]}
        assert "bash" not in tool_names
        assert "grep" not in tool_names
        assert "read" in tool_names

    def test_extra_middleware_appended(self) -> None:
        register_harness_profile(
            "deepseek",
            HarnessProfile(extra_middleware=lambda: [ExtraHarnessMiddleware()]),
        )
        mock_create = _build_agent_with_mock_model("deepseek/deepseek-chat")
        middleware = mock_create.call_args.kwargs["middleware"]
        assert any(isinstance(mw, ExtraHarnessMiddleware) for mw in middleware)

    def test_excluded_middleware_stripped(self) -> None:
        register_harness_profile(
            "deepseek",
            HarnessProfile(excluded_middleware=frozenset({"SummarizationMiddleware"})),
        )
        mock_create = _build_agent_with_mock_model("deepseek/deepseek-chat")
        middleware = mock_create.call_args.kwargs["middleware"]
        names = {getattr(mw, "name", type(mw).__name__) for mw in middleware}
        assert "SummarizationMiddleware" not in names
        # 必需脚手架保持在栈中
        assert "ToolGuardMiddleware" in names

    def test_exact_model_profile_overrides_provider(self) -> None:
        register_harness_profile("deepseek", HarnessProfile(system_prompt_suffix="wide"))
        register_harness_profile(
            "deepseek:deepseek-chat", HarnessProfile(system_prompt_suffix="exact")
        )
        mock_create = _build_agent_with_mock_model("deepseek/deepseek-chat")
        assert mock_create.call_args.kwargs["system_prompt"].endswith("exact")

    def test_tool_description_override_applied(self) -> None:
        register_harness_profile(
            "deepseek",
            HarnessProfile(tool_description_overrides={"read": "OVERRIDDEN-DESC"}),
        )
        mock_create = _build_agent_with_mock_model("deepseek/deepseek-chat")
        read_tool = next(
            t for t in mock_create.call_args.kwargs["tools"] if t.name == "read"
        )
        assert read_tool.description == "OVERRIDDEN-DESC"
