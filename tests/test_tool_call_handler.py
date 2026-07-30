"""Tests for ToolCallHandler — tool-call display tracking and preview formatting.

The handler owns tracking lists and result routing that were previously scattered
across AgentController. Tested with a stub ToadConversation (MagicMock) that
records calls, so no Textual runtime is needed.
"""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

from langchain_core.messages import AIMessage, ToolMessage

from mini_opencode.cli.controllers.tool_call_handler import ToolCallHandler

_LOG = logging.getLogger("test")


def _handler(get_plan_view=None) -> tuple[ToolCallHandler, MagicMock]:
    conv = MagicMock()
    return ToolCallHandler(conv, _LOG, get_plan_view=get_plan_view), conv


def _ai(tool_calls: list[dict]) -> AIMessage:
    return AIMessage(content="", tool_calls=tool_calls)


class TestProcessToolCall:
    def test_adds_tool_call_block(self) -> None:
        handler, conv = _handler()
        handler.process_tool_call_message(
            _ai([{"name": "read", "args": {"path": "/a.py"}, "id": "t1"}])
        )
        conv.add_tool_call.assert_called_once_with("read", {"path": "/a.py"}, "t1")

    def test_terminal_tool_tracked(self) -> None:
        handler, _ = _handler()
        handler.process_tool_call_message(
            _ai([{"name": "bash", "args": {"command": "ls"}, "id": "t1"}])
        )
        assert "t1" in handler._terminal_tool_calls

    def test_file_modification_tracked(self) -> None:
        handler, _ = _handler()
        handler.process_tool_call_message(
            _ai([{"name": "write", "args": {"path": "/x.py"}, "id": "t2"}])
        )
        assert handler._file_modification_tool_calls["t2"] == "/x.py"

    def test_todo_write_updates_plan_view(self) -> None:
        plan_view = MagicMock()
        handler, _ = _handler(get_plan_view=lambda: plan_view)
        handler.process_tool_call_message(
            _ai([{"name": "todo_write", "args": {"todos": [{"id": 1}]}, "id": "t3"}])
        )
        plan_view.update_from_todos.assert_called_once_with([{"id": 1}])

    def test_todo_write_no_plan_view_is_safe(self) -> None:
        handler, _ = _handler(get_plan_view=lambda: None)
        handler.process_tool_call_message(
            _ai([{"name": "todo_write", "args": {"todos": []}, "id": "t4"}])
        )  # must not raise


class TestToolResult:
    def test_result_routed_and_untracked(self) -> None:
        handler, conv = _handler()
        handler.process_tool_call_message(
            _ai([{"name": "bash", "args": {"command": "ls"}, "id": "t1"}])
        )
        handler.process_tool_message(ToolMessage(content="output", tool_call_id="t1"))
        conv.add_tool_result.assert_called_once_with("t1", "output")
        assert "t1" not in handler._terminal_tool_calls

    def test_file_result_removes_tracking(self) -> None:
        handler, _ = _handler()
        handler.process_tool_call_message(
            _ai([{"name": "edit", "args": {"path": "/x.py"}, "id": "t2"}])
        )
        handler.process_tool_message(ToolMessage(content="ok", tool_call_id="t2"))
        assert "t2" not in handler._file_modification_tool_calls

    def test_result_without_id_skipped(self) -> None:
        handler, conv = _handler()
        handler.process_tool_message(ToolMessage(content="x", tool_call_id=""))
        conv.add_tool_result.assert_not_called()


class TestInvalidToolCalls:
    def test_displays_only_converted(self) -> None:
        handler, conv = _handler()
        msg = _ai([
            {"name": "read", "args": {}, "id": "good"},
            {"name": "bad", "args": {"x": 1}, "id": "conv1"},
        ])
        handler.process_invalid_tool_calls(["conv1"], msg)
        conv.add_invalid_tool_call.assert_called_once()
        args = conv.add_invalid_tool_call.call_args.args
        assert args[0] == "bad"
        # error key isn't a valid ToolCall field → handler falls back to default text
        assert "Invalid tool call" in args[2]

    def test_skips_unconverted(self) -> None:
        handler, conv = _handler()
        msg = _ai([{"name": "read", "args": {}, "id": "good"}])
        handler.process_invalid_tool_calls(["other"], msg)
        conv.add_invalid_tool_call.assert_not_called()


class TestClearAndPreview:
    def test_clear_resets_tracking(self) -> None:
        handler, _ = _handler()
        handler._terminal_tool_calls.append("x")
        handler._file_modification_tool_calls["y"] = "/p"
        handler.clear()
        assert handler._terminal_tool_calls == []
        assert handler._file_modification_tool_calls == {}

    def test_preview_bash(self) -> None:
        assert ToolCallHandler.format_tool_call_preview("bash", {"command": "ls -la"}) == "$ ls -la"

    def test_preview_bash_default(self) -> None:
        assert ToolCallHandler.format_tool_call_preview("bash", {}) == "$ bash"

    def test_preview_tree_with_depth(self) -> None:
        out = ToolCallHandler.format_tool_call_preview("tree", {"path": "/p", "max_depth": 2})
        assert out == "$ tree /p --max-depth=2"

    def test_preview_grep(self) -> None:
        out = ToolCallHandler.format_tool_call_preview("grep", {"pattern": "foo", "path": "/src"})
        assert out == "$ grep foo /src"

    def test_preview_ls_default_path(self) -> None:
        assert ToolCallHandler.format_tool_call_preview("ls", {}) == "$ ls ."

    def test_preview_unknown_returns_none(self) -> None:
        assert ToolCallHandler.format_tool_call_preview("read", {"path": "/x"}) is None
