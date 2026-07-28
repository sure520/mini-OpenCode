"""Context pipeline stages (dedup / truncate / archive / summarize / inject)."""

from mini_opencode.services.context_pipeline.stages.archive import ArchiveStage
from mini_opencode.services.context_pipeline.stages.dedup import DedupStage
from mini_opencode.services.context_pipeline.stages.inject import InjectStage
from mini_opencode.services.context_pipeline.stages.summarize import SummarizeStage
from mini_opencode.services.context_pipeline.stages.truncate import TruncateStage

__all__ = [
    "DedupStage",
    "TruncateStage",
    "ArchiveStage",
    "SummarizeStage",
    "InjectStage",
]
