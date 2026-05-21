"""Backward-compatible re-export — all types now live in ``models.evaluation``."""

from mini_opencode.models.evaluation import *  # noqa: F401,F403
from mini_opencode.models.evaluation import (  # explicit re-exports for type-checkers
    EvaluationSnapshot,
    HealthStatus,
    MetricCategory,
    TARGET_THRESHOLDS,
)
