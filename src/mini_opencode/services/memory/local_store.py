"""LocalMemoryProvider — SQLite FTS5 based local long-term memory.

Fallback provider when Mem0 is not available. Uses SQLite's built-in
FTS5 full-text search for memory recall. Zero external dependencies
(Python 3.12 built-in sqlite3 supports FTS5).

Storage: {project_root}/.mini-opencode/memory/memories.db

Features:
- FTS5 full-text search with BM25 ranking
- Time decay re-ranking
- Importance scoring based on content analysis
- Async via aiosqlite (or sync fallback with run_in_executor)
- Automatic schema creation on first use
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .provider import MemoryProvider

logger = logging.getLogger(__name__)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content TEXT NOT NULL,
    user_id TEXT NOT NULL DEFAULT 'default',
    session_id TEXT DEFAULT '',
    importance REAL DEFAULT 0.3,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata TEXT DEFAULT '{}'
);

CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    content,
    content='memories',
    content_rowid='id',
    tokenize='unicode61'
);

-- Triggers to keep FTS in sync
CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, content) VALUES (new.id, new.content);
END;

CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content) VALUES('delete', old.id, old.content);
END;

CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content) VALUES('delete', old.id, old.content);
    INSERT INTO memories_fts(rowid, content) VALUES (new.id, new.content);
END;
"""


class LocalMemoryProvider(MemoryProvider):
    """SQLite FTS5 based local long-term memory provider.

    Designed as a zero-dependency fallback when Mem0 is not available.
    Uses SQLite's built-in FTS5 for full-text search.
    """

    def __init__(
        self,
        db_path: Path | str | None = None,
        user_id: str = "default",
        search_limit: int = 10,
    ) -> None:
        self._db_path = Path(db_path) if db_path else None
        self._user_id = user_id
        self._search_limit = search_limit
        self._session_id: str = ""
        self._conn: sqlite3.Connection | None = None

    @property
    def name(self) -> str:
        return "local"

    def is_available(self) -> bool:
        """Always available — uses built-in sqlite3."""
        return True

    async def initialize(self, session_id: str, **kwargs) -> None:
        """Initialize SQLite database and create schema."""
        self._session_id = session_id

        if "user_id" in kwargs:
            self._user_id = kwargs["user_id"]

        if "project_root" in kwargs and self._db_path is None:
            self._db_path = (
                Path(kwargs["project_root"]) / ".mini-opencode" / "memory" / "memories.db"
            )

        if self._db_path is None:
            self._db_path = Path.cwd() / ".mini-opencode" / "memory" / "memories.db"

        # Ensure directory exists
        self._db_path.parent.mkdir(parents=True, exist_ok=True)

        # Initialize database
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._init_db)

        logger.info(
            "LocalMemoryProvider initialized: db=%s user=%s",
            self._db_path,
            self._user_id,
        )

    def system_prompt_block(self) -> str:
        """No static system prompt — all context comes from prefetch."""
        return ""

    async def prefetch(self, query: str, *, session_id: str = "") -> str:
        """Full-text search with BM25 ranking + time decay."""
        if not query.strip() or self._conn is None:
            return ""

        try:
            loop = asyncio.get_running_loop()
            results = await loop.run_in_executor(
                None, self._search, query
            )

            if not results:
                return ""

            lines: list[str] = ["## Long-term Memory (Local)"]
            for content, relevance in results[: self._search_limit]:
                lines.append(f"- [{relevance:.2f}] {content}")

            return "\n".join(lines)

        except Exception as e:
            logger.warning("Local memory prefetch failed: %s", e)
            return ""

    async def sync_turn(
        self,
        user_content: str,
        assistant_content: str,
        *,
        session_id: str = "",
    ) -> None:
        """Store interaction summary in local memory."""
        if not user_content.strip() or len(user_content.strip()) < 10:
            return

        if self._conn is None:
            return

        # Extract key information from the interaction
        # Store the user's intent as a memory entry
        content = self._extract_memory_content(user_content, assistant_content)
        if not content:
            return

        try:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(
                None,
                self._add_memory,
                content,
                session_id or self._session_id,
            )
        except Exception as e:
            logger.warning("Local memory sync_turn failed: %s", e)

    def get_tool_schemas(self) -> list[dict[str, Any]]:
        """No tools — context-only provider."""
        return []

    async def shutdown(self) -> None:
        """Close database connection."""
        if self._conn:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    # -- Private methods -----------------------------------------------------

    def _init_db(self) -> None:
        """Create database and schema."""
        self._conn = sqlite3.connect(
            str(self._db_path),
            check_same_thread=False,
        )
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(_SCHEMA_SQL)
        self._conn.commit()

    def _search(self, query: str) -> list[tuple[str, float]]:
        """Search using FTS5 with BM25 + time decay re-ranking."""
        if not self._conn:
            return []

        # FTS5 search with BM25 ranking
        try:
            cursor = self._conn.execute(
                """
                SELECT m.content, m.importance, m.created_at,
                       bm25(memories_fts) as rank
                FROM memories_fts
                JOIN memories m ON m.id = memories_fts.rowid
                WHERE memories_fts MATCH ?
                AND m.user_id = ?
                ORDER BY rank
                LIMIT ?
                """,
                (query, self._user_id, self._search_limit * 3),
            )
            rows = cursor.fetchall()
        except sqlite3.OperationalError:
            # FTS match syntax error — fall back to LIKE
            cursor = self._conn.execute(
                """
                SELECT content, importance, created_at, 0.5 as rank
                FROM memories
                WHERE content LIKE ?
                AND user_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (f"%{query}%", self._user_id, self._search_limit * 3),
            )
            rows = cursor.fetchall()

        if not rows:
            return []

        # Re-rank with time decay
        now = datetime.now()
        results: list[tuple[str, float]] = []

        for content, importance, created_str, bm25_rank in rows:
            # Parse created_at
            try:
                created_at = datetime.fromisoformat(created_str)
            except (ValueError, TypeError):
                created_at = now

            # Time decay (half-life 7 days)
            age_days = (now - created_at).total_seconds() / 86400
            decay = max(0.1, 0.5 ** (age_days / 7.0))

            # BM25 score (lower is better in SQLite FTS5, normalize)
            bm25_score = max(0, min(1, -bm25_rank / 10))

            # Combined relevance
            relevance = (
                bm25_score * 0.5
                + decay * 0.3
                + (importance or 0.3) * 0.2
            )

            results.append((content, relevance))

        results.sort(key=lambda x: x[1], reverse=True)
        return results

    def _add_memory(self, content: str, session_id: str) -> None:
        """Add a memory entry to the database."""
        if not self._conn:
            return

        now = datetime.now().isoformat()
        importance = self._estimate_importance(content)

        self._conn.execute(
            """
            INSERT INTO memories (content, user_id, session_id, importance, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (content, self._user_id, session_id, importance, now, now),
        )
        self._conn.commit()

    def _extract_memory_content(
        self, user_content: str, assistant_content: str
    ) -> str:
        """Extract key memory content from a turn.

        Simple heuristic: if the user's message contains meaningful
        information (not just short commands), store a condensed version.
        """
        # Skip very short or command-like messages
        if len(user_content) < 50:
            return ""

        # Skip if it looks like a simple command
        command_prefixes = ("/", "!", "cd ", "ls ", "cat ")
        if any(user_content.strip().startswith(p) for p in command_prefixes):
            return ""

        # Store a condensed version (first 500 chars)
        content = user_content[:500].strip()
        if len(user_content) > 500:
            content += "..."

        return content

    @staticmethod
    def _estimate_importance(content: str) -> float:
        """Simple importance estimation based on content characteristics."""
        importance = 0.3  # base

        # Longer content is generally more important
        if len(content) > 200:
            importance += 0.1
        if len(content) > 500:
            importance += 0.1

        # Content with code is more important
        code_indicators = ("```", "def ", "class ", "import ", "function ")
        if any(ind in content for ind in code_indicators):
            importance += 0.1

        # Content with decisions/conclusions
        decision_indicators = ("decided", "chose", "conclusion", "important", "remember")
        if any(ind in content.lower() for ind in decision_indicators):
            importance += 0.1

        return min(1.0, importance)
