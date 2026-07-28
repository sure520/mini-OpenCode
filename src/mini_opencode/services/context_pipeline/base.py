"""Context pipeline — base abstractions.

A :class:`ContextPipeline` runs an ordered list of :class:`Stage` objects over
a :class:`PipelineContext`, each stage transforming the message list and/or
enriching the shared ``stats`` dict. This turns context management from a
single "compress when over the line" trigger into an explicit, per-stage,
measurable pipeline (Context Engineering's Write / Select / Compress / Isolate).
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage

_CHARS_PER_TOKEN = 4


def content_to_str(content: Any) -> str:
    """Flatten message content (str or multimodal list) to text.

    Args:
        content: The message content.

    Returns:
        A plain-text representation (image blocks contribute their text only).
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                parts.append(str(part.get("text", "") or ""))
        return "\n".join(parts)
    return str(content or "")


def estimate_message_tokens(messages: list[BaseMessage]) -> int:
    """Rough token estimate for a message list (chars/4 + tool-call args).

    Independent of :class:`ContextCompressor`'s private estimator so stages can
    be measured in isolation.

    Args:
        messages: The message list.

    Returns:
        The estimated token count.
    """
    total = 0
    for msg in messages:
        total += len(content_to_str(getattr(msg, "content", ""))) // _CHARS_PER_TOKEN
        if isinstance(msg, AIMessage) and msg.tool_calls:
            for tc in msg.tool_calls:
                args_str = json.dumps(tc.get("args", {}), ensure_ascii=False)
                total += len(args_str) // _CHARS_PER_TOKEN
    return total


def msg_to_dict(msg: BaseMessage) -> dict[str, Any]:
    """Convert a message to the simple dict shape provider hooks expect."""
    return {
        "role": getattr(msg, "type", "unknown"),
        "content": getattr(msg, "content", str(msg)),
    }


@dataclass
class PipelineContext:
    """Mutable context threaded through the pipeline stages.

    Attributes:
        messages: The working message list (transformed in place by stages).
        query: The current user query (used by the inject stage).
        memory_context: Retrieved memory context block (set by inject).
        compressed: Whether the summarize stage compressed the messages.
        stats: Per-stage and aggregate metrics (token savings, flags).
    """

    messages: list[BaseMessage]
    query: str = ""
    memory_context: str = ""
    compressed: bool = False
    stats: dict[str, Any] = field(default_factory=dict)


class Stage(ABC):
    """A single, independently testable context-management stage."""

    name: str = "stage"

    @abstractmethod
    async def run(self, ctx: PipelineContext) -> PipelineContext:
        """Transform the context and return it.

        Args:
            ctx: The pipeline context.

        Returns:
            The (possibly mutated) pipeline context.
        """
        raise NotImplementedError
