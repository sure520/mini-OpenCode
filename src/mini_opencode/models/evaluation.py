"""Evaluation domain data models — the authoritative definitions.

Migrated from ``services/evaluation/types.py``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class MetricCategory(str, Enum):
    """Metric category enumeration."""

    RETRIEVAL = "retrieval"
    TOOL_CALL = "tool_call"
    SYSTEM = "system"


class HealthStatus(str, Enum):
    """System health status enumeration."""

    EXCELLENT = "excellent"  # >90
    GOOD = "good"  # 70-90
    FAIR = "fair"  # 50-70
    POOR = "poor"  # 30-50
    CRITICAL = "critical"  # <30

    @classmethod
    def from_score(cls, score: float) -> "HealthStatus":
        """Return status based on health score (0-100)."""
        if score >= 90:
            return cls.EXCELLENT
        elif score >= 70:
            return cls.GOOD
        elif score >= 50:
            return cls.FAIR
        elif score >= 30:
            return cls.POOR
        else:
            return cls.CRITICAL


@dataclass
class EvaluationSnapshot:
    """Evaluation snapshot — complete evaluation data at a point in time."""

    timestamp: datetime
    health_score: float
    health_status: HealthStatus
    retrieval_hit_rate: float
    retrieval_avg_latency_ms: float
    tool_success_rate: float
    tool_avg_latency_ms: float
    total_retrieval_queries: int
    total_tool_calls: int
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "health_score": self.health_score,
            "health_status": self.health_status.value,
            "retrieval_hit_rate": self.retrieval_hit_rate,
            "retrieval_avg_latency_ms": self.retrieval_avg_latency_ms,
            "tool_success_rate": self.tool_success_rate,
            "tool_avg_latency_ms": self.tool_avg_latency_ms,
            "total_retrieval_queries": self.total_retrieval_queries,
            "total_tool_calls": self.total_tool_calls,
            "metadata": self.metadata,
        }

    @classmethod
    def from_report(cls, report: dict[str, Any]) -> "EvaluationSnapshot":
        """Create snapshot from evaluation report dictionary."""
        health_score = report.get("health_score", 0.0)
        return cls(
            timestamp=datetime.fromisoformat(
                report.get("generated_at", datetime.now().isoformat())
            ),
            health_score=health_score,
            health_status=HealthStatus.from_score(health_score),
            retrieval_hit_rate=report.get("retrieval", {}).get("hit_rate", 0.0),
            retrieval_avg_latency_ms=report.get("retrieval", {}).get(
                "avg_latency_ms", 0.0
            ),
            tool_success_rate=report.get("tools", {}).get("success_rate", 0.0),
            tool_avg_latency_ms=report.get("tools", {}).get("avg_latency_ms", 0.0),
            total_retrieval_queries=report.get("retrieval", {}).get("total_queries", 0),
            total_tool_calls=report.get("tools", {}).get("total_calls", 0),
        )


@dataclass
class TaskDefinition:
    """Define a reproducible evaluation task."""

    name: str
    description: str
    setup_commands: list[str] = field(default_factory=list)
    prompt: str = ""
    expected_file: str | None = None
    expected_content_patterns: list[str] = field(default_factory=list)
    test_commands: list[str] = field(default_factory=list)
    success_criteria: dict[str, Any] = field(default_factory=dict)
    max_iterations: int = 10
    timeout_seconds: int = 300
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "setup_commands": self.setup_commands,
            "prompt": self.prompt,
            "expected_file": self.expected_file,
            "expected_content_patterns": self.expected_content_patterns,
            "test_commands": self.test_commands,
            "success_criteria": self.success_criteria,
            "max_iterations": self.max_iterations,
            "timeout_seconds": self.timeout_seconds,
            "tags": self.tags,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskDefinition":
        return cls(
            name=data.get("name", ""),
            description=data.get("description", ""),
            setup_commands=data.get("setup_commands", []),
            prompt=data.get("prompt", ""),
            expected_file=data.get("expected_file"),
            expected_content_patterns=data.get("expected_content_patterns", []),
            test_commands=data.get("test_commands", []),
            success_criteria=data.get("success_criteria", {}),
            max_iterations=data.get("max_iterations", 10),
            timeout_seconds=data.get("timeout_seconds", 300),
            tags=data.get("tags", []),
        )


@dataclass
class TaskResult:
    """Result of running a single evaluation task."""

    task_name: str
    success: bool
    score: float = 0.0
    elapsed_ms: float = 0.0
    tool_calls_count: int = 0
    iterations: int = 0
    error_analyses: list[dict[str, Any]] = field(default_factory=list)
    output_summary: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_name": self.task_name,
            "success": self.success,
            "score": self.score,
            "elapsed_ms": self.elapsed_ms,
            "tool_calls_count": self.tool_calls_count,
            "iterations": self.iterations,
            "error_analyses": self.error_analyses,
            "output_summary": self.output_summary,
            "details": self.details,
        }


@dataclass
class ABTestResult:
    """Result of comparing two configurations on the same task."""

    task_name: str
    config_a_name: str
    config_b_name: str
    result_a: TaskResult
    result_b: TaskResult
    winner: str = ""  # "a", "b", or "tie"
    score_delta: float = 0.0
    analysis: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_name": self.task_name,
            "config_a_name": self.config_a_name,
            "config_b_name": self.config_b_name,
            "result_a": self.result_a.to_dict(),
            "result_b": self.result_b.to_dict(),
            "winner": self.winner,
            "score_delta": self.score_delta,
            "analysis": self.analysis,
        }


# Target metric thresholds
TARGET_THRESHOLDS = {
    "retrieval_hit_rate": {
        "excellent": 0.85,
        "good": 0.70,
        "fair": 0.50,
        "poor": 0.30,
    },
    "retrieval_avg_latency_ms": {
        "excellent": 100,
        "good": 300,
        "fair": 500,
        "poor": 1000,
    },
    "tool_success_rate": {
        "excellent": 0.95,
        "good": 0.90,
        "fair": 0.80,
        "poor": 0.60,
    },
    "tool_avg_latency_ms": {
        "excellent": 50,
        "good": 200,
        "fair": 500,
        "poor": 1000,
    },
    "health_score": {
        "excellent": 90,
        "good": 70,
        "fair": 50,
        "poor": 30,
    },
}
