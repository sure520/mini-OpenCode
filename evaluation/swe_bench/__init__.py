"""SWE-bench Verified evaluation module.

Provides an independent evaluation runner for SWE-bench Verified dataset,
with git-based environment management and test-driven evaluation.

Components:
    - models: Data models for SWE-bench instances and results
    - dataset: Parquet loader and subset selector
    - environment: Git clone/worktree + uv venv management
    - evaluator: Test-driven evaluation via pytest
    - trajectory_analyzer: Agent trajectory metrics extraction
    - langsmith_adapter: LangSmith dataset/run export
    - runner: Orchestrates end-to-end evaluation pipeline
"""

from evaluation.swe_bench.models import (
    SWEBenchInstance,
    SWEBenchResult,
    SWEBenchSuiteResult,
    SWEBenchTestResult,
)
from evaluation.swe_bench.trajectory_analyzer import (
    TrajectoryAnalyzer,
    TrajectoryMetrics,
)

__all__ = [
    "SWEBenchInstance",
    "SWEBenchResult",
    "SWEBenchSuiteResult",
    "SWEBenchTestResult",
    "TrajectoryAnalyzer",
    "TrajectoryMetrics",
]
