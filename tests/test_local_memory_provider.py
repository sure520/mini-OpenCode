"""Tests for LocalMemoryProvider — SQLite FTS5 local memory (real tmp db)."""

from __future__ import annotations

from pathlib import Path

import pytest

from mini_opencode.services.memory.local_store import LocalMemoryProvider


@pytest.fixture
async def provider(tmp_path: Path):
    p = LocalMemoryProvider(db_path=tmp_path / "mem.db", user_id="u1", search_limit=5)
    await p.initialize(session_id="s1")
    yield p
    await p.shutdown()


class TestContract:
    def test_name_and_available(self, tmp_path: Path) -> None:
        p = LocalMemoryProvider(db_path=tmp_path / "x.db")
        assert p.name == "local"
        assert p.is_available() is True
        assert p.get_tool_schemas() == []
        assert p.system_prompt_block() == ""


class TestExtractMemoryContent:
    def _p(self, tmp_path: Path) -> LocalMemoryProvider:
        return LocalMemoryProvider(db_path=tmp_path / "x.db")

    def test_short_message_skipped(self, tmp_path: Path) -> None:
        assert self._p(tmp_path)._extract_memory_content("hi", "ok") == ""

    def test_command_skipped(self, tmp_path: Path) -> None:
        cmd = "/clear something long enough to exceed fifty chars threshold here"
        assert self._p(tmp_path)._extract_memory_content(cmd, "ok") == ""

    def test_meaningful_stored(self, tmp_path: Path) -> None:
        msg = "Please refactor the authentication module to use JWT tokens instead of sessions."
        out = self._p(tmp_path)._extract_memory_content(msg, "done")
        assert "authentication" in out

    def test_long_content_truncated(self, tmp_path: Path) -> None:
        msg = "x" * 600
        out = self._p(tmp_path)._extract_memory_content(msg, "")
        assert out.endswith("...")
        assert len(out) <= 503


class TestEstimateImportance:
    def test_base(self) -> None:
        assert LocalMemoryProvider._estimate_importance("short") == pytest.approx(0.3)

    def test_long_boosts(self) -> None:
        assert LocalMemoryProvider._estimate_importance("a" * 600) > 0.4

    def test_code_boost(self) -> None:
        assert LocalMemoryProvider._estimate_importance("def foo(): pass") > 0.3

    def test_decision_boost(self) -> None:
        assert LocalMemoryProvider._estimate_importance("we decided to use X") > 0.3

    def test_capped_at_one(self) -> None:
        content = "def x" + "y" * 600 + " important decided remember conclusion ```"
        assert LocalMemoryProvider._estimate_importance(content) <= 1.0


class TestRoundtrip:
    async def test_sync_then_prefetch(self, provider: LocalMemoryProvider) -> None:
        await provider.sync_turn(
            "I need to implement a REST API for user authentication with JWT.",
            "Sure, here is the implementation...",
        )
        result = await provider.prefetch("authentication JWT")
        assert "Long-term Memory" in result
        assert "authentication" in result.lower() or "JWT" in result

    async def test_prefetch_empty_query(self, provider: LocalMemoryProvider) -> None:
        assert await provider.prefetch("") == ""

    async def test_prefetch_no_match(self, provider: LocalMemoryProvider) -> None:
        await provider.sync_turn(
            "Implement the payment gateway integration for the checkout flow.",
            "ok",
        )
        result = await provider.prefetch("zzznonexistentquery")
        assert result == ""

    async def test_sync_short_skipped(self, provider: LocalMemoryProvider) -> None:
        await provider.sync_turn("hi", "ok")  # too short, no store
        assert await provider.prefetch("hi") == ""

    async def test_shutdown_idempotent(self, provider: LocalMemoryProvider) -> None:
        await provider.shutdown()
        await provider.shutdown()  # must not raise
