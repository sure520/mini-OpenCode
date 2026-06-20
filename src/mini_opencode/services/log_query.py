"""Structured log query service.

Reads JSON log files produced by the structlog-based logging system
and provides filtering/searching capabilities for the TUI.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass
class LogEntry:
    """A single parsed log entry."""

    timestamp: str
    level: str
    event: str
    logger: str
    data: dict[str, Any] = field(default_factory=dict)

    def matches(
        self,
        level: str | None = None,
        keyword: str | None = None,
        logger_name: str | None = None,
    ) -> bool:
        """Check if this entry matches the given filters."""
        if level and self.level.upper() != level.upper():
            return False
        if logger_name and logger_name not in self.logger:
            return False
        if keyword:
            kw = keyword.lower()
            searchable = f"{self.event} {json.dumps(self.data, ensure_ascii=False)}".lower()
            if kw not in searchable:
                return False
        return True

    def format_compact(self) -> str:
        """Format as a single-line summary for TUI display."""
        ts = self.timestamp.split("T")[-1] if "T" in self.timestamp else self.timestamp
        # Truncate to time portion only
        ts = ts[:19]
        extra = ""
        if self.data:
            # Show first 2 key-value pairs
            items = list(self.data.items())[:2]
            parts = [f"{k}={v}" for k, v in items]
            extra = " | " + " ".join(parts)
        return f"[{ts}] {self.level:5s} {self.event}{extra}"


class LogQueryService:
    """Query and filter structured JSON log files."""

    def __init__(self, log_dir: Path) -> None:
        self._log_dir = log_dir

    def query(
        self,
        level: str | None = None,
        keyword: str | None = None,
        logger_name: str | None = None,
        log_file: str | None = None,
        limit: int = 50,
        tail: bool = True,
    ) -> list[LogEntry]:
        """Search log files with optional filters.

        Args:
            level: Filter by log level (DEBUG/INFO/WARNING/ERROR).
            keyword: Substring search in event + data fields.
            logger_name: Filter by logger name substring.
            log_file: Specific log file name (e.g. "agent"). Defaults to all.
            limit: Maximum entries to return.
            tail: If True, return the most recent entries.

        Returns:
            List of matching LogEntry objects.
        """
        entries = self._load_entries(log_file)

        # Apply filters
        filtered = [
            e for e in entries
            if e.matches(level=level, keyword=keyword, logger_name=logger_name)
        ]

        # Apply limit (tail = most recent)
        if tail and len(filtered) > limit:
            filtered = filtered[-limit:]
        elif not tail and len(filtered) > limit:
            filtered = filtered[:limit]

        return filtered

    def list_files(self) -> list[dict[str, Any]]:
        """List available log files with metadata.

        Returns:
            List of dicts with keys: name, path, size_kb, modified, line_count.
        """
        result: list[dict[str, Any]] = []
        if not self._log_dir.exists():
            return result

        for p in sorted(self._log_dir.glob("*.log")):
            try:
                stat = p.stat()
                # Count lines
                line_count = 0
                with open(p, "r", encoding="utf-8") as f:
                    for _ in f:
                        line_count += 1
                result.append({
                    "name": p.stem,
                    "path": str(p),
                    "size_kb": round(stat.st_size / 1024, 1),
                    "modified": datetime.fromtimestamp(stat.st_mtime).strftime(
                        "%Y-%m-%d %H:%M"
                    ),
                    "line_count": line_count,
                })
            except Exception:
                continue

        return result

    def get_summary(self) -> dict[str, Any]:
        """Get a summary of the log directory.

        Returns:
            Dict with log_dir, file_count, total_size_kb, files.
        """
        files = self.list_files()
        total_size = sum(f["size_kb"] for f in files)
        return {
            "log_dir": str(self._log_dir),
            "file_count": len(files),
            "total_size_kb": round(total_size, 1),
            "files": [f["name"] for f in files],
        }

    def _load_entries(self, log_file: str | None = None) -> list[LogEntry]:
        """Parse JSON log files into LogEntry objects.

        Args:
            log_file: If specified, only load this file (by stem name).
        """
        entries: list[LogEntry] = []
        if not self._log_dir.exists():
            return entries

        patterns = [f"{log_file}*.log"] if log_file else ["*.log"]
        files: list[Path] = []
        for pat in patterns:
            files.extend(self._log_dir.glob(pat))

        for filepath in sorted(files):
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        entry = self._parse_line(line)
                        if entry:
                            entries.append(entry)
            except Exception:
                continue

        return entries

    @staticmethod
    def _parse_line(line: str) -> LogEntry | None:
        """Parse a single JSON log line."""
        try:
            data = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            return None

        if not isinstance(data, dict):
            return None

        return LogEntry(
            timestamp=data.get("timestamp", ""),
            level=data.get("level", "info").upper(),
            event=data.get("event", ""),
            logger=data.get("logger", ""),
            data={
                k: v for k, v in data.items()
                if k not in ("timestamp", "level", "event", "logger")
            },
        )
