"""Inject stage — retrieve and attach memory context (Select)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from mini_opencode.services.context_pipeline.base import PipelineContext, Stage

if TYPE_CHECKING:
    from mini_opencode.services.memory.manager import MemoryManager


class InjectStage(Stage):
    """Prefetch memory for the current query and attach the context block.

    This is the retrieval/Select board of Context Engineering: relevant prior
    knowledge is pulled in and set on ``ctx.memory_context`` for the middleware
    to merge into the system prompt.
    """

    name = "inject"

    def __init__(self, memory_manager: "MemoryManager | None") -> None:
        """Initialise the stage.

        Args:
            memory_manager: The memory manager used to prefetch context.
        """
        self.memory_manager = memory_manager

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        if not self.memory_manager or not ctx.query:
            return ctx
        from mini_opencode.services.memory.manager import build_memory_context_block

        raw = await self.memory_manager.prefetch_all(ctx.query)
        ctx.memory_context = build_memory_context_block(raw)
        ctx.stats["inject"] = {"has_context": bool(ctx.memory_context)}
        return ctx
