"""Unit tests for Mem0Provider pure logic — no real Mem0 backend required.

Covers re-ranking (time decay + importance parsing), prefetch/sync_turn guards
and formatting, availability caching, and lifecycle helpers by injecting a fake
client into ``_mem0``. The real-backend flow is covered by
``test_mem0_integration.py`` (integration-marked, skipped without config).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from mini_opencode.services.memory.mem0_provider import Mem0Provider


def _provider(**kwargs: Any) -> Mem0Provider:
    return Mem0Provider(**kwargs)


class TestStaticSurface:
    def test_name(self) -> None:
        assert _provider().name == "mem0"

    def test_system_prompt_block_empty(self) -> None:
        assert _provider().system_prompt_block() == ""

    def test_no_tool_schemas(self) -> None:
        assert _provider().get_tool_schemas() == []


class TestAvailabilityCache:
    def test_cached_true(self) -> None:
        p = _provider()
        p._available = True
        assert p.is_available() is True

    def test_cached_false(self) -> None:
        p = _provider()
        p._available = False
        assert p.is_available() is False

    def test_uncached_returns_bool(self) -> None:
        # Whatever the environment, the first call must resolve to a bool
        assert isinstance(_provider().is_available(), bool)


class TestRerank:
    def test_recent_outranks_old(self) -> None:
        p = _provider()
        now = datetime.now()
        old = (now - timedelta(days=60)).isoformat()
        recent = now.isoformat()
        ranked = p._rerank_results(
            [
                {"memory": "old", "score": 0.7, "created_at": old, "metadata": {}},
                {"memory": "recent", "score": 0.7, "created_at": recent, "metadata": {}},
            ]
        )
        assert ranked[0]["content"] == "recent"

    def test_importance_string_parsed(self) -> None:
        p = _provider()
        ranked = p._rerank_results(
            [{"memory": "m", "score": 0.5, "created_at": "", "metadata": {"importance": "0.9"}}]
        )
        assert ranked[0]["importance"] == pytest.approx(0.9)

    def test_importance_invalid_string_defaults(self) -> None:
        p = _provider()
        ranked = p._rerank_results(
            [{"memory": "m", "score": 0.5, "created_at": "", "metadata": {"importance": "abc"}}]
        )
        assert ranked[0]["importance"] == pytest.approx(0.3)

    def test_invalid_created_at_uses_now(self) -> None:
        p = _provider()
        ranked = p._rerank_results(
            [{"memory": "m", "score": 0.5, "created_at": "not-a-date", "metadata": {}}]
        )
        # decay for "now" is 1.0 (age 0) capped by formula → close to 0.5**0
        assert ranked[0]["decay"] == pytest.approx(0.5 ** 0, abs=0.05)

    def test_empty_list(self) -> None:
        assert _provider()._rerank_results([]) == []


class TestPrefetch:
    async def test_no_client_returns_empty(self) -> None:
        assert await _provider().prefetch("query") == ""

    async def test_blank_query_returns_empty(self) -> None:
        p = _provider()
        p._mem0 = SimpleNamespace(search=lambda **_k: {"results": []})
        assert await p.prefetch("   ") == ""

    async def test_formats_ranked_results(self) -> None:
        p = _provider(user_id="u", search_limit=5)
        now = datetime.now().isoformat()
        p._mem0 = SimpleNamespace(
            search=lambda **_k: {
                "results": [
                    {"memory": "prefers pytest", "score": 0.9, "created_at": now, "metadata": {}}
                ]
            }
        )
        out = await p.prefetch("testing")
        assert "Long-term Memory (Mem0)" in out
        assert "prefers pytest" in out

    async def test_empty_results_returns_empty(self) -> None:
        p = _provider()
        p._mem0 = SimpleNamespace(search=lambda **_k: {"results": []})
        assert await p.prefetch("q") == ""

    async def test_search_error_is_swallowed(self) -> None:
        def _boom(**_k: Any) -> dict:
            raise RuntimeError("backend down")

        p = _provider()
        p._mem0 = SimpleNamespace(search=_boom)
        assert await p.prefetch("q") == ""


class TestSyncTurn:
    async def test_no_client_noop(self) -> None:
        await _provider().sync_turn("a meaningful sentence", "reply")  # must not raise

    async def test_short_content_skipped(self) -> None:
        calls: list = []
        p = _provider()
        p._mem0 = SimpleNamespace(add=lambda **kw: calls.append(kw))
        await p.sync_turn("short", "reply")
        assert calls == []

    async def test_valid_interaction_stored(self) -> None:
        calls: list = []
        p = _provider(user_id="u")
        p._mem0 = SimpleNamespace(add=lambda **kw: calls.append(kw))
        await p.sync_turn("this is a long enough user message", "assistant reply")
        assert len(calls) == 1
        assert calls[0]["user_id"] == "u"

    async def test_add_error_swallowed(self) -> None:
        def _boom(**_k: Any) -> None:
            raise RuntimeError("store failed")

        p = _provider()
        p._mem0 = SimpleNamespace(add=_boom)
        await p.sync_turn("this is a long enough user message", "reply")  # must not raise


class TestLifecycle:
    async def test_initialize_sets_session_and_user(self) -> None:
        p = _provider()
        p._mem0 = SimpleNamespace()  # already initialized → skip client build
        await p.initialize("sess-1", user_id="alice")
        assert p._session_id == "sess-1"
        assert p._user_id == "alice"

    async def test_shutdown_releases_client(self) -> None:
        p = _provider()
        p._mem0 = SimpleNamespace()
        await p.shutdown()
        assert p._mem0 is None
