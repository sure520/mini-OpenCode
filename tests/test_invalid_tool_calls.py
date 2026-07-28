"""Headless tests for invalid_tool_calls feedback handling.

Covers:
- MemoryMiddleware._convert_invalid_to_tool_calls
- InvalidToolCallBlock widget rendering
- No side-effects when invalid_tool_calls is empty
"""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from textual.app import App, ComposeResult
from textual.widgets import Static

from mini_opencode.agents.middleware.memory_middleware import MemoryMiddleware
from mini_opencode.cli.components.toad.toad_block import InvalidToolCallBlock


# ===================================================================
# Middleware: _convert_invalid_to_tool_calls
# ===================================================================


class TestConvertInvalidToToolCalls:
    """Unit tests for MemoryMiddleware._convert_invalid_to_tool_calls."""

    def test_no_invalid_no_side_effect(self) -> None:
        """When invalid_tool_calls is empty, nothing changes."""
        msg = AIMessage(content="hello", tool_calls=[])
        results = [msg]
        error_msgs, converted = MemoryMiddleware._convert_invalid_to_tool_calls(
            results
        )
        assert converted is False
        assert error_msgs == []
        # Original message untouched
        assert msg.content == "hello"
        assert msg.tool_calls == []

    def test_no_invalid_attribute(self) -> None:
        """AIMessage without invalid_tool_calls attribute is handled safely."""
        msg = AIMessage(content="hello")
        results = [msg]
        error_msgs, converted = MemoryMiddleware._convert_invalid_to_tool_calls(
            results
        )
        assert converted is False
        assert error_msgs == []

    def test_convert_moves_to_tool_calls(self) -> None:
        """invalid_tool_calls entries are moved into tool_calls."""
        msg = AIMessage(
            content="",
            tool_calls=[],
            invalid_tool_calls=[
                {
                    "id": "call_bad_01",
                    "name": "ls",
                    "args": "{\"path\": \".\", \"match\": *tui*}",
                    "type": "invalid_tool_call",
                }
            ],
        )
        results = [msg]
        error_msgs, converted = MemoryMiddleware._convert_invalid_to_tool_calls(
            results
        )
        assert converted is True
        # invalid_tool_calls cleared
        assert msg.invalid_tool_calls == []
        # Entry moved to tool_calls
        assert len(msg.tool_calls) == 1
        assert msg.tool_calls[0]["name"] == "ls"
        assert msg.tool_calls[0]["id"] == "call_bad_01"
        # Marker set
        assert msg.additional_kwargs.get("_converted_invalid_ids") == ["call_bad_01"]

    def test_convert_builds_error_toolmsg(self) -> None:
        """Error ToolMessage is built with correct content and tool_call_id."""
        msg = AIMessage(
            content="",
            tool_calls=[],
            invalid_tool_calls=[
                {
                    "id": "call_bad_02",
                    "name": "grep",
                    "args": "bad-json-here",
                    "type": "invalid_tool_call",
                }
            ],
        )
        results = [msg]
        error_msgs, converted = MemoryMiddleware._convert_invalid_to_tool_calls(
            results
        )
        assert len(error_msgs) == 1
        tm = error_msgs[0]
        assert isinstance(tm, ToolMessage)
        assert tm.tool_call_id == "call_bad_02"
        assert tm.name == "grep"
        assert "grep" in tm.content
        assert "Invalid tool call arguments" in tm.content
        assert "bad-json-here" in tm.content

    def test_convert_multiple_invalid_calls(self) -> None:
        """Multiple invalid_tool_calls all get converted."""
        msg = AIMessage(
            content="",
            tool_calls=[],
            invalid_tool_calls=[
                {"id": "a1", "name": "ls", "args": "x"},
                {"id": "a2", "name": "grep", "args": "y"},
            ],
        )
        results = [msg]
        error_msgs, converted = MemoryMiddleware._convert_invalid_to_tool_calls(
            results
        )
        assert converted is True
        assert len(error_msgs) == 2
        assert len(msg.tool_calls) == 2
        assert msg.additional_kwargs["_converted_invalid_ids"] == ["a1", "a2"]

    def test_convert_mixed_valid_and_invalid(self) -> None:
        """Valid tool_calls are preserved alongside converted invalid ones."""
        msg = AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "call_valid",
                    "name": "read",
                    "args": {"path": "/foo"},
                    "type": "tool_call",
                }
            ],
            invalid_tool_calls=[
                {
                    "id": "call_bad",
                    "name": "ls",
                    "args": "*bad*",
                    "type": "invalid_tool_call",
                }
            ],
        )
        results = [msg]
        error_msgs, converted = MemoryMiddleware._convert_invalid_to_tool_calls(
            results
        )
        assert converted is True
        # Both valid and converted exist in tool_calls
        assert len(msg.tool_calls) == 2
        names = [tc["name"] for tc in msg.tool_calls]
        assert "read" in names
        assert "ls" in names

    def test_non_aimessage_skipped(self) -> None:
        """Non-AIMessage results are silently ignored."""
        results = [{"not": "a message"}]
        error_msgs, converted = MemoryMiddleware._convert_invalid_to_tool_calls(
            results
        )
        assert converted is False
        assert error_msgs == []

    def test_custom_error_message_preserved(self) -> None:
        """If the invalid_tool_call has an 'error' field, it is used."""
        msg = AIMessage(
            content="",
            tool_calls=[],
            invalid_tool_calls=[
                {
                    "id": "e1",
                    "name": "custom",
                    "args": "...",
                    "error": "schema validation: type mismatch",
                }
            ],
        )
        results = [msg]
        error_msgs, _ = MemoryMiddleware._convert_invalid_to_tool_calls(results)
        assert "schema validation: type mismatch" in error_msgs[0].content


# ===================================================================
# InvalidToolCallBlock Widget (Textual headless)
# ===================================================================


class _InvalidBlockApp(App[None]):
    CSS = "Screen { layout: vertical; }"

    def compose(self) -> ComposeResult:
        yield InvalidToolCallBlock("ls", "*tui*", "Invalid JSON arguments")


@pytest.fixture
async def invalid_block_pilot():
    async with _InvalidBlockApp().run_test() as pilot:
        yield pilot


@pytest.mark.asyncio
async def test_invalid_block_renders(invalid_block_pilot) -> None:
    """The InvalidToolCallBlock renders its name, args, and error."""
    app = invalid_block_pilot.app
    block = app.query_one(InvalidToolCallBlock)
    assert block is not None
    # Query child Static widgets for rendered text
    name_node = block.query_one(".invalid-tool-name", Static)
    assert "ls" in str(name_node.render())
    assert "Tool call failed" in str(name_node.render())
    detail_nodes = block.query(".invalid-tool-detail")
    detail_texts = [str(n.render()) for n in detail_nodes]
    combined = " ".join(detail_texts)
    assert "*tui*" in combined
    assert "Invalid JSON arguments" in combined
