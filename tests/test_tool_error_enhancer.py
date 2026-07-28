"""Tests for tool_error_enhancer middleware."""

from unittest.mock import patch

import pytest
from langchain_core.messages import ToolMessage

from mini_opencode.agents.middleware.tool_error_enhancer import (
    _get_tool_hint,
    enhance_tool_error,
    is_error_context_enabled,
)


class TestIsErrorContextEnabled:
    def test_enabled_by_default(self) -> None:
        with patch(
            "mini_opencode.agents.middleware.tool_error_enhancer.get_config_section",
            return_value=None,
        ):
            assert is_error_context_enabled() is True

    def test_enabled_via_config(self) -> None:
        with patch(
            "mini_opencode.agents.middleware.tool_error_enhancer.get_config_section",
            return_value={"error_context": True},
        ):
            assert is_error_context_enabled() is True

    def test_disabled_via_config(self) -> None:
        with patch(
            "mini_opencode.agents.middleware.tool_error_enhancer.get_config_section",
            return_value={"error_context": False},
        ):
            assert is_error_context_enabled() is False


class TestEnhanceToolError:
    @pytest.fixture(autouse=True)
    def _enable_config(self) -> None:
        """Ensure error context is enabled for all tests by default."""
        with patch(
            "mini_opencode.agents.middleware.tool_error_enhancer.is_error_context_enabled",
            return_value=True,
        ):
            yield

    def test_success_message_unchanged(self) -> None:
        msg = ToolMessage(
            content="file content here",
            name="read",
            tool_call_id="tc_1",
            status="success",
        )
        result = enhance_tool_error(msg)
        assert result == "file content here"

    def test_error_message_enhanced(self) -> None:
        msg = ToolMessage(
            content="File not found",
            name="read",
            tool_call_id="tc_1",
            status="error",
        )
        result = enhance_tool_error(msg)
        assert "[Tool Error: read]" in result
        assert "File not found" in result
        assert "[Hint:" in result

    def test_error_bash_tool(self) -> None:
        msg = ToolMessage(
            content="command not found",
            name="bash",
            tool_call_id="tc_1",
            status="error",
        )
        result = enhance_tool_error(msg)
        assert "[Tool Error: bash]" in result
        assert "syntax" in result.lower() or "command" in result.lower()

    def test_error_edit_tool(self) -> None:
        msg = ToolMessage(
            content="old_str not found",
            name="edit",
            tool_call_id="tc_1",
            status="error",
        )
        result = enhance_tool_error(msg)
        assert "old_str" in result

    def test_error_unknown_tool(self) -> None:
        msg = ToolMessage(
            content="something failed",
            name="custom_tool",
            tool_call_id="tc_1",
            status="error",
        )
        result = enhance_tool_error(msg)
        assert "[Tool Error: custom_tool]" in result
        assert "alternative approach" in result

    def test_no_status_attribute(self) -> None:
        """ToolMessage without status should pass through unchanged."""
        msg = ToolMessage(
            content="some content",
            name="read",
            tool_call_id="tc_1",
        )
        result = enhance_tool_error(msg)
        assert result == "some content"

    def test_disabled_returns_original(self) -> None:
        with patch(
            "mini_opencode.agents.middleware.tool_error_enhancer.is_error_context_enabled",
            return_value=False,
        ):
            msg = ToolMessage(
                content="error occurred",
                name="bash",
                tool_call_id="tc_1",
                status="error",
            )
            result = enhance_tool_error(msg)
            assert result == "error occurred"
            assert "[Tool Error" not in result

    def test_none_name_handled(self) -> None:
        msg = ToolMessage(
            content="failed",
            name=None,
            tool_call_id="tc_1",
            status="error",
        )
        result = enhance_tool_error(msg)
        assert "[Tool Error: unknown]" in result


class TestGetToolHint:
    def test_known_tools_have_specific_hints(self) -> None:
        known = ["bash", "edit", "write", "read", "grep", "web_crawl", "web_search"]
        for tool in known:
            hint = _get_tool_hint(tool)
            assert len(hint) > 10
            assert "alternative approach" not in hint  # Not the default

    def test_unknown_tool_gets_default_hint(self) -> None:
        hint = _get_tool_hint("my_custom_tool")
        assert "alternative approach" in hint
