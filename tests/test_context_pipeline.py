"""Tests for the staged context pipeline (Phase 2.1)."""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from mini_opencode.services.context_pipeline import (
    ContextPipeline,
    PipelineContext,
    estimate_message_tokens,
)
from mini_opencode.services.context_pipeline.stages import (
    ArchiveStage,
    DedupStage,
    InjectStage,
    SummarizeStage,
    TruncateStage,
)


# ---- Fakes ----------------------------------------------------------------


class FakeCompressor:
    def __init__(self, should: bool = True) -> None:
        self._should = should
        self._last_compression_savings_pct = 50.0

    def should_compress(self, tokens: int) -> bool:
        return self._should

    async def compress(self, messages: list[Any], *, summarize_fn: Any = None) -> list[Any]:
        # Drop everything but head + tail to simulate compression.
        return [messages[0], messages[-1]]


class FakeSessionManager:
    def __init__(self) -> None:
        self.archived: list[Any] | None = None

    async def archive_before_compression(self, messages: list[Any]) -> None:
        self.archived = list(messages)


class FakeMemoryManager:
    def __init__(self, raw: str = "") -> None:
        self.raw = raw
        self.pre_compress: list[Any] | None = None

    async def on_pre_compress(self, messages: list[Any]) -> None:
        self.pre_compress = messages

    async def prefetch_all(self, query: str) -> str:
        return self.raw


def _dup_messages() -> list:
    return [
        SystemMessage(content="sys"),
        HumanMessage(content="q1"),
        ToolMessage(content="X" * 100, tool_call_id="t1", name="read"),
        AIMessage(content="a1"),
        ToolMessage(content="X" * 100, tool_call_id="t2", name="read"),
        AIMessage(content="a2"),
    ]


# ---- Stage tests ----------------------------------------------------------


@pytest.mark.asyncio
async def test_dedup_collapses_duplicate_tool_outputs() -> None:
    ctx = PipelineContext(messages=_dup_messages())
    ctx = await DedupStage().run(ctx)
    tool_msgs = [m for m in ctx.messages if isinstance(m, ToolMessage)]
    # Newest kept, older duplicate replaced with placeholder.
    assert tool_msgs[-1].content == "X" * 100
    assert "Duplicate tool output removed" in tool_msgs[0].content


@pytest.mark.asyncio
async def test_truncate_shrinks_old_tool_results() -> None:
    long = "Y" * 5000
    messages = [
        SystemMessage(content="sys"),
        ToolMessage(content=long, tool_call_id="t1", name="read"),
        *[HumanMessage(content="pad") for _ in range(8)],
    ]
    ctx = PipelineContext(messages=messages)
    before = estimate_message_tokens(ctx.messages)
    ctx = await TruncateStage(max_tool_result_chars=500, protect_last_n=6).run(ctx)
    after = estimate_message_tokens(ctx.messages)
    assert after < before
    assert "[truncated]" in ctx.messages[1].content


@pytest.mark.asyncio
async def test_archive_runs_only_when_compression_imminent() -> None:
    sm = FakeSessionManager()
    mm = FakeMemoryManager()
    stage = ArchiveStage(FakeCompressor(should=True), sm, mm)
    ctx = await stage.run(PipelineContext(messages=_dup_messages()))
    assert ctx.stats["archive"]["will_compress"] is True
    assert ctx.stats["archive"]["archived"] is True
    assert sm.archived is not None
    assert mm.pre_compress is not None

    sm2 = FakeSessionManager()
    stage2 = ArchiveStage(FakeCompressor(should=False), sm2, FakeMemoryManager())
    ctx2 = await stage2.run(PipelineContext(messages=_dup_messages()))
    assert ctx2.stats["archive"]["will_compress"] is False
    assert sm2.archived is None


@pytest.mark.asyncio
async def test_summarize_compresses_when_over_budget() -> None:
    ctx = PipelineContext(messages=_dup_messages())
    ctx = await SummarizeStage(FakeCompressor(should=True)).run(ctx)
    assert ctx.compressed is True
    assert len(ctx.messages) == 2

    ctx2 = PipelineContext(messages=_dup_messages())
    ctx2 = await SummarizeStage(FakeCompressor(should=False)).run(ctx2)
    assert ctx2.compressed is False
    assert len(ctx2.messages) == 6


@pytest.mark.asyncio
async def test_inject_sets_memory_context() -> None:
    ctx = PipelineContext(messages=_dup_messages(), query="q1")
    ctx = await InjectStage(FakeMemoryManager(raw="recalled fact")).run(ctx)
    assert ctx.memory_context
    assert "recalled fact" in ctx.memory_context
    assert ctx.stats["inject"]["has_context"] is True

    ctx2 = PipelineContext(messages=_dup_messages(), query="q1")
    ctx2 = await InjectStage(FakeMemoryManager(raw="")).run(ctx2)
    assert ctx2.memory_context == ""


# ---- Pipeline tests -------------------------------------------------------


@pytest.mark.asyncio
async def test_pipeline_runs_stages_in_order_and_records_stats() -> None:
    sm = FakeSessionManager()
    mm = FakeMemoryManager(raw="fact")
    pipeline = ContextPipeline(
        [
            DedupStage(),
            TruncateStage(),
            ArchiveStage(FakeCompressor(should=True), sm, mm),
            SummarizeStage(FakeCompressor(should=True)),
            InjectStage(mm),
        ]
    )
    ctx = await pipeline.run(PipelineContext(messages=_dup_messages(), query="q1"))

    names = [s["name"] for s in ctx.stats["stages"]]
    assert names == ["dedup", "truncate", "archive", "summarize", "inject"]
    for key in (
        "total_tokens_before",
        "total_tokens_after",
        "total_saved_tokens",
        "total_saved_pct",
        "compressed",
    ):
        assert key in ctx.stats
    assert ctx.stats["compressed"] is True
    assert ctx.stats["total_tokens_after"] <= ctx.stats["total_tokens_before"]
    assert ctx.memory_context


@pytest.mark.asyncio
async def test_pipeline_no_compression_preserves_messages() -> None:
    mm = FakeMemoryManager(raw="")
    pipeline = ContextPipeline(
        [
            DedupStage(),
            SummarizeStage(FakeCompressor(should=False)),
            InjectStage(mm),
        ]
    )
    original = _dup_messages()
    ctx = await pipeline.run(PipelineContext(messages=list(original), query="q1"))
    assert ctx.compressed is False
    # Dedup may collapse a duplicate but count stays the same (placeholder).
    assert len(ctx.messages) == len(original)
