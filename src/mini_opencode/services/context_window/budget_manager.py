"""Context budget tracking — manages token allocation across the context window."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog

from mini_opencode.services.context_window.token_counter import TokenCounter

logger = structlog.get_logger(__name__)

_DEFAULT_CONTEXT_LIMIT = 128000
_OUTPUT_RESERVATION = 4096
_CRITICAL_THRESHOLD = 0.9


@dataclass
class ContextBudget:
    """Tracks token usage across categories within the context window."""

    total_limit: int
    system_prompt_tokens: int = 0
    message_history_tokens: int = 0
    memory_context_tokens: int = 0
    tool_definitions_tokens: int = 0
    output_reservation: int = _OUTPUT_RESERVATION

    @property
    def used(self) -> int:
        return (
            self.system_prompt_tokens
            + self.message_history_tokens
            + self.memory_context_tokens
            + self.tool_definitions_tokens
            + self.output_reservation
        )

    @property
    def remaining(self) -> int:
        return max(0, self.total_limit - self.used)

    @property
    def remaining_for_messages(self) -> int:
        """Tokens available for message history after fixed allocations."""
        fixed = (
            self.system_prompt_tokens
            + self.memory_context_tokens
            + self.tool_definitions_tokens
            + self.output_reservation
        )
        return max(0, self.total_limit - fixed)

    @property
    def is_critical(self) -> bool:
        """True when > 90% of the context window is used."""
        return self.used / self.total_limit >= _CRITICAL_THRESHOLD

    @property
    def usage_ratio(self) -> float:
        return min(1.0, self.used / self.total_limit)


class ContextBudgetManager:
    """Allocates and tracks token usage across the context window.

    Args:
        model_name: Model identifier for token counting.
        total_limit: Context window size in tokens. If None, auto-detect.
        memory_context_reservation: Tokens reserved for injected memory.
    """

    _MODEL_LIMITS: dict[str, int] = {
        "gpt-4o": 128000,
        "gpt-4o-mini": 128000,
        "gpt-4-turbo": 128000,
        "gpt-4": 8192,
        "gpt-3.5-turbo": 16385,
        "claude": 200000,
        "deepseek": 128000,
    }

    def __init__(
        self,
        model_name: str,
        total_limit: int | None = None,
        memory_context_reservation: int = 3000,
    ) -> None:
        self._counter = TokenCounter(model_name)
        self._budget = ContextBudget(
            total_limit=total_limit or self._detect_limit(model_name),
        )
        self._memory_reservation = memory_context_reservation

    @property
    def budget(self) -> ContextBudget:
        return self._budget

    @property
    def counter(self) -> TokenCounter:
        return self._counter

    def allocate_system_prompt(self, text: str) -> int:
        """Record system prompt token usage."""
        tokens = self._counter.count(text)
        self._budget.system_prompt_tokens = tokens
        logger.debug(
            "budget.system_prompt_allocated",
            tokens=tokens,
            remaining=self._budget.remaining,
        )
        return tokens

    def allocate_tool_definitions(self, tools: list[Any]) -> int:
        """Record token usage for tool definitions."""
        tokens = self._counter.count_tool_definitions(tools)
        self._budget.tool_definitions_tokens = tokens
        return tokens

    def allocate_memory_context(self, text: str) -> int:
        """Allocate tokens for memory context.

        Truncates the text if it exceeds the memory reservation.
        Returns the number of tokens actually used.
        """
        max_chars = self._memory_reservation * 4  # ~4 chars per token
        if len(text) > max_chars:
            text = text[:max_chars] + "..."
        tokens = self._counter.count(text)
        self._budget.memory_context_tokens = tokens
        return tokens

    def update_message_history(self, messages: list[Any]) -> int:
        """Recalculate message history token usage."""
        tokens = self._counter.count_messages(messages)
        self._budget.message_history_tokens = tokens
        return tokens

    def should_summarize(self, messages: list[Any]) -> bool:
        """Check if message history warrants summarization."""
        tokens = self._counter.count_messages(messages)
        return tokens > self._budget.remaining_for_messages * 0.8

    def get_available_for_message(self) -> int:
        """How many tokens are available for a new message (including output)."""
        return self._budget.remaining_for_messages

    def _detect_limit(self, model_name: str) -> int:
        lower = model_name.lower()
        for prefix, limit in self._MODEL_LIMITS.items():
            if lower.startswith(prefix):
                return limit
        return _DEFAULT_CONTEXT_LIMIT
