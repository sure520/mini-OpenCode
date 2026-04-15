"""Memory middleware for dynamic memory context injection.

This middleware intercepts model calls to dynamically retrieve and inject
relevant memory context into the system prompt based on the latest user query.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from typing import TYPE_CHECKING, Any

import structlog
from langchain_core.messages import HumanMessage, SystemMessage

from langchain.agents.middleware.types import AgentMiddleware, ModelRequest, ModelResponse

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from mini_opencode.services.memory.tiered_memory import TieredMemoryManager
    from mini_opencode.services.memory_service import MemoryService

logger = structlog.get_logger()

# Maximum number of cached memory contexts
_MAX_CACHE_SIZE = 10


class MemoryMiddleware(AgentMiddleware):
    """Middleware that dynamically retrieves and injects memory context.

    On each model call, this middleware:
    1. Extracts the latest HumanMessage from the conversation
    2. Retrieves relevant memories (short-term, working, long-term)
    3. Appends the memory context to the system prompt

    A per-query cache prevents redundant retrievals during tool-calling loops.
    """

    def __init__(
        self,
        tiered_memory: TieredMemoryManager | None = None,
        memory_service: MemoryService | None = None,
    ) -> None:
        """Initialize the memory middleware.

        Args:
            tiered_memory: Tiered memory manager (preferred).
            memory_service: Flat memory service (fallback).
        """
        self.tiered_memory = tiered_memory
        self.memory_service = memory_service
        # LRU cache: maps user message content -> formatted memory context
        self._cache: OrderedDict[str, str] = OrderedDict()

    @property
    def name(self) -> str:
        """The name of this middleware instance."""
        return "MemoryMiddleware"

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        """Intercept model calls to inject dynamic memory context.

        Args:
            request: The model request containing messages and state.
            handler: The async handler to execute the model call.

        Returns:
            The model response.
        """
        # Extract the latest user message for memory retrieval
        user_messages = [
            m for m in request.messages if isinstance(m, HumanMessage)
        ]
        if not user_messages:
            return await handler(request)

        latest_query = user_messages[-1].content
        if not latest_query or not isinstance(latest_query, str):
            return await handler(request)

        # Retrieve memory context (with caching for tool-call loops)
        memory_context = await self._get_cached_memory(latest_query)

        # Inject memory context into system prompt
        if memory_context:
            base_content = (
                request.system_message.content
                if request.system_message
                else ""
            )
            new_prompt = f"{base_content}\n\n{memory_context}"
            request = request.override(
                system_message=SystemMessage(content=new_prompt)
            )

        return await handler(request)

    async def _get_cached_memory(self, query: str) -> str:
        """Get memory context with LRU caching.

        Args:
            query: The user query to search memory for.

        Returns:
            Formatted memory context string.
        """
        # Check cache first (move to end for LRU ordering)
        if query in self._cache:
            self._cache.move_to_end(query)
            return self._cache[query]

        # Retrieve from memory services
        context = await self._retrieve_memory(query)

        # Update cache with LRU eviction
        self._cache[query] = context
        if len(self._cache) > _MAX_CACHE_SIZE:
            self._cache.popitem(last=False)

        return context

    async def _retrieve_memory(self, query: str) -> str:
        """Retrieve memory context from available memory backends.

        Tries tiered memory first, falls back to flat MemoryService.

        Args:
            query: The user query to search memory for.

        Returns:
            Formatted memory context string.
        """
        # Tiered memory (preferred)
        if self.tiered_memory:
            return await self._retrieve_from_tiered(query)

        # Flat MemoryService (fallback)
        if self.memory_service and self.memory_service.is_enabled:
            return await self._retrieve_from_flat(query)

        return ""

    async def _retrieve_from_tiered(self, query: str) -> str:
        """Retrieve memory from TieredMemoryManager.

        Args:
            query: The user query.

        Returns:
            Formatted memory context string.
        """
        assert self.tiered_memory is not None

        # Get short-term + working memory context (sync)
        context = self.tiered_memory.get_memory_context(query)

        # Search long-term memory (async)
        try:
            long_term_results = await self.tiered_memory.search_long_term(
                query, limit=3
            )
            if long_term_results:
                lt_texts = [
                    f"- {r.memory.content[:200]}" for r in long_term_results
                ]
                context += "\n\n## Long-term Memory:\n" + "\n".join(lt_texts)
        except Exception:
            logger.debug("memory_middleware.long_term_search_failed", query=query)

        return context

    async def _retrieve_from_flat(self, query: str) -> str:
        """Retrieve memory from flat MemoryService.

        Args:
            query: The user query.

        Returns:
            Formatted memory context string.
        """
        assert self.memory_service is not None

        try:
            memories = await self.memory_service.search_relevant_memories(query)
            if not memories:
                return ""

            memory_texts = []
            for mem in memories:
                memory_text = mem.get("memory", "")
                if memory_text:
                    memory_texts.append(f"- {memory_text}")

            if not memory_texts:
                return ""

            return "\n".join(
                ["## Relevant Context from Past Interactions:"] + memory_texts
            )
        except Exception:
            logger.debug("memory_middleware.flat_search_failed", query=query)
            return ""

    def clear_cache(self) -> None:
        """Clear the memory context cache."""
        self._cache.clear()
