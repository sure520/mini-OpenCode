"""Tests for AgentController testable methods (constructed with a stub app).

AgentController.__init__ builds only process-level singletons (mcp_manager,
token_tracker, intent_router, multimodal, SessionManager) so it constructs with
a MagicMock app. Runtime-coupled async methods are out of scope here; this
module covers the pure/deterministic logic: text extraction, request routing,
UI restore, property accessors, and is_generating passthrough.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from mini_opencode.cli.controllers.agent_controller import AgentController


@pytest.fixture
def controller() -> AgentController:
    return AgentController(MagicMock())


class TestExtractText:
    def test_plain_string(self) -> None:
        assert AgentController._extract_text(HumanMessage(content="hello")) == "hello"

    def test_multimodal_text_blocks(self) -> None:
        msg = HumanMessage(content=[
            {"type": "text", "text": "part1"},
            {"type": "image_url", "image_url": {"url": "x"}},
            {"type": "text", "text": "part2"},
        ])
        assert AgentController._extract_text(msg) == "part1 part2"

    def test_empty_list(self) -> None:
        assert AgentController._extract_text(HumanMessage(content=[])) == ""


class TestRouteRequest:
    def test_disabled_returns_none(self, controller: AgentController) -> None:
        with patch(
            "mini_opencode.cli.controllers.agent_controller.get_config_section",
            return_value=False,
        ):
            assert controller._route_request(HumanMessage(content="hi")) is None

    def test_empty_text_returns_none(self, controller: AgentController) -> None:
        with patch(
            "mini_opencode.cli.controllers.agent_controller.get_config_section",
            return_value=True,
        ):
            assert controller._route_request(HumanMessage(content=[])) is None

    def test_routes_and_stores_last(self, controller: AgentController) -> None:
        decision = MagicMock()
        decision.profile_name = "coding"
        decision.need_planning = False
        decision.source = "keyword"
        decision.matched_keywords = ["fix"]
        controller._intent_router = MagicMock()
        controller._intent_router.route.return_value = decision
        with patch(
            "mini_opencode.cli.controllers.agent_controller.get_config_section",
            return_value=True,
        ):
            result = controller._route_request(HumanMessage(content="fix the bug"))
        assert result is decision
        assert controller._last_route is decision

    def test_routing_error_swallowed(self, controller: AgentController) -> None:
        controller._intent_router = MagicMock()
        controller._intent_router.route.side_effect = RuntimeError("boom")
        with patch(
            "mini_opencode.cli.controllers.agent_controller.get_config_section",
            return_value=True,
        ):
            assert controller._route_request(HumanMessage(content="x")) is None


class TestRestoreUI:
    def test_restores_user_ai_and_tool_calls(self, controller: AgentController) -> None:
        conv = MagicMock()
        controller._conv = lambda: conv  # type: ignore[method-assign]
        messages = [
            HumanMessage(content="hi"),
            AIMessage(content="hello"),
            AIMessage(content="", tool_calls=[{"name": "read", "args": {"path": "/a"}, "id": "t1"}]),
        ]
        controller._restore_ui_from_messages(messages)
        conv.clear_conversation.assert_called_once()
        conv.add_user_message.assert_called_once_with("hi")
        conv.add_agent_response.assert_called_once_with("hello")
        conv.add_tool_call.assert_called_once_with("read", {"path": "/a"}, "t1")

    def test_empty_messages_only_clears(self, controller: AgentController) -> None:
        conv = MagicMock()
        controller._conv = lambda: conv  # type: ignore[method-assign]
        controller._restore_ui_from_messages([])
        conv.clear_conversation.assert_called_once()
        conv.add_user_message.assert_not_called()


class TestProperties:
    def test_defaults(self, controller: AgentController) -> None:
        assert controller.mode == "single"
        assert controller.tiered_memory is None
        assert controller.memory_service is None
        assert controller.sandbox_manager is None
        assert controller.session_manager is controller._session

    def test_is_generating_passthrough(self) -> None:
        app = MagicMock()
        app.is_generating = False
        ctrl = AgentController(app)
        ctrl.is_generating = True
        assert app.is_generating is True
        assert ctrl.is_generating is True

    def test_is_generating_default_false_without_attr(self, controller: AgentController) -> None:
        # MagicMock always has attributes; use a plain object to test the fallback
        class _App:
            pass

        ctrl = AgentController(_App())
        assert ctrl.is_generating is False
