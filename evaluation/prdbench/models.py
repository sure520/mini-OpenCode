"""Data models for PRDBench evaluation.

PRDBench is a benchmark of 50 real-world Python project tasks, each requiring
an agent to implement a complete CLI application from a Product Requirements
Document (PRD). Evaluation uses Agent-as-a-Judge with structured test plans
and metric scoring (0–2 per metric).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class PRDMetric:
    """A single evaluation metric from metric.json.

    Attributes:
        metric: Metric identifier string (e.g. ``"2.1.1 Dish Creation (C)"``).
        description: Human-readable description of what to test.
        expected_output: Scoring rubric (2/1/0 points).
    """

    metric: str
    description: str
    expected_output: str


@dataclass
class PRDTestPlan:
    """A single test plan entry from detailed_test_plan.json.

    Attributes:
        metric: Metric identifier (same as PRDMetric.metric).
        description: Detailed test steps.
        type: One of ``file_comparison``, ``shell_interaction``, ``unit_test``.
        input_files: Optional list of input file paths to prepare.
        expected_output_files: Optional path to expected output reference.
        expected_output: Description of expected output or result.
        testcases: List of test case dicts with ``test_command`` and ``test_input``.
    """

    metric: str
    description: str
    type: str
    input_files: list[str] | None = None
    expected_output_files: str | None = None
    expected_output: str = ""
    testcases: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class PRDBenchTask:
    """A single PRDBench task.

    Attributes:
        task_id: Integer ID (1–50).
        prd_path: Path to the PRD.md file.
        test_plan_path: Path to detailed_test_plan.json.
        metric_path: Path to metric.json.
        source_dir: Path to the task's src/ directory.
        evaluation_dir: Path to the task's evaluation/ directory.
        aux_files: Auxiliary data files referenced by the task (from aux_data.json).
        prd_content: The actual PRD markdown text (loaded lazily).
    """

    task_id: int
    prd_path: str
    test_plan_path: str
    metric_path: str
    source_dir: str
    evaluation_dir: str
    aux_files: list[str] = field(default_factory=list)
    prd_content: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "prd_path": self.prd_path,
            "test_plan_path": self.test_plan_path,
            "metric_path": self.metric_path,
            "source_dir": self.source_dir,
            "evaluation_dir": self.evaluation_dir,
            "aux_files": self.aux_files,
        }


@dataclass
class PRDMetricResult:
    """Result of evaluating a single metric.

    Attributes:
        metric: Metric identifier.
        score: Score (0, 1, or 2).
        explanation: Human-readable explanation of the score.
    """

    metric: str
    score: int
    explanation: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PRDBenchResult:
    """Evaluation result for a single PRDBench task.

    Attributes:
        task_id: The PRDBench task ID (1–50).
        score: Normalized score (0.0–1.0).
        total_score: Sum of all metric scores.
        metric_count: Number of metrics evaluated.
        max_possible: Maximum possible total score (2 * metric_count).
        metric_results: Per-metric results.
        agent_output: The agent's text output.
        tool_trace: Tool call trace.
        elapsed_ms: Wall-clock time in milliseconds.
        error: Error message if evaluation itself failed.
        trajectory: Trajectory analysis metrics (if enabled).
    """

    task_id: int
    score: float = 0.0
    total_score: int = 0
    metric_count: int = 0
    max_possible: int = 0
    metric_results: list[PRDMetricResult] = field(default_factory=list)
    agent_output: str = ""
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    elapsed_ms: float = 0.0
    error: str | None = None
    trajectory: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "score": self.score,
            "total_score": self.total_score,
            "metric_count": self.metric_count,
            "max_possible": self.max_possible,
            "metric_results": [r.to_dict() for r in self.metric_results],
            "agent_output": self.agent_output,
            "tool_trace": self.tool_trace,
            "elapsed_ms": self.elapsed_ms,
            "error": self.error,
            "trajectory": self.trajectory,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PRDBenchResult":
        return cls(
            task_id=data["task_id"],
            score=data.get("score", 0.0),
            total_score=data.get("total_score", 0),
            metric_count=data.get("metric_count", 0),
            max_possible=data.get("max_possible", 0),
            metric_results=[
                PRDMetricResult(**r) for r in data.get("metric_results", [])
            ],
            agent_output=data.get("agent_output", ""),
            tool_trace=data.get("tool_trace", []),
            elapsed_ms=data.get("elapsed_ms", 0.0),
            error=data.get("error"),
            trajectory=data.get("trajectory", {}),
        )


@dataclass
class PRDBenchSuiteResult:
    """Aggregated results for a PRDBench evaluation run.

    Attributes:
        total: Total number of tasks evaluated.
        completed: Number of tasks completed without error.
        failed: Number of tasks that errored.
        avg_score: Average normalized score (0.0–1.0).
        results: Per-task results.
        timestamp: ISO timestamp.
    """

    total: int
    completed: int
    failed: int
    avg_score: float
    results: list[PRDBenchResult] = field(default_factory=list)
    timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        from datetime import datetime

        return {
            "total": self.total,
            "completed": self.completed,
            "failed": self.failed,
            "avg_score": self.avg_score,
            "results": [r.to_dict() for r in self.results],
            "timestamp": self.timestamp or datetime.now().isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PRDBenchSuiteResult":
        return cls(
            total=data["total"],
            completed=data["completed"],
            failed=data["failed"],
            avg_score=data["avg_score"],
            results=[PRDBenchResult.from_dict(r) for r in data.get("results", [])],
            timestamp=data.get("timestamp", ""),
        )
