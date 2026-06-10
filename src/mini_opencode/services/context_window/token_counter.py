"""Accurate token counting using tiktoken with model-aware encoding selection."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import structlog
import tiktoken

logger = structlog.get_logger(__name__)

_MODEL_ENCODING_MAP: list[tuple[str, str]] = [
    ("gpt-4o-mini", "o200k_base"),
    ("gpt-4o", "o200k_base"),
    ("gpt-4-turbo", "cl100k_base"),
    ("gpt-4", "cl100k_base"),
    ("gpt-3.5-turbo", "cl100k_base"),
    ("gpt-3.5", "cl100k_base"),
    ("o4-mini", "o200k_base"),
    ("o3", "o200k_base"),
    ("o1", "o200k_base"),
    ("text-embedding-3", "cl100k_base"),
    ("claude", "cl100k_base"),
    ("deepseek", "cl100k_base"),
]

_MESSAGE_OVERHEAD_TOKENS = 3
_TOOL_CALL_OVERHEAD = 9


class TokenCounter:
    """Count tokens in text and messages using tiktoken.

    Uses model name to select the correct encoding.  Falls back to
    ``cl100k_base`` for unknown models (a reasonable approximation
    for most modern tokenizers).

    Args:
        model_name: Model identifier (e.g. ``"gpt-4o"``, ``"deepseek-v3"``).
    """

    def __init__(self, model_name: str = "default") -> None:
        self._model_name = model_name
        self._encoding_name = _resolve_encoding(model_name)
        self._encoding = _get_encoding(self._encoding_name)

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def encoding_name(self) -> str:
        return self._encoding_name

    def count(self, text: str) -> int:
        """Count tokens in a plain text string."""
        if not text:
            return 0
        return len(self._encoding.encode(text))

    def count_messages(self, messages: list[Any]) -> int:
        """Count tokens for a list of messages using the OpenAI formula.

        Each message: ``3 + name_overhead + content_tokens``.
        Tool calls and tool results have additional overhead.
        """
        total = 0
        for msg in messages:
            total += _MESSAGE_OVERHEAD_TOKENS
            content = getattr(msg, "content", "")
            if content:
                text = content if isinstance(content, str) else str(content)
                total += self.count(text)

            # Additional overhead for tool calls
            tool_calls = getattr(msg, "tool_calls", None)
            if tool_calls:
                total += _TOOL_CALL_OVERHEAD
                for tc in tool_calls:
                    if isinstance(tc, dict):
                        total += self.count(str(tc.get("name", "")))
                        total += self.count(str(tc.get("args", "")))
                    else:
                        total += self.count(str(tc))

            # Tool call id overhead on ToolMessage
            tc_id = getattr(msg, "tool_call_id", None)
            if tc_id:
                total += self.count(str(tc_id))
        return total

    def count_tool_definitions(self, tools: list[Any]) -> int:
        """Count tokens consumed by tool definitions sent to the model."""
        total = 0
        for tool in tools:
            if hasattr(tool, "name"):
                total += self.count(tool.name)
            if hasattr(tool, "description") and tool.description:
                total += self.count(tool.description)
            if hasattr(tool, "args_schema") and tool.args_schema:
                try:
                    schema = tool.args_schema.model_json_schema()
                    total += self.count(str(schema))
                except Exception:
                    pass
        return total


@lru_cache(maxsize=32)
def _get_encoding(name: str) -> tiktoken.Encoding:
    return tiktoken.get_encoding(name)


@lru_cache(maxsize=128)
def _resolve_encoding(model_name: str) -> str:
    """Find the tiktoken encoding name for a model."""
    lower = model_name.lower()
    for prefix, enc in _MODEL_ENCODING_MAP:
        if lower.startswith(prefix):
            return enc

    # Heuristic for models not in the map
    if any(k in lower for k in ("gpt", "o1", "o3", "o4")):
        return "o200k_base"

    logger.debug("token_counter.unknown_model", model=model_name)
    return "cl100k_base"
