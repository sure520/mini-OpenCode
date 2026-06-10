"""Importance-based sliding window for message retention.

Selects which messages to keep within a token budget using recency
and importance heuristics.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from mini_opencode.services.context_window.token_counter import TokenCounter

logger = structlog.get_logger(__name__)

_MIN_RECENT = 4
_SYSTEM_PROMPT_WEIGHT = 1.0
_HUMAN_WEIGHT = 0.6
_AI_TOOL_CALL_WEIGHT = 0.8
_AI_NO_TOOLS_WEIGHT = 0.3
_TOOL_RESULT_WEIGHT = 0.7


@dataclass
class _ScoredMessage:
    message: Any
    score: float
    index: int


class SlidingWindowManager:
    """Importance-based sliding window for retaining key messages.

    When the message history exceeds the token budget, this manager
    selects which messages to keep based on:

    1. **System prompts**: Always kept (they define agent behavior).
    2. **Recency**: The most recent N messages are always kept.
    3. **Tool-call chains**: Messages with tool_calls and their results
       form atomic units that must be kept together.
    4. **Importance scoring**: Remaining messages are scored and the
       lowest-scoring ones are dropped until the budget fits.

    Args:
        token_counter: For accurate token counting.
        max_tokens: Token budget for message history.
        min_recent_messages: Minimum number of recent messages to retain.
    """

    def __init__(
        self,
        token_counter: TokenCounter,
        max_tokens: int,
        min_recent_messages: int = _MIN_RECENT,
    ) -> None:
        self._counter = token_counter
        self._max_tokens = max_tokens
        self._min_recent = min_recent_messages

    def select_messages(self, messages: list[Any]) -> list[Any]:
        """Select which messages to keep within the token budget.

        Returns a new list — the original is not mutated.
        """
        if not messages:
            return []

        current_tokens = self._counter.count_messages(messages)
        if current_tokens <= self._max_tokens:
            return list(messages)

        # Phase 1: Identify protected messages
        protected: set[int] = set()
        tool_result_ids: set[str] = set()

        for i, msg in enumerate(messages):
            if isinstance(msg, SystemMessage):
                protected.add(i)
            if isinstance(msg, AIMessage) and msg.tool_calls:
                protected.add(i)
                for tc in msg.tool_calls:
                    tc_id = tc.get("id", "") if isinstance(tc, dict) else ""
                    if tc_id:
                        tool_result_ids.add(tc_id)
            if isinstance(msg, ToolMessage):
                tc_id = getattr(msg, "tool_call_id", "")
                if tc_id in tool_result_ids:
                    protected.add(i)

        # Phase 2: Protect recent messages
        recent_start = max(0, len(messages) - self._min_recent)
        for i in range(recent_start, len(messages)):
            protected.add(i)

        # Phase 3: Score unprotected messages
        scored = [
            _ScoredMessage(msg, self._score_message(msg, i, len(messages)), i)
            for i, msg in enumerate(messages)
            if i not in protected
        ]
        scored.sort(key=lambda s: s.score)

        # Phase 4: Drop lowest-scoring until budget fits
        # Build the final list incrementally
        drop_indices: set[int] = set()
        for s in scored:
            drop_indices.add(s.index)
            kept = [
                m for i, m in enumerate(messages)
                if i not in drop_indices
            ]
            if self._counter.count_messages(kept) <= self._max_tokens:
                break

        result = [
            m for i, m in enumerate(messages)
            if i not in drop_indices
        ]

        logger.info(
            "sliding_window.applied",
            original_count=len(messages),
            kept_count=len(result),
            original_tokens=current_tokens,
            final_tokens=self._counter.count_messages(result),
        )
        return result

    def _score_message(self, msg: Any, index: int, total: int) -> float:
        """Score a message for retention priority (higher = keep)."""
        recency_bonus = index / max(1, total) * 0.2

        if isinstance(msg, HumanMessage):
            return _HUMAN_WEIGHT + recency_bonus
        if isinstance(msg, AIMessage):
            if msg.tool_calls:
                return _AI_TOOL_CALL_WEIGHT + recency_bonus
            return _AI_NO_TOOLS_WEIGHT + recency_bonus
        if isinstance(msg, ToolMessage):
            return _TOOL_RESULT_WEIGHT + recency_bonus
        return 0.3 + recency_bonus
