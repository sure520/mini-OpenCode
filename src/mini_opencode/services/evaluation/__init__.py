"""Evaluation and metrics system for mini-OpenCode runtime monitoring.

This module provides:
1. MetricsCollector - Centralized runtime metrics collection
2. RetrievalMetrics - Memory retrieval hit rate and quality tracking
3. ToolMetrics - Tool call success rate and performance tracking
4. EvaluationReport - Periodic evaluation report generation

Architecture:
    MetricsCollector (singleton)
    ├── RetrievalMetrics  (检索命中率、响应时间、结果质量)
    ├── ToolMetrics       (调用成功率、耗时分布、错误率)
    └── SystemMetrics     (整体系统健康度)

Usage:
    from mini_opencode.services.evaluation import get_metrics_collector

    collector = get_metrics_collector()

    # Record a retrieval event
    collector.record_retrieval(
        query="how to implement auth",
        results_count=3,
        hit=True,
        latency_ms=120,
        tier="long_term",
    )

    # Record a tool call
    collector.record_tool_call(
        tool_name="bash",
        success=True,
        latency_ms=50,
    )

    # Get evaluation report
    report = collector.get_report(hours=24)
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Any

import structlog

from mini_opencode.models.evaluation import (
    ABTestResult,
    EvaluationSnapshot,
    HealthStatus,
    MetricCategory,
    TARGET_THRESHOLDS,
    TaskDefinition,
    TaskResult,
)

from mini_opencode.services.evaluation.task_evaluator import (
    TaskEvaluator,
    create_file_task,
    create_refactor_task,
)
from mini_opencode.services.evaluation.regression import (
    RegressionCase,
    RegressionResult,
    RegressionTester,
)
from mini_opencode.services.evaluation.ab_comparison import (
    ABComparator,
    ABConfig,
)
from mini_opencode.services.evaluation.report_generator import ReportGenerator

logger = structlog.get_logger()


# ==================== Data Models ====================


@dataclass
class RetrievalEvent:
    """单次检索事件的记录。

    Attributes:
        timestamp: 事件时间戳
        query: 检索查询
        results_count: 返回结果数
        hit: 是否命中(返回了相关结果)
        latency_ms: 检索耗时(毫秒)
        tier: 检索层级(short_term/working/long_term)
        relevance_scores: 返回结果的关联度分数列表
    """

    timestamp: datetime
    query: str
    results_count: int
    hit: bool
    latency_ms: float
    tier: str = "long_term"
    relevance_scores: list[float] = field(default_factory=list)


@dataclass
class MultiModalEvent:
    """多模态输入事件。"""

    timestamp: float
    input_type: str  # "text", "image", "multimodal"
    image_count: int
    processing_latency_ms: float
    success: bool
    error_type: str | None = None
    model_used: str | None = None


@dataclass
class ToolCallEvent:
    """单次工具调用事件的记录。

    Attributes:
        timestamp: 事件时间戳
        tool_name: 工具名称
        success: 是否成功
        latency_ms: 调用耗时(毫秒)
        error_type: 错误类型(如果失败)
        blocked: 是否被安全治理阻断
    """

    timestamp: datetime
    tool_name: str
    success: bool
    latency_ms: float
    error_type: str | None = None
    blocked: bool = False


@dataclass
class RetrievalStats:
    """检索统计信息。

    Attributes:
        total_queries: 总查询次数
        hit_count: 命中次数
        hit_rate: 命中率(0-1)
        avg_latency_ms: 平均耗时
        p50_latency_ms: 50分位耗时
        p95_latency_ms: 95分位耗时
        p99_latency_ms: 99分位耗时
        avg_results_count: 平均返回结果数
        avg_relevance: 平均关联度
        hits_by_tier: 各层级命中数
    """

    total_queries: int = 0
    hit_count: int = 0
    hit_rate: float = 0.0
    avg_latency_ms: float = 0.0
    p50_latency_ms: float = 0.0
    p95_latency_ms: float = 0.0
    p99_latency_ms: float = 0.0
    avg_results_count: float = 0.0
    avg_relevance: float = 0.0
    hits_by_tier: dict[str, int] = field(default_factory=dict)


@dataclass
class ToolStats:
    """工具调用统计信息。

    Attributes:
        total_calls: 总调用次数
        success_count: 成功次数
        success_rate: 成功率(0-1)
        avg_latency_ms: 平均耗时
        p50_latency_ms: 50分位耗时
        p95_latency_ms: 95分位耗时
        error_count: 错误次数
        blocked_count: 被安全治理阻断次数
        errors_by_type: 各类型错误数
        calls_by_tool: 各工具调用数
    """

    total_calls: int = 0
    success_count: int = 0
    success_rate: float = 0.0
    avg_latency_ms: float = 0.0
    p50_latency_ms: float = 0.0
    p95_latency_ms: float = 0.0
    error_count: int = 0
    blocked_count: int = 0
    errors_by_type: dict[str, int] = field(default_factory=dict)
    calls_by_tool: dict[str, int] = field(default_factory=dict)


# ==================== Metrics Collectors ====================


class RetrievalMetrics:
    """检索指标收集器。

    跟踪记忆检索的命中率、响应时间和结果质量。
    支持按层级(short_term/working/long_term)分组统计。
    """

    def __init__(self, max_events: int = 10000) -> None:
        """初始化检索指标收集器。

        Args:
            max_events: 最大存储事件数(超出后FIFO淘汰)
        """
        self.max_events = max_events
        self._events: list[RetrievalEvent] = []
        self._lock = Lock()

    def record(
        self,
        query: str,
        results_count: int,
        hit: bool,
        latency_ms: float,
        tier: str = "long_term",
        relevance_scores: list[float] | None = None,
    ) -> None:
        """记录一次检索事件。

        Args:
            query: 检索查询
            results_count: 返回结果数
            hit: 是否命中(返回了相关结果)
            latency_ms: 检索耗时(毫秒)
            tier: 检索层级
            relevance_scores: 关联度分数列表
        """
        event = RetrievalEvent(
            timestamp=datetime.now(),
            query=query,
            results_count=results_count,
            hit=hit,
            latency_ms=latency_ms,
            tier=tier,
            relevance_scores=relevance_scores or [],
        )

        with self._lock:
            self._events.append(event)
            # FIFO淘汰
            while len(self._events) > self.max_events:
                self._events.pop(0)

        logger.debug(
            "eval.retrieval_recorded",
            query=query[:50],
            hit=hit,
            latency_ms=latency_ms,
            tier=tier,
        )

    def get_stats(self, hours: int = 24) -> RetrievalStats:
        """获取检索统计信息。

        Args:
            hours: 统计最近N小时的数据

        Returns:
            RetrievalStats with computed statistics
        """
        cutoff = datetime.now() - timedelta(hours=hours)

        with self._lock:
            events = [e for e in self._events if e.timestamp >= cutoff]

        if not events:
            return RetrievalStats()

        total = len(events)
        hits = [e for e in events if e.hit]
        latencies = sorted([e.latency_ms for e in events])
        all_relevances = [
            s for e in events for s in e.relevance_scores
        ]

        # 按层级统计命中数
        hits_by_tier: dict[str, int] = defaultdict(int)
        for e in hits:
            hits_by_tier[e.tier] += 1

        stats = RetrievalStats(
            total_queries=total,
            hit_count=len(hits),
            hit_rate=len(hits) / total if total > 0 else 0.0,
            avg_latency_ms=sum(latencies) / len(latencies),
            p50_latency_ms=self._percentile(latencies, 50),
            p95_latency_ms=self._percentile(latencies, 95),
            p99_latency_ms=self._percentile(latencies, 99),
            avg_results_count=sum(e.results_count for e in events) / total,
            avg_relevance=(
                sum(all_relevances) / len(all_relevances)
                if all_relevances
                else 0.0
            ),
            hits_by_tier=dict(hits_by_tier),
        )

        return stats

    @staticmethod
    def _percentile(sorted_data: list[float], pct: int) -> float:
        """计算百分位数。

        Args:
            sorted_data: 已排序的数据列表
            pct: 百分位(0-100)

        Returns:
            对应百分位的值
        """
        if not sorted_data:
            return 0.0
        idx = max(0, int(len(sorted_data) * pct / 100) - 1)
        return sorted_data[min(idx, len(sorted_data) - 1)]

    def get_recent_queries(self, limit: int = 20) -> list[dict[str, Any]]:
        """获取最近的检索查询。

        Args:
            limit: 最大返回数量

        Returns:
            查询记录列表
        """
        with self._lock:
            recent = self._events[-limit:]

        return [
            {
                "query": e.query[:100],
                "hit": e.hit,
                "results_count": e.results_count,
                "latency_ms": e.latency_ms,
                "tier": e.tier,
                "timestamp": e.timestamp.isoformat(),
            }
            for e in reversed(recent)
        ]

    def reset(self) -> None:
        """重置所有指标。"""
        with self._lock:
            self._events.clear()


class ToolMetrics:
    """工具调用指标收集器。

    跟踪工具调用的成功率、响应时间和错误分布。
    支持按工具名称分组统计。
    """

    def __init__(self, max_events: int = 10000) -> None:
        """初始化工具指标收集器。

        Args:
            max_events: 最大存储事件数
        """
        self.max_events = max_events
        self._events: list[ToolCallEvent] = []
        self._lock = Lock()

    def record(
        self,
        tool_name: str,
        success: bool,
        latency_ms: float,
        error_type: str | None = None,
        blocked: bool = False,
    ) -> None:
        """记录一次工具调用事件。

        Args:
            tool_name: 工具名称
            success: 是否成功
            latency_ms: 调用耗时(毫秒)
            error_type: 错误类型
            blocked: 是否被安全治理阻断
        """
        event = ToolCallEvent(
            timestamp=datetime.now(),
            tool_name=tool_name,
            success=success,
            latency_ms=latency_ms,
            error_type=error_type,
            blocked=blocked,
        )

        with self._lock:
            self._events.append(event)
            while len(self._events) > self.max_events:
                self._events.pop(0)

        logger.debug(
            "eval.tool_call_recorded",
            tool=tool_name,
            success=success,
            latency_ms=latency_ms,
            blocked=blocked,
        )

    def get_stats(self, hours: int = 24) -> ToolStats:
        """获取工具调用统计信息。

        Args:
            hours: 统计最近N小时的数据

        Returns:
            ToolStats with computed statistics
        """
        cutoff = datetime.now() - timedelta(hours=hours)

        with self._lock:
            events = [e for e in self._events if e.timestamp >= cutoff]

        if not events:
            return ToolStats()

        successes = [e for e in events if e.success]
        errors = [e for e in events if not e.success]
        blocked = [e for e in events if e.blocked]
        latencies = sorted([e.latency_ms for e in successes]) if successes else []

        # 按错误类型统计
        errors_by_type: dict[str, int] = defaultdict(int)
        for e in errors:
            key = e.error_type or "unknown"
            errors_by_type[key] += 1

        # 按工具统计
        calls_by_tool: dict[str, int] = defaultdict(int)
        for e in events:
            calls_by_tool[e.tool_name] += 1

        stats = ToolStats(
            total_calls=len(events),
            success_count=len(successes),
            success_rate=len(successes) / len(events) if events else 0.0,
            avg_latency_ms=(
                sum(latencies) / len(latencies) if latencies else 0.0
            ),
            p50_latency_ms=RetrievalMetrics._percentile(latencies, 50),
            p95_latency_ms=RetrievalMetrics._percentile(latencies, 95),
            error_count=len(errors),
            blocked_count=len(blocked),
            errors_by_type=dict(errors_by_type),
            calls_by_tool=dict(calls_by_tool),
        )

        return stats

    def get_error_log(self, limit: int = 20) -> list[dict[str, Any]]:
        """获取最近的工具调用错误。

        Args:
            limit: 最大返回数量

        Returns:
            错误记录列表
        """
        with self._lock:
            errors = [e for e in self._events if not e.success or e.blocked]
            recent = errors[-limit:]

        return [
            {
                "tool_name": e.tool_name,
                "error_type": e.error_type,
                "blocked": e.blocked,
                "latency_ms": e.latency_ms,
                "timestamp": e.timestamp.isoformat(),
            }
            for e in reversed(recent)
        ]

    def reset(self) -> None:
        """重置所有指标。"""
        with self._lock:
            self._events.clear()


# ==================== Centralized Collector ====================


class MultiModalMetrics:
    """多模态输入指标收集器。

    跟踪图片处理性能、VLM调用统计和多模态输入分布。
    """

    def __init__(self, max_events: int = 10000) -> None:
        """初始化多模态指标收集器。

        Args:
            max_events: 最大存储事件数
        """
        self.max_events = max_events
        self._events: list[MultiModalEvent] = []
        self._lock = Lock()

    def record(
        self,
        input_type: str,
        image_count: int,
        processing_latency_ms: float,
        success: bool,
        error_type: str | None = None,
        model_used: str | None = None,
    ) -> None:
        """记录一次多模态输入事件。

        Args:
            input_type: 输入类型 (text/image/multimodal)
            image_count: 图片数量
            processing_latency_ms: 处理耗时(毫秒)
            success: 是否成功
            error_type: 错误类型
            model_used: 使用的模型名称
        """
        with self._lock:
            event = MultiModalEvent(
                timestamp=time.time(),
                input_type=input_type,
                image_count=image_count,
                processing_latency_ms=processing_latency_ms,
                success=success,
                error_type=error_type,
                model_used=model_used,
            )
            self._events.append(event)
            if len(self._events) > self.max_events:
                self._events = self._events[-self.max_events:]

    def get_stats(self, hours: int = 24) -> dict[str, Any]:
        """获取多模态统计信息。

        Args:
            hours: 统计时间范围(小时)

        Returns:
            统计信息字典
        """
        cutoff = time.time() - hours * 3600
        with self._lock:
            events = [e for e in self._events if e.timestamp >= cutoff]

        if not events:
            return {
                "total_inputs": 0,
                "multimodal_inputs": 0,
                "multimodal_ratio": 0.0,
                "total_images_processed": 0,
                "avg_processing_latency_ms": 0.0,
                "success_rate": 0.0,
                "vlm_model_used": None,
            }

        total = len(events)
        multimodal = sum(1 for e in events if e.image_count > 0)
        total_images = sum(e.image_count for e in events)
        successes = sum(1 for e in events if e.success)
        latencies = [e.processing_latency_ms for e in events if e.success]
        models = {e.model_used for e in events if e.model_used}

        return {
            "total_inputs": total,
            "multimodal_inputs": multimodal,
            "multimodal_ratio": multimodal / total if total > 0 else 0.0,
            "total_images_processed": total_images,
            "avg_processing_latency_ms": (
                sum(latencies) / len(latencies) if latencies else 0.0
            ),
            "success_rate": successes / total if total > 0 else 0.0,
            "vlm_model_used": models.pop() if models else None,
        }


class MetricsCollector:
    """集中式运行时指标收集器。

    作为唯一的指标入口,整合检索指标和工具调用指标,
    提供统一的评估报告和持久化能力。

    Usage:
        collector = MetricsCollector()
        collector.record_retrieval(...)
        collector.record_tool_call(...)
        report = collector.get_report(hours=24)
    """

    def __init__(
        self,
        persist_dir: str | None = None,
        max_events_per_category: int = 10000,
    ) -> None:
        """初始化指标收集器。

        Args:
            persist_dir: 指标持久化目录(None则不持久化)
            max_events_per_category: 每类指标最大事件数
        """
        self.retrieval = RetrievalMetrics(max_events=max_events_per_category)
        self.tools = ToolMetrics(max_events=max_events_per_category)
        self.multimodal = MultiModalMetrics(max_events=max_events_per_category)
        self.persist_dir = Path(persist_dir) if persist_dir else None
        self._start_time = datetime.now()

        if self.persist_dir:
            self.persist_dir.mkdir(parents=True, exist_ok=True)

        logger.info(
            "eval.metrics_collector_initialized",
            persist_dir=persist_dir,
            max_events=max_events_per_category,
        )

    # ==================== Recording Methods ====================

    def record_retrieval(
        self,
        query: str,
        results_count: int,
        hit: bool,
        latency_ms: float,
        tier: str = "long_term",
        relevance_scores: list[float] | None = None,
    ) -> None:
        """记录一次检索事件。

        Args:
            query: 检索查询
            results_count: 返回结果数
            hit: 是否命中
            latency_ms: 检索耗时(毫秒)
            tier: 检索层级
            relevance_scores: 关联度分数列表
        """
        self.retrieval.record(
            query=query,
            results_count=results_count,
            hit=hit,
            latency_ms=latency_ms,
            tier=tier,
            relevance_scores=relevance_scores,
        )

    def record_tool_call(
        self,
        tool_name: str,
        success: bool,
        latency_ms: float,
        error_type: str | None = None,
        blocked: bool = False,
    ) -> None:
        """记录一次工具调用事件。

        Args:
            tool_name: 工具名称
            success: 是否成功
            latency_ms: 调用耗时(毫秒)
            error_type: 错误类型
            blocked: 是否被安全治理阻断
        """
        self.tools.record(
            tool_name=tool_name,
            success=success,
            latency_ms=latency_ms,
            error_type=error_type,
            blocked=blocked,
        )

    def record_multimodal_input(
        self,
        input_type: str,
        image_count: int = 0,
        processing_latency_ms: float = 0.0,
        success: bool = True,
        error_type: str | None = None,
        model_used: str | None = None,
    ) -> None:
        """记录一次多模态输入事件。

        Args:
            input_type: 输入类型 (text/image/multimodal)
            image_count: 图片数量
            processing_latency_ms: 处理耗时(毫秒)
            success: 是否成功
            error_type: 错误类型
            model_used: 使用的模型名称
        """
        self.multimodal.record(
            input_type=input_type,
            image_count=image_count,
            processing_latency_ms=processing_latency_ms,
            success=success,
            error_type=error_type,
            model_used=model_used,
        )

    # ==================== Report Methods ====================

    def get_report(self, hours: int = 24) -> dict[str, Any]:
        """获取综合评估报告。

        Args:
            hours: 统计最近N小时的数据

        Returns:
            综合评估报告字典
        """
        retrieval_stats = self.retrieval.get_stats(hours)
        tool_stats = self.tools.get_stats(hours)

        # 计算系统健康度
        health_score = self._calculate_health_score(retrieval_stats, tool_stats)

        report = {
            "generated_at": datetime.now().isoformat(),
            "time_range_hours": hours,
            "uptime_seconds": (datetime.now() - self._start_time).total_seconds(),
            "health_score": health_score,
            "retrieval": {
                "total_queries": retrieval_stats.total_queries,
                "hit_count": retrieval_stats.hit_count,
                "hit_rate": round(retrieval_stats.hit_rate, 4),
                "avg_latency_ms": round(retrieval_stats.avg_latency_ms, 2),
                "p50_latency_ms": round(retrieval_stats.p50_latency_ms, 2),
                "p95_latency_ms": round(retrieval_stats.p95_latency_ms, 2),
                "p99_latency_ms": round(retrieval_stats.p99_latency_ms, 2),
                "avg_results_count": round(retrieval_stats.avg_results_count, 2),
                "avg_relevance": round(retrieval_stats.avg_relevance, 4),
                "hits_by_tier": retrieval_stats.hits_by_tier,
            },
            "tools": {
                "total_calls": tool_stats.total_calls,
                "success_count": tool_stats.success_count,
                "success_rate": round(tool_stats.success_rate, 4),
                "avg_latency_ms": round(tool_stats.avg_latency_ms, 2),
                "p50_latency_ms": round(tool_stats.p50_latency_ms, 2),
                "p95_latency_ms": round(tool_stats.p95_latency_ms, 2),
                "error_count": tool_stats.error_count,
                "blocked_count": tool_stats.blocked_count,
                "errors_by_type": tool_stats.errors_by_type,
                "calls_by_tool": tool_stats.calls_by_tool,
            },
        }

        return report

    def _calculate_health_score(
        self,
        retrieval_stats: RetrievalStats,
        tool_stats: ToolStats,
    ) -> float:
        """计算系统健康度评分(0-100)。

        评分维度:
        - 检索命中率 (权重: 30%)
        - 工具成功率 (权重: 40%)
        - 响应延迟 (权重: 30%)

        Args:
            retrieval_stats: 检索统计
            tool_stats: 工具统计

        Returns:
            健康度评分(0-100)
        """
        # 检索命中率得分(目标: >70%)
        if retrieval_stats.total_queries > 0:
            hit_score = min(retrieval_stats.hit_rate / 0.7, 1.0) * 100
        else:
            hit_score = 50.0  # 无数据时给50分

        # 工具成功率得分(目标: >90%)
        if tool_stats.total_calls > 0:
            success_score = min(tool_stats.success_rate / 0.9, 1.0) * 100
        else:
            success_score = 50.0

        # 响应延迟得分(目标: avg < 500ms)
        avg_latency = (
            (retrieval_stats.avg_latency_ms + tool_stats.avg_latency_ms) / 2
            if retrieval_stats.total_queries > 0 or tool_stats.total_calls > 0
            else 250.0  # 无数据时给中间值
        )
        latency_score = max(0, 100 - (avg_latency / 500.0) * 100)

        # 加权计算
        health = hit_score * 0.3 + success_score * 0.4 + latency_score * 0.3
        return round(health, 2)

    # ==================== Persistence ====================

    def persist(self) -> None:
        """将当前指标持久化到磁盘。"""
        if not self.persist_dir:
            return

        report = self.get_report(hours=9999)  # 全量数据
        filename = f"metrics_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        filepath = self.persist_dir / filename

        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=2)
            logger.info("eval.metrics_persisted", filepath=str(filepath))
        except Exception as e:
            logger.error("eval.persist_failed", error=str(e))

    def load_latest(self) -> dict[str, Any] | None:
        """加载最近的持久化指标。

        Returns:
            最近的指标报告,或None
        """
        if not self.persist_dir or not self.persist_dir.exists():
            return None

        try:
            json_files = sorted(self.persist_dir.glob("metrics_*.json"))
            if not json_files:
                return None

            latest = json_files[-1]
            with open(latest, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error("eval.load_failed", error=str(e))
            return None

    # ==================== Reset ====================

    def reset(self) -> None:
        """重置所有指标。"""
        self.retrieval.reset()
        self.tools.reset()
        self._start_time = datetime.now()
        logger.info("eval.metrics_reset")


# ==================== Singleton ====================

_instance: MetricsCollector | None = None


def get_metrics_collector(
    persist_dir: str | None = None,
    max_events: int = 10000,
) -> MetricsCollector:
    """获取全局MetricsCollector实例(单例模式)。

    Args:
        persist_dir: 持久化目录(仅首次调用生效)
        max_events: 每类指标最大事件数(仅首次调用生效)

    Returns:
        全局MetricsCollector实例
    """
    global _instance
    if _instance is None:
        _instance = MetricsCollector(
            persist_dir=persist_dir,
            max_events_per_category=max_events,
        )
    return _instance


def reset_metrics_collector() -> None:
    """重置全局MetricsCollector实例(用于测试)。"""
    global _instance
    if _instance:
        _instance.reset()
    _instance = None


__all__ = [
    # Original exports
    "MetricsCollector",
    "RetrievalMetrics",
    "ToolMetrics",
    "RetrievalEvent",
    "ToolCallEvent",
    "RetrievalStats",
    "ToolStats",
    "EvaluationSnapshot",
    "HealthStatus",
    "MetricCategory",
    "TARGET_THRESHOLDS",
    "get_metrics_collector",
    "reset_metrics_collector",
    # New evaluation exports
    "TaskDefinition",
    "TaskResult",
    "ABTestResult",
    "TaskEvaluator",
    "create_file_task",
    "create_refactor_task",
    "RegressionCase",
    "RegressionResult",
    "RegressionTester",
    "ABComparator",
    "ABConfig",
    "ReportGenerator",
]
