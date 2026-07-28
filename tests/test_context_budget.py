"""Tests for the proactive token budget + debounce state machine (Phase 2.2)."""

from __future__ import annotations

import time

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from mini_opencode.services.context_pipeline import ContextBudget
from mini_opencode.services.memory.compressor import ContextCompressor


def _compressor(context_length: int = 40_000) -> ContextCompressor:
    return ContextCompressor(
        context_length=context_length,
        threshold_percent=0.50,
        protect_first_n=3,
    )


def _big_messages(char_count: int) -> list:
    return [
        SystemMessage(content="sys"),
        HumanMessage(content="A" * char_count),
        AIMessage(content="B" * char_count),
    ]


def test_over_threshold_triggers() -> None:
    """Usage above the compression threshold triggers compression."""
    comp = _compressor(context_length=40_000)
    budget = ContextBudget(compressor=comp, context_length=40_000)
    # threshold_tokens = max(20000, 16000) = 20000; feed >20000 tokens worth.
    messages = _big_messages(60_000)  # ~30k+ tokens (chars/4 or tiktoken)
    assert budget.estimate(messages) >= comp.threshold_tokens
    assert budget.should_trigger(messages) is True


def test_under_threshold_does_not_trigger() -> None:
    """Small conversations stay under budget."""
    comp = _compressor(context_length=200_000)
    budget = ContextBudget(compressor=comp, context_length=200_000)
    messages = _big_messages(50)
    assert budget.should_trigger(messages) is False


def test_anti_thrash_skips_after_two_ineffective() -> None:
    """After two ineffective compressions the budget stops triggering."""
    comp = _compressor(context_length=40_000)
    comp._ineffective_compression_count = 2
    budget = ContextBudget(compressor=comp, context_length=40_000)
    messages = _big_messages(60_000)
    # Even though over threshold, anti-thrash guard suppresses compression.
    assert budget.should_trigger(messages) is False


def test_usage_pct_is_reasonable() -> None:
    """usage_pct reflects the fraction of the window in use."""
    comp = _compressor(context_length=40_000)
    budget = ContextBudget(compressor=comp, context_length=40_000)
    pct = budget.usage_pct(_big_messages(40_000))
    assert 0.0 < pct <= 100.0


@pytest.mark.asyncio
async def test_summary_cooldown_blocks_retry() -> None:
    """During the failure cooldown the LLM summary step is skipped."""
    comp = _compressor()
    comp._summary_failure_cooldown_until = time.time() + 600

    async def _fn(_prompt: str) -> str:
        raise AssertionError("summarizer must not be called during cooldown")

    middle = [HumanMessage(content="x"), AIMessage(content="y")]
    result = await comp._summarize_middle(middle, _fn)
    assert result is None
