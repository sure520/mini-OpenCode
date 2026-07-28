"""Archive stage — snapshot full history before compression (Write)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from mini_opencode.services.context_pipeline.base import (
    PipelineContext,
    Stage,
    estimate_message_tokens,
    msg_to_dict,
)

if TYPE_CHECKING:
    from mini_opencode.services.memory.compressor import ContextCompressor
    from mini_opencode.services.memory.manager import MemoryManager
    from mini_opencode.services.session_manager import SessionManager


class ArchiveStage(Stage):
    """Persist the full message history right before it would be compressed.

    Runs *before* :class:`SummarizeStage` so the pre-compression snapshot is
    complete and can later be restored (archive > checkpointer > JSON). Only
    archives when the compressor signals that compression is imminent, so
    normal turns pay no cost.
    """

    name = "archive"

    def __init__(
        self,
        compressor: "ContextCompressor | None",
        session_manager: "SessionManager | None" = None,
        memory_manager: "MemoryManager | None" = None,
    ) -> None:
        """Initialise the stage.

        Args:
            compressor: The context compressor (provides the trigger decision).
            session_manager: Session manager used to archive the snapshot.
            memory_manager: Memory manager notified via ``on_pre_compress``.
        """
        self.compressor = compressor
        self.session_manager = session_manager
        self.memory_manager = memory_manager

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        will_compress = bool(
            self.compressor
            and self.compressor.should_compress(estimate_message_tokens(ctx.messages))
        )
        info = {"will_compress": will_compress, "archived": False}
        if will_compress and self.session_manager:
            await self.session_manager.archive_before_compression(
                cast("list[Any]", ctx.messages)
            )
            info["archived"] = True
        if will_compress and self.memory_manager:
            await self.memory_manager.on_pre_compress(
                [msg_to_dict(m) for m in ctx.messages]
            )
        ctx.stats["archive"] = info
        return ctx
