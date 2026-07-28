"""Tests for LogQueryService and LogEntry."""

from __future__ import annotations

import json
from pathlib import Path

from mini_opencode.services.log_query import LogEntry, LogQueryService


# ==================== LogEntry ====================


class TestLogEntry:
    def test_matches_no_filters(self):
        e = LogEntry(timestamp="2026-01-01T12:00:00", level="INFO", event="test", logger="app")
        assert e.matches() is True

    def test_matches_level(self):
        e = LogEntry(timestamp="", level="ERROR", event="err", logger="app")
        assert e.matches(level="error") is True
        assert e.matches(level="INFO") is False

    def test_matches_keyword_in_event(self):
        e = LogEntry(timestamp="", level="INFO", event="agent started", logger="app")
        assert e.matches(keyword="agent") is True
        assert e.matches(keyword="missing") is False

    def test_matches_keyword_in_data(self):
        e = LogEntry(timestamp="", level="INFO", event="x", logger="app", data={"tool": "bash"})
        assert e.matches(keyword="bash") is True

    def test_matches_logger_name(self):
        e = LogEntry(timestamp="", level="INFO", event="x", logger="mini_opencode.agent")
        assert e.matches(logger_name="agent") is True
        assert e.matches(logger_name="cli") is False

    def test_matches_combined_filters(self):
        e = LogEntry(timestamp="", level="ERROR", event="fail", logger="agent", data={"code": 500})
        assert e.matches(level="ERROR", keyword="fail", logger_name="agent") is True
        assert e.matches(level="ERROR", keyword="missing") is False

    def test_format_compact_basic(self):
        e = LogEntry(timestamp="2026-01-01T14:30:45", level="INFO", event="started", logger="app")
        result = e.format_compact()
        assert "14:30:45" in result
        assert "INFO" in result
        assert "started" in result

    def test_format_compact_with_data(self):
        e = LogEntry(
            timestamp="2026-01-01T14:30:45",
            level="ERROR",
            event="fail",
            logger="app",
            data={"code": 500, "msg": "oops"},
        )
        result = e.format_compact()
        assert "code=500" in result


# ==================== LogQueryService ====================


class TestLogQueryService:
    def _create_log_file(self, tmp_path: Path, entries: list[dict]) -> Path:
        log_dir = tmp_path / "logs"
        log_dir.mkdir(exist_ok=True)
        log_file = log_dir / "app.log"
        lines = [json.dumps(e) + "\n" for e in entries]
        log_file.write_text("".join(lines), encoding="utf-8")
        return log_dir

    def test_query_all(self, tmp_path: Path):
        log_dir = self._create_log_file(tmp_path, [
            {"timestamp": "2026-01-01T10:00:00", "level": "info", "event": "a", "logger": "app"},
            {"timestamp": "2026-01-01T10:01:00", "level": "error", "event": "b", "logger": "app"},
        ])
        svc = LogQueryService(log_dir)
        results = svc.query()
        assert len(results) == 2

    def test_query_level_filter(self, tmp_path: Path):
        log_dir = self._create_log_file(tmp_path, [
            {"timestamp": "", "level": "info", "event": "a", "logger": "app"},
            {"timestamp": "", "level": "error", "event": "b", "logger": "app"},
        ])
        svc = LogQueryService(log_dir)
        results = svc.query(level="ERROR")
        assert len(results) == 1
        assert results[0].event == "b"

    def test_query_keyword_filter(self, tmp_path: Path):
        log_dir = self._create_log_file(tmp_path, [
            {"timestamp": "", "level": "info", "event": "agent started", "logger": "app"},
            {"timestamp": "", "level": "info", "event": "tool called", "logger": "app"},
        ])
        svc = LogQueryService(log_dir)
        results = svc.query(keyword="agent")
        assert len(results) == 1
        assert results[0].event == "agent started"

    def test_query_limit_tail(self, tmp_path: Path):
        entries = [
            {"timestamp": f"2026-01-01T10:{i:02d}:00", "level": "info", "event": f"e{i}", "logger": "app"}
            for i in range(20)
        ]
        log_dir = self._create_log_file(tmp_path, entries)
        svc = LogQueryService(log_dir)
        results = svc.query(limit=5, tail=True)
        assert len(results) == 5
        assert results[-1].event == "e19"

    def test_query_limit_head(self, tmp_path: Path):
        entries = [
            {"timestamp": f"2026-01-01T10:{i:02d}:00", "level": "info", "event": f"e{i}", "logger": "app"}
            for i in range(20)
        ]
        log_dir = self._create_log_file(tmp_path, entries)
        svc = LogQueryService(log_dir)
        results = svc.query(limit=5, tail=False)
        assert len(results) == 5
        assert results[0].event == "e0"

    def test_query_specific_file(self, tmp_path: Path):
        log_dir = tmp_path / "logs"
        log_dir.mkdir()
        (log_dir / "agent.log").write_text(
            json.dumps({"timestamp": "", "level": "info", "event": "agent_evt", "logger": "agent"}) + "\n",
            encoding="utf-8",
        )
        (log_dir / "app.log").write_text(
            json.dumps({"timestamp": "", "level": "info", "event": "app_evt", "logger": "app"}) + "\n",
            encoding="utf-8",
        )
        svc = LogQueryService(log_dir)
        results = svc.query(log_file="agent")
        assert len(results) == 1
        assert results[0].event == "agent_evt"

    def test_list_files(self, tmp_path: Path):
        log_dir = tmp_path / "logs"
        log_dir.mkdir()
        (log_dir / "app.log").write_text("line1\nline2\n", encoding="utf-8")
        svc = LogQueryService(log_dir)
        files = svc.list_files()
        assert len(files) == 1
        assert files[0]["name"] == "app"
        assert files[0]["line_count"] == 2

    def test_get_summary(self, tmp_path: Path):
        log_dir = tmp_path / "logs"
        log_dir.mkdir()
        (log_dir / "app.log").write_text("line\n", encoding="utf-8")
        svc = LogQueryService(log_dir)
        summary = svc.get_summary()
        assert summary["file_count"] == 1
        assert "app" in summary["files"]

    def test_empty_dir(self, tmp_path: Path):
        log_dir = tmp_path / "logs"
        log_dir.mkdir()
        svc = LogQueryService(log_dir)
        assert svc.query() == []
        assert svc.list_files() == []

    def test_nonexistent_dir(self, tmp_path: Path):
        svc = LogQueryService(tmp_path / "nonexistent")
        assert svc.query() == []

    def test_invalid_json_lines_skipped(self, tmp_path: Path):
        log_dir = tmp_path / "logs"
        log_dir.mkdir()
        content = "not json\n" + json.dumps({"timestamp": "", "level": "info", "event": "ok", "logger": "a"}) + "\n"
        (log_dir / "app.log").write_text(content, encoding="utf-8")
        svc = LogQueryService(log_dir)
        results = svc.query()
        assert len(results) == 1
        assert results[0].event == "ok"
