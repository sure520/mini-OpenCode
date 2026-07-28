"""Tests for streaming tool call accumulation and UI updates."""

import json

import pytest

from mini_opencode.cli.controllers.streaming_handler import (
    PartialToolCall,
    StreamContext,
    StreamingHandler,
)


class TestPartialToolCall:
    def test_accumulates_chunks(self) -> None:
        ptc = PartialToolCall(index=0)
        ptc.name += "bash"
        ptc.args += '{"com'
        ptc.args += 'mand":'
        ptc.args += '"ls"}'
        assert ptc.name == "bash"
        assert ptc.args == '{"command":"ls"}'

    def test_partial_json_parse(self) -> None:
        ptc = PartialToolCall(index=0, name="read")
        ptc.args = '{"path": "/tmp/test"}'
        parsed = json.loads(ptc.args)
        assert parsed == {"path": "/tmp/test"}

    def test_incomplete_json_raises_decode_error(self) -> None:
        ptc = PartialToolCall(index=0, name="bash")
        ptc.args = '{"command": "l'
        with pytest.raises(json.JSONDecodeError):
            json.loads(ptc.args)


class TestStreamContext:
    def test_default_state(self) -> None:
        ctx = StreamContext()
        assert ctx.current_ai_message is None
        assert ctx.streaming_ai_shown is False
        assert ctx.partial_tool_calls == {}
        assert ctx.tool_calls_started is False

    def test_reset_clears_tool_calls(self) -> None:
        ctx = StreamContext()
        ctx.partial_tool_calls[0] = PartialToolCall(index=0, name="bash")
        ctx.tool_calls_started = True
        ctx.partial_tool_calls.clear()
        ctx.tool_calls_started = False
        assert len(ctx.partial_tool_calls) == 0
        assert ctx.tool_calls_started is False


class TestStreamingHandlerToolCalls:
    def test_tool_calls_started_flag(self) -> None:
        from unittest.mock import MagicMock

        conv = MagicMock()
        handler = StreamingHandler(conv)
        assert handler.tool_calls_started is False

    def test_reset_clears_accumulated_tool_calls(self) -> None:
        from unittest.mock import MagicMock

        conv = MagicMock()
        handler = StreamingHandler(conv)
        handler._ctx.partial_tool_calls[0] = PartialToolCall(index=0, name="bash")
        handler._ctx.tool_calls_started = True

        handler.reset_for_next_node()
        assert handler.tool_calls_started is False
        assert handler.partial_tool_calls == {}

    def test_partial_tool_calls_returns_copy(self) -> None:
        from unittest.mock import MagicMock

        conv = MagicMock()
        handler = StreamingHandler(conv)
        handler._ctx.partial_tool_calls[0] = PartialToolCall(index=0, name="bash")

        result = handler.partial_tool_calls
        result.clear()  # Mutating the copy should not affect original
        assert handler._ctx.partial_tool_calls
