"""ContextPipeline — ordered execution of context-management stages.

The pipeline runs stages in order, measuring each stage's token delta and
accumulating aggregate savings into :attr:`PipelineContext.stats`. The default
lineup maps onto Context Engineering's four boards:

    dedup + truncate + summarize -> Compress
    archive                       -> Write
    inject                        -> Select

(Subagent context Isolate lives in the subagents layer, not here.)

``archive`` deliberately runs *before* ``summarize`` so the pre-compression
snapshot is the complete history, not the summarized one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from mini_opencode.services.context_pipeline.base import (
    PipelineContext,
    Stage,
    estimate_message_tokens,
)
from mini_opencode.services.context_pipeline.stages import (
    ArchiveStage,
    DedupStage,
    InjectStage,
    SummarizeStage,
    TruncateStage,
)

if TYPE_CHECKING:
    from mini_opencode.services.memory.compressor import ContextCompressor
    from mini_opencode.services.memory.manager import MemoryManager
    from mini_opencode.services.session_manager import SessionManager


class ContextPipeline:
    """Run an ordered list of stages, tracking per-stage token savings."""

    def __init__(self, stages: list[Stage]) -> None:
        """Initialise the pipeline.

        Args:
            stages: Ordered stages to execute.
        """
        self.stages = stages

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        """Execute all stages in order and record aggregate stats.

        Args:
            ctx: The input pipeline context.

        Returns:
            The transformed pipeline context with populated ``stats``.
        """
        stage_stats: list[dict[str, Any]] = []
        total_before = estimate_message_tokens(ctx.messages)
        for stage in self.stages:
            before = estimate_message_tokens(ctx.messages)
            ctx = await stage.run(ctx)
            after = estimate_message_tokens(ctx.messages)
            stage_stats.append(
                {
                    "name": stage.name,
                    "tokens_before": before,
                    "tokens_after": after,
                    "saved": before - after,
                }
            )
        total_after = estimate_message_tokens(ctx.messages)
        saved = total_before - total_after
        ctx.stats["stages"] = stage_stats
        ctx.stats["total_tokens_before"] = total_before
        ctx.stats["total_tokens_after"] = total_after
        ctx.stats["total_saved_tokens"] = saved
        ctx.stats["total_saved_pct"] = (
            (saved / total_before * 100.0) if total_before else 0.0
        )
        ctx.stats["compressed"] = ctx.compressed
        return ctx


def build_default_pipeline(
    *,
    compressor: "ContextCompressor | None",
    memory_manager: "MemoryManager | None",
    session_manager: "SessionManager | None" = None,
    summarize_fn: Any | None = None,
) -> ContextPipeline:
    """Build the standard five-stage context pipeline.

    Args:
        compressor: The context compressor for summarization.
        memory_manager: The memory manager for prefetch/inject.
        session_manager: Session manager for pre-compression archiving.
        summarize_fn: Optional async summarizer for the compression stage.

    Returns:
        A configured :class:`ContextPipeline`.
    """
    return ContextPipeline(
        [
            DedupStage(),
            TruncateStage(),
            ArchiveStage(compressor, session_manager, memory_manager),
            SummarizeStage(compressor, summarize_fn),
            InjectStage(memory_manager),
        ]
    )
