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
