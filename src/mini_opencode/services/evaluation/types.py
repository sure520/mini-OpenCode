"""Evaluation metrics types and data models.

This module provides type definitions for the evaluation system,
separated from the collection logic for cleaner imports.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from enum import Enum


class MetricCategory(str, Enum):
    """指标类别枚举。"""

    RETRIEVAL = "retrieval"
    TOOL_CALL = "tool_call"
    SYSTEM = "system"


class HealthStatus(str, Enum):
    """系统健康状态枚举。"""

    EXCELLENT = "excellent"  # >90
    GOOD = "good"  # 70-90
    FAIR = "fair"  # 50-70
    POOR = "poor"  # 30-50
    CRITICAL = "critical"  # <30

    @classmethod
    def from_score(cls, score: float) -> "HealthStatus":
        """根据健康度评分返回状态。

        Args:
            score: 健康度评分(0-100)

        Returns:
            对应的HealthStatus
        """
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
    """评估快照 - 某一时间点的完整评估数据。

    Attributes:
        timestamp: 快照时间
        health_score: 健康度评分(0-100)
        health_status: 健康状态
        retrieval_hit_rate: 检索命中率
        retrieval_avg_latency_ms: 检索平均耗时
        tool_success_rate: 工具成功率
        tool_avg_latency_ms: 工具平均耗时
        total_retrieval_queries: 总检索查询数
        total_tool_calls: 总工具调用数
        metadata: 额外元数据
    """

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
        """转换为字典。"""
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
        """从评估报告创建快照。

        Args:
            report: get_report()返回的字典

        Returns:
            EvaluationSnapshot
        """
        health_score = report.get("health_score", 0.0)
        return cls(
            timestamp=datetime.fromisoformat(report.get("generated_at", datetime.now().isoformat())),
            health_score=health_score,
            health_status=HealthStatus.from_score(health_score),
            retrieval_hit_rate=report.get("retrieval", {}).get("hit_rate", 0.0),
            retrieval_avg_latency_ms=report.get("retrieval", {}).get("avg_latency_ms", 0.0),
            tool_success_rate=report.get("tools", {}).get("success_rate", 0.0),
            tool_avg_latency_ms=report.get("tools", {}).get("avg_latency_ms", 0.0),
            total_retrieval_queries=report.get("retrieval", {}).get("total_queries", 0),
            total_tool_calls=report.get("tools", {}).get("total_calls", 0),
        )


# 目标指标阈值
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
