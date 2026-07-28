"""Proactive token-budget gate for context management (Phase 2.2).

Estimates prompt tokens each turn using tiktoken (accurate) with a cheap
char-based fallback, then delegates the trigger decision to the compressor's
anti-thrash / cooldown state machine. This makes compression a *proactive
budget check* rather than a reactive "over the line" rescue.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from mini_opencode.services.context_pipeline.base import (
    estimate_message_tokens,
)

if TYPE_CHECKING:
    from langchain_core.messages import BaseMessage

    from mini_opencode.services.context_window.token_counter import TokenCounter
    from mini_opencode.services.memory.compressor import ContextCompressor


class ContextBudget:
    """Estimate token usage and decide when to run the context pipeline."""

    def __init__(
        self,
        *,
        compressor: "ContextCompressor",
        context_length: int = 128_000,
        model_name: str = "default",
    ) -> None:
        """Initialise the budget.

        Args:
            compressor: The compressor whose threshold + anti-thrash state
                governs the trigger decision.
            context_length: Total context window size in tokens.
            model_name: Model name for tiktoken encoding selection.
        """
        self.compressor = compressor
        self.context_length = context_length
        self._counter = self._build_counter(model_name)

    @staticmethod
    def _build_counter(model_name: str) -> "TokenCounter | None":
        """Build a tiktoken counter, or ``None`` if unavailable."""
        try:
            from mini_opencode.services.context_window.token_counter import TokenCounter

            return TokenCounter(model_name)
        except Exception:
            return None

    def estimate(self, messages: list["BaseMessage"]) -> int:
        """Estimate prompt tokens for ``messages`` (tiktoken, else char/4)."""
        if self._counter is not None:
            try:
                return int(self._counter.count_messages(messages))
            except Exception:
                pass
        return estimate_message_tokens(messages)

    def usage_pct(self, messages: list["BaseMessage"]) -> float:
        """Return context-window usage as a percentage."""
        if not self.context_length:
            return 0.0
        return self.estimate(messages) / self.context_length * 100.0

    def should_trigger(self, messages: list["BaseMessage"]) -> bool:
        """Whether the context pipeline should compress now.

        Delegates to :meth:`ContextCompressor.should_compress`, which applies
        the threshold and the anti-thrash guard (skip after two ineffective
        compressions).

        Args:
            messages: The current message list.

        Returns:
            ``True`` when compression should run this turn.
        """
        return self.compressor.should_compress(self.estimate(messages))
