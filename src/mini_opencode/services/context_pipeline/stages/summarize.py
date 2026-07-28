"""Summarize stage — LLM/tool-prune compression of middle turns (Compress)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from mini_opencode.services.context_pipeline.base import (
    PipelineContext,
    Stage,
    estimate_message_tokens,
)

if TYPE_CHECKING:
    from mini_opencode.services.memory.compressor import ContextCompressor


class SummarizeStage(Stage):
    """Compress the message list via :class:`ContextCompressor` when over budget.

    Delegates the actual multi-stage compression (tool pruning + LLM summary of
    middle turns) to the compressor, which also carries the anti-thrash and
    failure-cooldown state machine.
    """

    name = "summarize"

    def __init__(
        self,
        compressor: "ContextCompressor | None",
        summarize_fn: Any | None = None,
    ) -> None:
        """Initialise the stage.

        Args:
            compressor: The context compressor.
            summarize_fn: Optional async ``(prompt) -> str`` for LLM summaries.
        """
        self.compressor = compressor
        self.summarize_fn = summarize_fn

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        if not self.compressor:
            return ctx
        tokens = estimate_message_tokens(ctx.messages)
        if not self.compressor.should_compress(tokens):
            ctx.stats["summarize"] = {"triggered": False}
            return ctx
        compressed = await self.compressor.compress(
            ctx.messages, summarize_fn=self.summarize_fn
        )
        ctx.messages = compressed
        ctx.compressed = True
        ctx.stats["summarize"] = {
            "triggered": True,
            "savings_pct": getattr(
                self.compressor, "_last_compression_savings_pct", 0.0
            ),
        }
        return ctx
