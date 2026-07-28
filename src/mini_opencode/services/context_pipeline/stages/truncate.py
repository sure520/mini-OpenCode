"""Truncate stage — cap oversized tool outputs and tool-call args (Compress)."""

from __future__ import annotations

from langchain_core.messages import AIMessage, ToolMessage

from mini_opencode.services.context_pipeline.base import (
    PipelineContext,
    Stage,
    content_to_str,
)

_ARG_SUFFIX = "...[truncated]"


class TruncateStage(Stage):
    """Truncate long tool results and tool-call arguments outside the tail.

    Recent messages (the last ``protect_last_n``) are never touched so the
    active working set stays intact. Older, oversized tool outputs and bulky
    tool-call argument strings are shortened.
    """

    name = "truncate"

    def __init__(
        self,
        max_tool_result_chars: int = 2000,
        max_arg_chars: int = 500,
        protect_last_n: int = 6,
    ) -> None:
        """Initialise the stage.

        Args:
            max_tool_result_chars: Char cap for old ToolMessage content.
            max_arg_chars: Char cap for a single tool-call argument value.
            protect_last_n: Number of trailing messages to leave untouched.
        """
        self.max_tool_result_chars = max_tool_result_chars
        self.max_arg_chars = max_arg_chars
        self.protect_last_n = protect_last_n

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        messages = ctx.messages
        protect_from = max(0, len(messages) - self.protect_last_n)
        out = []
        for i, msg in enumerate(messages):
            if i >= protect_from:
                out.append(msg)
                continue
            if isinstance(msg, ToolMessage):
                text = content_to_str(msg.content)
                if len(text) > self.max_tool_result_chars:
                    out.append(
                        ToolMessage(
                            content=text[: self.max_tool_result_chars] + _ARG_SUFFIX,
                            tool_call_id=msg.tool_call_id,
                            name=getattr(msg, "name", ""),
                        )
                    )
                    continue
            if isinstance(msg, AIMessage) and msg.tool_calls:
                out.append(self._truncate_tool_calls(msg))
                continue
            out.append(msg)
        ctx.messages = out
        return ctx

    def _truncate_tool_calls(self, msg: AIMessage) -> AIMessage:
        """Return a copy of ``msg`` with oversized tool-call args truncated."""
        modified = False
        new_calls = []
        for tc in msg.tool_calls:
            args = tc.get("args", {})
            shrunk = {}
            for key, value in args.items() if isinstance(args, dict) else []:
                if isinstance(value, str) and len(value) > self.max_arg_chars:
                    shrunk[key] = value[: self.max_arg_chars] + _ARG_SUFFIX
                    modified = True
                else:
                    shrunk[key] = value
            new_calls.append({**tc, "args": shrunk if isinstance(args, dict) else args})
        if not modified:
            return msg
        return AIMessage(content=msg.content, tool_calls=new_calls)
