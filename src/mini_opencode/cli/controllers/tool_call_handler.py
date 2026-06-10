"""Tool call display handler for the AgentController.

Extracted from AgentController to keep the God Object focused.
Handles rendering ToolCallBlock widgets, tracking terminal/file
tool calls for result routing, and formatting tool call previews.
"""

import logging
from typing import Any, Callable

from langchain_core.messages import AIMessage, ToolMessage
from mini_opencode.cli.components.toad import ToadConversation


class ToolCallHandler:
    """Handles tool call display and result routing.

    Owns the tracking lists that were previously scattered across
    AgentController (``_terminal_tool_calls``, ``_file_modification_tool_calls``).
    """

    def __init__(
        self,
        conv: ToadConversation,
        log: logging.Logger,
        get_plan_view: Callable[[], Any] | None = None,
    ):
        self._conv = conv
        self._log = log
        self._get_plan_view = get_plan_view
        self._terminal_tool_calls: list[str] = []
        self._file_modification_tool_calls: dict[str, str] = {}

    def clear(self) -> None:
        """Clear tracking lists (called on session clear/load)."""
        self._terminal_tool_calls = []
        self._file_modification_tool_calls = {}

    def process_tool_call_message(self, message: AIMessage) -> None:
        """Add ToolCallBlock widgets for each tool call in the message."""
        conv = self._conv

        for tool_call in message.tool_calls:
            self.process_tool_call_message_single(tool_call, conv)

    def process_tool_call_message_single(
        self, tool_call: dict[str, Any], conv: Any
    ) -> None:
        """Process a single tool call dict, creating a ToolCallBlock."""
        tool_name = tool_call["name"]
        tool_args = tool_call["args"]
        tool_id = tool_call.get("id")

        self._log.info(
            "tool_call",
            tool=tool_name,
            tool_id=tool_id,
            args_preview=str(tool_args)[:500],
        )

        conv.add_tool_call(tool_name, tool_args, tool_id)

        if tool_name in {"bash", "tree", "grep", "ls"} and tool_id:
            self._terminal_tool_calls.append(tool_id)
        elif tool_name in {"write", "edit"} and tool_id:
            self._file_modification_tool_calls[tool_id] = tool_args["path"]

        if tool_name == "todo_write" and self._get_plan_view:
            plan_view = self._get_plan_view()
            if plan_view:
                    plan_view.update_from_todos(tool_args.get("todos", []))

    def process_invalid_tool_calls(
        self,
        converted_ids: list[str],
        message: AIMessage,
    ) -> None:
        """Display error blocks for invalid tool calls the middleware converted."""
        converted_set = set(converted_ids)
        for tc in message.tool_calls:
            if tc.get("id") not in converted_set:
                continue
            tool_name = tc.get("name", "unknown")
            raw_args = str(tc.get("args", ""))
            err = tc.get("error") or "Invalid tool call arguments"
            self._conv.add_invalid_tool_call(tool_name, raw_args, err)
            self._log.info(
                "invalid_tool_call_displayed",
                tool=tool_name,
                args_preview=raw_args[:200],
            )

    def process_tool_message(self, message: ToolMessage) -> None:
        """Attach tool results to the corresponding ToolCallBlock."""
        conv = self._conv
        tool_call_id = message.tool_call_id
        content_str = str(message.content)

        self._log.info(
            "tool_result",
            tool_call_id=tool_call_id,
            result_length=len(content_str),
            status=message.status if hasattr(message, 'status') else None,
        )

        if tool_call_id:
            conv.add_tool_result(tool_call_id, content_str)

            if tool_call_id in self._terminal_tool_calls:
                self._terminal_tool_calls.remove(tool_call_id)
            if tool_call_id in self._file_modification_tool_calls:
                del self._file_modification_tool_calls[tool_call_id]

    @staticmethod
    def format_tool_call_preview(
        tool_name: str, tool_args: dict[str, Any]
    ) -> str | None:
        """Format a tool call for display in the sidebar."""
        if tool_name == "bash":
            command = tool_args.get("command")
            return f"$ {command}" if command else "$ bash"
        if tool_name == "tree":
            path = tool_args.get("path") or "."
            max_depth = tool_args.get("max_depth")
            depth_part = f" --max-depth={max_depth}" if max_depth is not None else ""
            return f"$ tree {path}{depth_part}"
        if tool_name == "grep":
            pattern = tool_args.get("pattern")
            path = tool_args.get("path")
            parts: list[str] = ["$ grep"]
            if pattern:
                parts.append(str(pattern))
            if path:
                parts.append(str(path))
            return " ".join(parts)
        if tool_name == "ls":
            path = tool_args.get("path") or "."
            return f"$ ls {path}"
        return None
