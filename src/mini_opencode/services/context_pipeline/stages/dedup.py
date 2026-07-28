"""Dedup stage — remove exact-duplicate tool outputs (Compress)."""

from __future__ import annotations

from langchain_core.messages import BaseMessage, ToolMessage

from mini_opencode.services.context_pipeline.base import (
    PipelineContext,
    Stage,
    content_to_str,
)

_PLACEHOLDER = "[Duplicate tool output removed to save context]"


class DedupStage(Stage):
    """Replace older duplicate ToolMessage outputs with a short placeholder.

    Keeps the newest occurrence of each identical tool result (compared on the
    first 500 chars) and collapses earlier duplicates. Tool-call pairing is
    preserved (``tool_call_id`` is retained).
    """

    name = "dedup"

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        seen: set[str] = set()
        out_reversed: list[BaseMessage] = []
        for msg in reversed(ctx.messages):
            if isinstance(msg, ToolMessage):
                key = content_to_str(msg.content)[:500]
                if key and key in seen:
                    out_reversed.append(
                        ToolMessage(
                            content=_PLACEHOLDER,
                            tool_call_id=msg.tool_call_id,
                            name=getattr(msg, "name", ""),
                        )
                    )
                    continue
                seen.add(key)
            out_reversed.append(msg)
        ctx.messages = list(reversed(out_reversed))
        return ctx
