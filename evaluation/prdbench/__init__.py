"""PRDBench evaluation package.

PRDBench is a benchmark of 50 real-world Python project tasks, each requiring
an agent to implement a complete CLI application from a Product Requirements
Document (PRD). Evaluation uses Agent-as-a-Judge with structured scoring.

Components:
    - models: Data models for tasks, results, and suite results
    - dataset: Task loader and subset selector
    - workspace: Isolated workspace management (copy task files)
    - evaluator: Scoring, report parsing, and programmatic checks
    - runner: End-to-end evaluation pipeline orchestrator
"""

from evaluation.prdbench.models import (
    PRDBenchResult,
    PRDBenchSuiteResult,
    PRDBenchTask,
    PRDMetric,
    PRDMetricResult,
    PRDTestPlan,
)
from evaluation.prdbench.workspace import PRDWorkspace

__all__ = [
    "PRDBenchTask",
    "PRDBenchResult",
    "PRDBenchSuiteResult",
    "PRDMetric",
    "PRDMetricResult",
    "PRDTestPlan",
    "PRDWorkspace",
]
