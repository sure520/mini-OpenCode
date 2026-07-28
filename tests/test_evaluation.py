"""评估系统单元测试。

This module tests:
1. RetrievalMetrics - 检索指标收集和统计
2. ToolMetrics - 工具调用指标收集和统计
3. MetricsCollector - 集中式指标收集器
4. EvaluationSnapshot - 评估快照
5. HealthStatus - 健康状态计算
6. Persistence - 指标持久化
"""

import json
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from mini_opencode.services.evaluation import (
    MetricsCollector,
    RetrievalMetrics,
    ToolMetrics,
    get_metrics_collector,
    reset_metrics_collector,
)
from mini_opencode.models.evaluation import (
    EvaluationSnapshot,
    HealthStatus,
    MetricCategory,
    TARGET_THRESHOLDS,
)


# ==================== RetrievalMetrics Tests ====================


class TestRetrievalMetrics:
    """测试检索指标收集器。"""

    def test_record_single_event(self):
        """测试记录单个检索事件。"""
        metrics = RetrievalMetrics()
        metrics.record(
            query="how to implement auth",
            results_count=3,
            hit=True,
            latency_ms=120.5,
            tier="long_term",
            relevance_scores=[0.8, 0.6, 0.4],
        )

        stats = metrics.get_stats(hours=24)
        assert stats.total_queries == 1
        assert stats.hit_count == 1
        assert stats.hit_rate == 1.0
        assert stats.avg_latency_ms == 120.5
        assert stats.avg_results_count == 3.0

    def test_hit_rate_calculation(self):
        """测试命中率计算。"""
        metrics = RetrievalMetrics()

        # 3 hits, 2 misses
        metrics.record("q1", 3, True, 100, "long_term")
        metrics.record("q2", 0, False, 50, "long_term")
        metrics.record("q3", 2, True, 80, "working")
        metrics.record("q4", 0, False, 30, "short_term")
        metrics.record("q5", 1, True, 60, "long_term")

        stats = metrics.get_stats(hours=24)
        assert stats.total_queries == 5
        assert stats.hit_count == 3
        assert abs(stats.hit_rate - 0.6) < 0.01

    def test_latency_percentiles(self):
        """测试延迟百分位数计算。"""
        metrics = RetrievalMetrics()

        # Record 100 events with varying latencies
        for i in range(100):
            metrics.record(f"q{i}", 1, True, float(i * 10), "long_term")

        stats = metrics.get_stats(hours=24)
        assert stats.p50_latency_ms > 0
        assert stats.p95_latency_ms >= stats.p50_latency_ms
        assert stats.p99_latency_ms >= stats.p95_latency_ms

    def test_hits_by_tier(self):
        """测试按层级统计命中数。"""
        metrics = RetrievalMetrics()

        metrics.record("q1", 1, True, 50, "short_term")
        metrics.record("q2", 1, True, 60, "working")
        metrics.record("q3", 1, True, 70, "long_term")
        metrics.record("q4", 1, True, 80, "long_term")

        stats = metrics.get_stats(hours=24)
        assert stats.hits_by_tier.get("short_term") == 1
        assert stats.hits_by_tier.get("working") == 1
        assert stats.hits_by_tier.get("long_term") == 2

    def test_time_filtering(self):
        """测试时间过滤(记录老数据应被排除)。"""
        metrics = RetrievalMetrics()

        # 手动添加一个旧事件
        from mini_opencode.services.evaluation import RetrievalEvent

        old_event = RetrievalEvent(
            timestamp=datetime.now() - timedelta(hours=48),
            query="old_query",
            results_count=1,
            hit=True,
            latency_ms=100,
            tier="long_term",
        )
        metrics._events.append(old_event)

        # 添加一个新事件
        metrics.record("new_query", 1, True, 50, "long_term")

        # 只统计24小时内的数据
        stats = metrics.get_stats(hours=24)
        assert stats.total_queries == 1
        assert stats.hit_count == 1

    def test_max_events_fifo(self):
        """测试FIFO淘汰机制。"""
        metrics = RetrievalMetrics(max_events=5)

        for i in range(10):
            metrics.record(f"q{i}", 1, True, 50, "long_term")

        stats = metrics.get_stats(hours=24)
        assert stats.total_queries == 5  # Only the last 5

    def test_get_recent_queries(self):
        """测试获取最近查询。"""
        metrics = RetrievalMetrics()

        for i in range(5):
            metrics.record(f"q{i}", 1, True, 50, "long_term")

        recent = metrics.get_recent_queries(limit=3)
        assert len(recent) == 3
        # Most recent first
        assert recent[0]["query"] == "q4"

    def test_relevance_scores_tracking(self):
        """测试关联度分数跟踪。"""
        metrics = RetrievalMetrics()
        metrics.record("q1", 3, True, 100, "long_term", [0.9, 0.7, 0.5])

        stats = metrics.get_stats(hours=24)
        assert abs(stats.avg_relevance - 0.7) < 0.01

    def test_empty_stats(self):
        """测试无数据时的统计。"""
        metrics = RetrievalMetrics()
        stats = metrics.get_stats(hours=24)
        assert stats.total_queries == 0
        assert stats.hit_rate == 0.0
        assert stats.avg_latency_ms == 0.0

    def test_reset(self):
        """测试重置指标。"""
        metrics = RetrievalMetrics()
        metrics.record("q1", 1, True, 50, "long_term")
        metrics.reset()
        stats = metrics.get_stats(hours=24)
        assert stats.total_queries == 0


# ==================== ToolMetrics Tests ====================


class TestToolMetrics:
    """测试工具调用指标收集器。"""

    def test_record_single_call(self):
        """测试记录单个工具调用。"""
        metrics = ToolMetrics()
        metrics.record(tool_name="bash", success=True, latency_ms=50.0)

        stats = metrics.get_stats(hours=24)
        assert stats.total_calls == 1
        assert stats.success_count == 1
        assert stats.success_rate == 1.0
        assert stats.avg_latency_ms == 50.0

    def test_success_rate_calculation(self):
        """测试成功率计算。"""
        metrics = ToolMetrics()

        metrics.record("bash", True, 50)
        metrics.record("bash", True, 60)
        metrics.record("bash", False, 30, error_type="TimeoutError")
        metrics.record("read", True, 20)
        metrics.record("read", False, 10, error_type="FileNotFoundError")

        stats = metrics.get_stats(hours=24)
        assert stats.total_calls == 5
        assert stats.success_count == 3
        assert abs(stats.success_rate - 0.6) < 0.01
        assert stats.error_count == 2

    def test_calls_by_tool(self):
        """测试按工具统计调用数。"""
        metrics = ToolMetrics()

        metrics.record("bash", True, 50)
        metrics.record("bash", True, 60)
        metrics.record("read", True, 20)
        metrics.record("write", True, 30)

        stats = metrics.get_stats(hours=24)
        assert stats.calls_by_tool.get("bash") == 2
        assert stats.calls_by_tool.get("read") == 1
        assert stats.calls_by_tool.get("write") == 1

    def test_errors_by_type(self):
        """测试按错误类型统计。"""
        metrics = ToolMetrics()

        metrics.record("bash", False, 30, error_type="TimeoutError")
        metrics.record("bash", False, 20, error_type="TimeoutError")
        metrics.record("read", False, 10, error_type="FileNotFoundError")

        stats = metrics.get_stats(hours=24)
        assert stats.errors_by_type.get("TimeoutError") == 2
        assert stats.errors_by_type.get("FileNotFoundError") == 1

    def test_blocked_calls(self):
        """测试被阻断的调用统计。"""
        metrics = ToolMetrics()

        metrics.record("bash", False, 5, blocked=True, error_type="security_blocked")
        metrics.record("bash", True, 50)

        stats = metrics.get_stats(hours=24)
        assert stats.blocked_count == 1

    def test_latency_percentiles(self):
        """测试工具延迟百分位数。"""
        metrics = ToolMetrics()

        for i in range(50):
            metrics.record("bash", True, float(i * 5))

        stats = metrics.get_stats(hours=24)
        assert stats.p50_latency_ms > 0
        assert stats.p95_latency_ms >= stats.p50_latency_ms

    def test_get_error_log(self):
        """测试获取错误日志。"""
        metrics = ToolMetrics()

        metrics.record("bash", True, 50)
        metrics.record("bash", False, 30, error_type="TimeoutError")
        metrics.record("read", False, 10, error_type="FileNotFoundError")

        errors = metrics.get_error_log(limit=5)
        assert len(errors) == 2
        assert errors[0]["tool_name"] == "read"  # Most recent first

    def test_empty_stats(self):
        """测试无数据时的统计。"""
        metrics = ToolMetrics()
        stats = metrics.get_stats(hours=24)
        assert stats.total_calls == 0
        assert stats.success_rate == 0.0

    def test_reset(self):
        """测试重置指标。"""
        metrics = ToolMetrics()
        metrics.record("bash", True, 50)
        metrics.reset()
        stats = metrics.get_stats(hours=24)
        assert stats.total_calls == 0


# ==================== MetricsCollector Tests ====================


class TestMetricsCollector:
    """测试集中式指标收集器。"""

    def setup_method(self):
        """每个测试前重置全局实例。"""
        reset_metrics_collector()

    def test_singleton_pattern(self):
        """测试单例模式。"""
        collector1 = get_metrics_collector()
        collector2 = get_metrics_collector()
        assert collector1 is collector2

    def test_record_retrieval(self):
        """测试通过收集器记录检索事件。"""
        collector = MetricsCollector()
        collector.record_retrieval(
            query="test query",
            results_count=2,
            hit=True,
            latency_ms=100,
            tier="long_term",
            relevance_scores=[0.8, 0.6],
        )

        stats = collector.retrieval.get_stats(hours=24)
        assert stats.total_queries == 1
        assert stats.hit_count == 1

    def test_record_tool_call(self):
        """测试通过收集器记录工具调用。"""
        collector = MetricsCollector()
        collector.record_tool_call(
            tool_name="bash",
            success=True,
            latency_ms=50,
        )

        stats = collector.tools.get_stats(hours=24)
        assert stats.total_calls == 1
        assert stats.success_count == 1

    def test_get_report(self):
        """测试获取综合报告。"""
        collector = MetricsCollector()

        # 记录一些数据
        collector.record_retrieval("q1", 3, True, 100, "long_term", [0.8, 0.6, 0.4])
        collector.record_retrieval("q2", 0, False, 50, "working")
        collector.record_tool_call("bash", True, 50)
        collector.record_tool_call("bash", False, 30, error_type="TimeoutError")

        report = collector.get_report(hours=24)

        # 验证报告结构
        assert "generated_at" in report
        assert "time_range_hours" in report
        assert "health_score" in report
        assert "retrieval" in report
        assert "tools" in report

        # 验证检索数据
        assert report["retrieval"]["total_queries"] == 2
        assert report["retrieval"]["hit_count"] == 1
        assert abs(report["retrieval"]["hit_rate"] - 0.5) < 0.01

        # 验证工具数据
        assert report["tools"]["total_calls"] == 2
        assert report["tools"]["success_count"] == 1
        assert abs(report["tools"]["success_rate"] - 0.5) < 0.01

    def test_health_score_calculation(self):
        """测试健康度评分计算。"""
        collector = MetricsCollector()

        # 高命中率高成功率场景
        for _ in range(10):
            collector.record_retrieval("q", 3, True, 100, "long_term")
            collector.record_tool_call("bash", True, 50)

        report = collector.get_report(hours=24)
        assert report["health_score"] >= 70  # Should be good

    def test_health_score_with_failures(self):
        """测试有失败时的健康度。"""
        collector = MetricsCollector()

        # 低命中率低成功率场景
        for _ in range(10):
            collector.record_retrieval("q", 0, False, 1000, "long_term")
            collector.record_tool_call("bash", False, 500, error_type="Error")

        report = collector.get_report(hours=24)
        assert report["health_score"] < 50  # Should be poor

    def test_persist_and_load(self, tmp_path):
        """测试指标持久化和加载。"""
        collector = MetricsCollector(persist_dir=str(tmp_path / "metrics"))

        collector.record_retrieval("q1", 3, True, 100, "long_term")
        collector.record_tool_call("bash", True, 50)

        collector.persist()

        # 验证文件存在
        json_files = list((tmp_path / "metrics").glob("metrics_*.json"))
        assert len(json_files) == 1

        # 验证可以加载
        loaded = collector.load_latest()
        assert loaded is not None
        assert loaded["retrieval"]["total_queries"] == 1
        assert loaded["tools"]["total_calls"] == 1

    def test_reset(self):
        """测试重置收集器。"""
        collector = MetricsCollector()
        collector.record_retrieval("q1", 3, True, 100, "long_term")
        collector.record_tool_call("bash", True, 50)

        collector.reset()

        report = collector.get_report(hours=24)
        assert report["retrieval"]["total_queries"] == 0
        assert report["tools"]["total_calls"] == 0


# ==================== Types Tests ====================


class TestHealthStatus:
    """测试健康状态枚举。"""

    def test_excellent(self):
        """测试优秀状态。"""
        assert HealthStatus.from_score(95) == HealthStatus.EXCELLENT
        assert HealthStatus.from_score(90) == HealthStatus.EXCELLENT

    def test_good(self):
        """测试良好状态。"""
        assert HealthStatus.from_score(80) == HealthStatus.GOOD
        assert HealthStatus.from_score(70) == HealthStatus.GOOD

    def test_fair(self):
        """测试一般状态。"""
        assert HealthStatus.from_score(60) == HealthStatus.FAIR
        assert HealthStatus.from_score(50) == HealthStatus.FAIR

    def test_poor(self):
        """测试较差状态。"""
        assert HealthStatus.from_score(40) == HealthStatus.POOR
        assert HealthStatus.from_score(30) == HealthStatus.POOR

    def test_critical(self):
        """测试严重状态。"""
        assert HealthStatus.from_score(20) == HealthStatus.CRITICAL
        assert HealthStatus.from_score(0) == HealthStatus.CRITICAL


class TestEvaluationSnapshot:
    """测试评估快照。"""

    def test_from_report(self):
        """测试从报告创建快照。"""
        report = {
            "generated_at": datetime.now().isoformat(),
            "health_score": 85.5,
            "retrieval": {
                "hit_rate": 0.75,
                "avg_latency_ms": 120.0,
                "total_queries": 100,
            },
            "tools": {
                "success_rate": 0.92,
                "avg_latency_ms": 45.0,
                "total_calls": 200,
            },
        }

        snapshot = EvaluationSnapshot.from_report(report)
        assert snapshot.health_score == 85.5
        assert snapshot.health_status == HealthStatus.GOOD
        assert snapshot.retrieval_hit_rate == 0.75
        assert snapshot.tool_success_rate == 0.92
        assert snapshot.total_retrieval_queries == 100
        assert snapshot.total_tool_calls == 200

    def test_to_dict(self):
        """测试快照转字典。"""
        snapshot = EvaluationSnapshot(
            timestamp=datetime.now(),
            health_score=85.5,
            health_status=HealthStatus.GOOD,
            retrieval_hit_rate=0.75,
            retrieval_avg_latency_ms=120.0,
            tool_success_rate=0.92,
            tool_avg_latency_ms=45.0,
            total_retrieval_queries=100,
            total_tool_calls=200,
        )

        d = snapshot.to_dict()
        assert d["health_score"] == 85.5
        assert d["health_status"] == "good"
        assert d["retrieval_hit_rate"] == 0.75
        assert d["tool_success_rate"] == 0.92


class TestTargetThresholds:
    """测试目标指标阈值。"""

    def test_thresholds_defined(self):
        """测试所有关键指标都有阈值。"""
        required_keys = [
            "retrieval_hit_rate",
            "retrieval_avg_latency_ms",
            "tool_success_rate",
            "tool_avg_latency_ms",
            "health_score",
        ]
        for key in required_keys:
            assert key in TARGET_THRESHOLDS
            assert "excellent" in TARGET_THRESHOLDS[key]
            assert "good" in TARGET_THRESHOLDS[key]
