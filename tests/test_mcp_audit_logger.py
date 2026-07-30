"""Complementary unit tests for the MCP AuditLogger.

``test_mcp_security.py`` already covers basic ``log_call``/sanitize/truncate and
a simple ``get_stats``. This module targets the remaining uncovered branches:
duration/serialization, entry-count reload, rotation, blocked-call statistics +
violations, the stats cache, and log cleanup.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from mini_opencode.tools.mcp.audit_logger import AuditLogEntry, AuditLogger


@pytest.fixture
def logger(tmp_path: Path) -> AuditLogger:
    return AuditLogger(log_dir=tmp_path / "audit")


class TestAuditLogEntry:
    def test_set_duration(self) -> None:
        entry = AuditLogEntry("t", {}, "success")
        entry.set_duration(time.time() - 0.05)
        assert entry.duration_ms >= 0

    def test_to_dict_keys(self) -> None:
        d = AuditLogEntry("t", {"a": 1}, "success", risk_level="high").to_dict()
        assert d["tool_name"] == "t"
        assert d["risk_level"] == "high"
        assert set(d) >= {"timestamp", "tool_name", "args", "result", "duration_ms"}

    def test_to_json_is_single_line(self) -> None:
        raw = AuditLogEntry("t", {"a": 1}, "success").to_json()
        assert "\n" not in raw
        assert json.loads(raw)["tool_name"] == "t"

    def test_non_sensitive_short_value_preserved(self) -> None:
        entry = AuditLogEntry("t", {"path": "/tmp/x"}, "success")
        assert entry.args["path"] == "/tmp/x"


class TestEntryCountReload:
    def test_reload_counts_existing_entries(self, tmp_path: Path) -> None:
        first = AuditLogger(log_dir=tmp_path / "audit")
        first.log_call("tool", {}, "success")
        first.log_call("tool", {}, "success")
        # A fresh logger on the same directory reads today's file
        second = AuditLogger(log_dir=tmp_path / "audit")
        assert second.entry_count == 2


class TestRotation:
    def test_rotation_resets_count_but_keeps_writing(self, tmp_path: Path) -> None:
        lg = AuditLogger(log_dir=tmp_path / "audit", max_entries_per_file=2)
        lg.log_call("a", {}, "success")
        lg.log_call("b", {}, "success")
        lg.log_call("c", {}, "success")  # triggers rotation
        assert lg.entry_count == 1
        lines = [ln for ln in lg.current_log_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert len(lines) == 3


class TestStats:
    def test_stats_counts_by_result(self, logger: AuditLogger) -> None:
        logger.log_call("t1", {}, "success")
        logger.log_call("t2", {}, "failure")
        logger.log_call("t3", {}, "blocked", risk_level="high", blocked_reason="denylist")
        stats = logger.get_stats(force_recalculate=True)
        assert stats["total_calls"] == 3
        assert stats["success_calls"] == 1
        assert stats["failed_calls"] == 1
        assert stats["blocked_calls"] == 1
        assert stats["calls_by_risk"].get("high") == 1
        assert len(stats["security_violations"]) == 1
        assert stats["security_violations"][0]["reason"] == "denylist"

    def test_stats_avg_duration(self, logger: AuditLogger) -> None:
        logger.log_call("t1", {}, "success")
        stats = logger.get_stats(force_recalculate=True)
        assert "avg_duration_ms" in stats
        assert stats["avg_duration_ms"] >= 0

    def test_stats_cache_returns_stale_without_force(self, logger: AuditLogger) -> None:
        logger.log_call("t1", {}, "success")
        first = logger.get_stats(force_recalculate=True)
        logger.log_call("t2", {}, "success")
        cached = logger.get_stats()  # no force → stale cache
        assert cached["total_calls"] == first["total_calls"] == 1
        fresh = logger.get_stats(force_recalculate=True)
        assert fresh["total_calls"] == 2

    def test_stats_empty_dir(self, logger: AuditLogger) -> None:
        stats = logger.get_stats(force_recalculate=True)
        assert stats["total_calls"] == 0
        assert stats["avg_duration_ms"] == 0.0


class TestViolations:
    def test_recent_violations_limited(self, logger: AuditLogger) -> None:
        for i in range(3):
            logger.log_call(f"t{i}", {}, "blocked", blocked_reason=f"r{i}")
        recent = logger.get_recent_violations(limit=2)
        assert len(recent) == 2
        assert recent[-1]["reason"] == "r2"


class TestClearLogs:
    def test_clear_removes_old_log(self, logger: AuditLogger, tmp_path: Path) -> None:
        old = tmp_path / "audit" / "mcp_audit_2020-01-01.log"
        old.write_text("{}\n", encoding="utf-8")
        cleaned = logger.clear_logs(days_old=1)
        assert cleaned >= 1
        assert not old.exists()

    def test_clear_keeps_recent_log(self, logger: AuditLogger) -> None:
        logger.log_call("t", {}, "success")
        logger.clear_logs(days_old=1)
        # Today's log must survive
        assert logger.current_log_file.exists()
