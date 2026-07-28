"""Mem0 as a MemoryProvider — wraps Mem0 for long-term semantic memory.

This provider handles:
- Semantic search (prefetch) with decay/importance re-ranking
- Turn persistence (sync_turn) for automatic memory extraction
- Graceful degradation: is_available() returns False if mem0ai not installed
  or API key not configured.

No tools are exposed — Mem0 operates as context-only provider.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from .provider import MemoryProvider

logger = logging.getLogger(__name__)


class Mem0Provider(MemoryProvider):
    """Mem0 long-term memory provider.

    Uses Mem0's semantic search for context recall and automatic
    memory extraction from conversations.
    """

    def __init__(
        self,
        user_id: str = "default",
        search_limit: int = 10,
    ) -> None:
        self._user_id = user_id
        self._search_limit = search_limit
        self._mem0: Any = None
        self._session_id: str = ""
        self._available: bool | None = None  # Lazy check

    @property
    def name(self) -> str:
        return "mem0"

    def is_available(self) -> bool:
        """Check if mem0ai is installed and client can be initialized."""
        if self._available is not None:
            return self._available

        try:
            from mem0 import Memory  # noqa: F401
            from mini_opencode.services.memory._mem0_utils import init_mem0_client

            # Try to initialize — will fail if config/deps are missing
            client = init_mem0_client()
            self._mem0 = client
            self._available = True
        except ImportError:
            logger.debug("mem0ai not installed — Mem0Provider unavailable")
            self._available = False
        except Exception as e:
            logger.debug("Mem0 init check failed: %s — Mem0Provider unavailable", e)
            self._available = False

        return self._available

    async def initialize(self, session_id: str, **kwargs) -> None:
        """Initialize Mem0 client for the session."""
        self._session_id = session_id

        if "user_id" in kwargs:
            self._user_id = kwargs["user_id"]

        # Initialize client if not already done in is_available()
        if self._mem0 is None:
            try:
                from mini_opencode.services.memory._mem0_utils import init_mem0_client
                self._mem0 = init_mem0_client()
            except Exception as e:
                logger.error("Mem0Provider initialization failed: %s", e)
                self._available = False
                return

        logger.info(
            "Mem0Provider initialized: user_id=%s session=%s",
            self._user_id,
            session_id,
        )

    def system_prompt_block(self) -> str:
        """No static system prompt block — all context comes from prefetch."""
        return ""

    async def prefetch(self, query: str, *, session_id: str = "") -> str:
        """Semantic search in Mem0 with decay/importance re-ranking."""
        if not self._mem0 or not query.strip():
            return ""

        try:
            loop = asyncio.get_running_loop()
            mem = self._mem0
            user_id = self._user_id

            raw_results = await loop.run_in_executor(
                None,
                lambda: mem.search(
                    query=query,
                    user_id=user_id,
                    limit=self._search_limit * 2,  # Get more for re-ranking
                ),
            )

            memories = (
                raw_results.get("results", [])
                if isinstance(raw_results, dict)
                else []
            )

            if not memories:
                return ""

            # Re-rank with decay and importance
            ranked = self._rerank_results(memories)

            # Format top results
            if not ranked:
                return ""

            lines: list[str] = ["## Long-term Memory (Mem0)"]
            for item in ranked[: self._search_limit]:
                content = item["content"]
                score = item["relevance"]
                lines.append(f"- [{score:.2f}] {content}")

            return "\n".join(lines)

        except Exception as e:
            logger.warning("Mem0 prefetch failed (non-fatal): %s", e)
            return ""

    async def sync_turn(
        self,
        user_content: str,
        assistant_content: str,
        *,
        session_id: str = "",
    ) -> None:
        """Store interaction in Mem0 for future recall."""
        if not self._mem0:
            return

        # Only store meaningful interactions
        if not user_content.strip() or len(user_content.strip()) < 10:
            return

        try:
            loop = asyncio.get_running_loop()
            mem = self._mem0
            user_id = self._user_id

            messages = [
                {"role": "user", "content": user_content},
                {"role": "assistant", "content": assistant_content},
            ]

            await loop.run_in_executor(
                None,
                lambda: mem.add(
                    messages=messages,
                    user_id=user_id,
                    infer=True,
                ),
            )

        except Exception as e:
            logger.warning("Mem0 sync_turn failed (non-fatal): %s", e)

    def get_tool_schemas(self) -> list[dict[str, Any]]:
        """Mem0 does not expose tools — context-only provider."""
        return []

    async def shutdown(self) -> None:
        """Release Mem0 reference so QdrantClient safe-del is triggered."""
        self._mem0 = None

    # -- Private helpers -----------------------------------------------------

    def _rerank_results(
        self, memories: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Re-rank Mem0 results with time decay and importance."""
        now = datetime.now()
        ranked: list[dict[str, Any]] = []

        for mem_data in memories:
            content = mem_data.get("memory", "")
            metadata = mem_data.get("metadata", {})
            created_str = mem_data.get("created_at", "")
            similarity = mem_data.get("score", 0.7)

            # Parse created_at
            try:
                created_at = datetime.fromisoformat(
                    created_str.replace("Z", "+00:00")
                )
            except (ValueError, AttributeError):
                created_at = now

            # Time decay (exponential, half-life 7 days)
            age_days = (now - created_at).total_seconds() / 86400
            decay = max(0.1, 0.5 ** (age_days / 7.0))

            # Importance from metadata
            importance = metadata.get("importance", 0.3)
            if isinstance(importance, str):
                try:
                    importance = float(importance)
                except (ValueError, TypeError):
                    importance = 0.3

            # Combined relevance score
            relevance = (
                similarity * 0.5
                + decay * 0.3
                + importance * 0.2
            )

            ranked.append({
                "content": content,
                "relevance": relevance,
                "similarity": similarity,
                "decay": decay,
                "importance": importance,
            })

        ranked.sort(key=lambda x: x["relevance"], reverse=True)
        return ranked
