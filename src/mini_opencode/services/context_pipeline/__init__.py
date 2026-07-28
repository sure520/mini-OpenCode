"""Context pipeline — staged, measurable context-window management.

Public API:
    - :class:`PipelineContext`, :class:`Stage` (base abstractions)
    - :class:`ContextPipeline`, :func:`build_default_pipeline`
    - :class:`ContextBudget` (proactive token-budget gate)
    - the five stages (dedup / truncate / archive / summarize / inject)
"""

from mini_opencode.services.context_pipeline.base import (
    PipelineContext,
    Stage,
    estimate_message_tokens,
)
from mini_opencode.services.context_pipeline.budget import ContextBudget
from mini_opencode.services.context_pipeline.pipeline import (
    ContextPipeline,
    build_default_pipeline,
)
from mini_opencode.services.context_pipeline.stages import (
    ArchiveStage,
    DedupStage,
    InjectStage,
    SummarizeStage,
    TruncateStage,
)

__all__ = [
    "PipelineContext",
    "Stage",
    "estimate_message_tokens",
    "ContextPipeline",
    "build_default_pipeline",
    "ContextBudget",
    "DedupStage",
    "TruncateStage",
    "ArchiveStage",
    "SummarizeStage",
    "InjectStage",
]
