"""Memory middleware for dynamic memory context injection.

This middleware intercepts model calls to dynamically retrieve and inject
relevant memory context into the system prompt based on the latest user query.
"""

from __future__ import annotations

import asyncio
import re
from collections import OrderedDict
from typing import TYPE_CHECKING, Any

import structlog
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from langchain.agents.middleware.types import AgentMiddleware, ModelRequest, ModelResponse

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from mini_opencode.services.memory.tiered_memory import TieredMemoryManager
    from mini_opencode.services.memory_service import MemoryService

logger = structlog.get_logger()

# Maximum number of cached memory contexts
_MAX_CACHE_SIZE = 10
_MIN_QUERY_LENGTH = 4
_MAX_MEMORY_CONTEXT_LENGTH = 2500
_CACHE_SIMILARITY_THRESHOLD = 0.85
_RELEVANCE_THRESHOLD = 0.25


class MemoryMiddleware(AgentMiddleware):
    """Middleware that dynamically retrieves and injects memory context.

    On each model call, this middleware:
    1. Extracts the latest HumanMessage from the conversation
    2. Intelligently decides whether memory injection is needed
    3. Retrieves relevant memories (short-term, working, long-term) with graceful fallback
    4. Formats and injects structured memory context into the system prompt
    5. Uses semantic-aware caching to reduce retrieval overhead

    The context is wrapped in <memory_context> tags so the model can clearly
    distinguish injected background information from system instructions.
    """

    def __init__(
        self,
        tiered_memory: TieredMemoryManager | None = None,
        memory_service: MemoryService | None = None,
        max_context_length: int = _MAX_MEMORY_CONTEXT_LENGTH,
        min_query_length: int = _MIN_QUERY_LENGTH,
        relevance_threshold: float = _RELEVANCE_THRESHOLD,
    ) -> None:
        """Initialize the memory middleware.

        Args:
            tiered_memory: Tiered memory manager (preferred).
            memory_service: Flat memory service (fallback).
            max_context_length: Maximum length of injected memory context.
            min_query_length: Minimum query length to trigger memory retrieval.
            relevance_threshold: Minimum relevance score for long-term memories.
        """
        self.tiered_memory = tiered_memory
        self.memory_service = memory_service
        self.max_context_length = max_context_length
        self.min_query_length = min_query_length
        self.relevance_threshold = relevance_threshold
        # LRU cache: maps normalized user message content -> formatted memory context
        self._cache: OrderedDict[str, str] = OrderedDict()

    @property
    def name(self) -> str:
        """The name of this middleware instance."""
        return "MemoryMiddleware"

    def _validate_and_fix_messages(
        self,
        messages: list[Any],
    ) -> list[Any]:
        """Validate and fix message sequences to prevent OpenAI 400 errors.

        When an AIMessage with tool_calls is not followed by corresponding
        ToolMessages (e.g., due to LangGraph Studio state updates inserting
        HumanMessages during tool execution), this method removes the
        interrupting messages to restore a valid sequence.

        Args:
            messages: The current message list.

        Returns:
            Fixed message list.
        """
        if not messages:
            return messages

        fixed = list(messages)

        # Find the last AIMessage with tool_calls
        for i in range(len(fixed) - 1, -1, -1):
            msg = fixed[i]
            if isinstance(msg, AIMessage) and msg.tool_calls:
                tool_call_ids = {tc['id'] for tc in msg.tool_calls}

                # Collect ToolMessages after this AIMessage
                found_ids = set()
                tool_msg_count = 0
                for j in range(i + 1, len(fixed)):
                    if isinstance(fixed[j], ToolMessage):
                        found_ids.add(fixed[j].tool_call_id)
                        tool_msg_count += 1

                missing_ids = tool_call_ids - found_ids
                if missing_ids:
                    # Invalid sequence: tool_calls without all corresponding ToolMessages
                    logger.warning(
                        'memory_middleware.fixing_invalid_sequence',
                        missing_tool_calls=len(missing_ids),
                        total_tool_calls=len(tool_call_ids),
                        tool_messages_found=tool_msg_count,
                        message_index=i,
                    )

                    # Remove interrupting messages after the AIMessage
                    # (typically duplicate HumanMessages inserted during Studio updates)
                    j = i + 1
                    while j < len(fixed):
                        if isinstance(fixed[j], ToolMessage):
                            j += 1
                            continue
                        # Remove non-ToolMessage that interrupts the sequence
                        removed = fixed.pop(j)
                        logger.warning(
                            'memory_middleware.removed_interrupting_message',
                            message_type=type(removed).__name__,
                            message_index=j,
                        )
                        # Continue checking; don't increment j since we removed current

                    # After removing interrupting messages, recheck if tool calls are still pending
                    recheck_found_ids = set()
                    for j in range(i + 1, len(fixed)):
                        if isinstance(fixed[j], ToolMessage):
                            recheck_found_ids.add(fixed[j].tool_call_id)
                    still_missing = tool_call_ids - recheck_found_ids
                    if still_missing:
                        # Cannot resolve: clear tool_calls on the AIMessage to prevent
                        # LLM 400 errors. The agent will re-reason in the next turn.
                        logger.warning(
                            'memory_middleware.clearing_tool_calls',
                            pending_count=len(still_missing),
                        )
                        fixed[i].tool_calls = []

                break  # Only check the last AIMessage with tool_calls

        return fixed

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
        # Fix invalid message sequences before calling the model
        fixed_messages = self._validate_and_fix_messages(request.messages)
        if fixed_messages is not request.messages:
            request = request.override(messages=fixed_messages)

        # Extract the latest user message for memory retrieval
        user_messages = [m for m in request.messages if isinstance(m, HumanMessage)]
        if not user_messages:
            return await handler(request)

        latest_query = user_messages[-1].content
        if not latest_query or not isinstance(latest_query, str):
            return await handler(request)

        # Decide whether to inject memory based on query characteristics
        if not self._should_inject(latest_query):
            return await handler(request)

        # Retrieve memory context (with caching for tool-call loops)
        memory_context = await self._get_cached_memory(latest_query)

        # Inject memory context into system prompt with natural transition
        if memory_context:
            base_content = (
                request.system_message.content
                if request.system_message
                else ""
            )
            new_prompt = self._merge_context(base_content, memory_context)
            request = request.override(
                system_message=SystemMessage(content=new_prompt)
            )

        return await handler(request)

    # ==================== Injection Decision ====================

    def _should_inject(self, query: str) -> bool:
        """Determine whether memory injection is appropriate.

        Skips injection for very short queries (e.g., "ok", "thanks") that are
        unlikely to benefit from historical context.

        Args:
            query: The latest user query.

        Returns:
            True if memory should be injected.
        """
        stripped = query.strip()
        if len(stripped) < self.min_query_length:
            logger.debug("memory_middleware.skip_short_query", query=stripped)
            return False
        return True

    # ==================== Context Merging ====================

    def _merge_context(self, base_content: str, memory_context: str) -> str:
        """Merge memory context into the system prompt naturally.

        If the base prompt already contains a <memory_context> block, it is
        replaced with the new one to avoid duplication and stale context.

        Args:
            base_content: Original system prompt content.
            memory_context: Formatted memory context to inject.

        Returns:
            Merged system prompt.
        """
        if not base_content:
            return memory_context

        # Replace existing memory context block if present
        if "<memory_context>" in base_content and "</memory_context>" in base_content:
            return re.sub(
                r"<memory_context>.*?</memory_context>",
                memory_context,
                base_content,
                flags=re.DOTALL,
            )

        # Natural transition: append with clear structural separation
        return f"{base_content.rstrip()}\n\n{memory_context}"

    # ==================== Caching ====================

    def _normalize_query(self, query: str) -> str:
        """Normalize query for cache key generation.

        Lowercases, strips extra whitespace, and removes trailing punctuation.

        Args:
            query: Raw user query.

        Returns:
            Normalized query string.
        """
        normalized = query.lower().strip()
        normalized = normalized.rstrip(".,;:!?")
        normalized = " ".join(normalized.split())
        return normalized

    def _query_similarity(self, q1: str, q2: str) -> float:
        """Calculate Jaccard similarity between two queries.

        Args:
            q1: First normalized query.
            q2: Second normalized query.

        Returns:
            Similarity score in [0.0, 1.0].
        """
        words1 = set(q1.split())
        words2 = set(q2.split())
        if not words1 or not words2:
            return 0.0
        intersection = words1 & words2
        union = words1 | words2
        return len(intersection) / len(union)

    async def _get_cached_memory(self, query: str) -> str:
        """Get memory context with LRU and semantic-aware caching.

        First attempts an exact match on the normalized query, then falls back
        to Jaccard similarity for near-miss queries.

        Args:
            query: The user query to search memory for.

        Returns:
            Formatted memory context string.
        """
        normalized = self._normalize_query(query)

        # 1. Exact match
        if normalized in self._cache:
            self._cache.move_to_end(normalized)
            logger.debug("memory_middleware.cache_hit_exact", query=normalized)
            return self._cache[normalized]

        # 2. Semantic similarity match
        for cached_query in list(self._cache.keys()):
            similarity = self._query_similarity(normalized, cached_query)
            if similarity >= _CACHE_SIMILARITY_THRESHOLD:
                self._cache.move_to_end(cached_query)
                logger.debug(
                    "memory_middleware.cache_hit_similar",
                    query=normalized,
                    cached=cached_query,
                    similarity=round(similarity, 2),
                )
                return self._cache[cached_query]

        # 3. Cache miss: retrieve from memory backends
        context = await self._retrieve_memory(query)

        # Update cache with LRU eviction
        self._cache[normalized] = context
        if len(self._cache) > _MAX_CACHE_SIZE:
            self._cache.popitem(last=False)

        return context

    # ==================== Memory Retrieval ====================

    async def _retrieve_memory(self, query: str) -> str:
        """Retrieve memory context from available backends with graceful degradation.

        Tries tiered memory first; if it fails and flat MemoryService is
        available, falls back to it.

        Args:
            query: The user query to search memory for.

        Returns:
            Formatted memory context string.
        """
        if self.tiered_memory:
            try:
                return await self._retrieve_from_tiered(query)
            except Exception as e:
                logger.warning(
                    "memory_middleware.tiered_retrieval_failed",
                    error=str(e),
                    fallback="flat_memory",
                )

        if self.memory_service and self.memory_service.is_enabled:
            try:
                return await self._retrieve_from_flat(query)
            except Exception as e:
                logger.warning(
                    "memory_middleware.flat_retrieval_failed",
                    error=str(e),
                )

        return ""

    async def _retrieve_from_tiered(self, query: str) -> str:
        """Retrieve memory from TieredMemoryManager with structured formatting.

        Retrieval is staged so that local memory layers (short-term, working)
        are always returned even if long-term search fails or times out.

        Args:
            query: The user query.

        Returns:
            Formatted memory context string.
        """
        assert self.tiered_memory is not None

        # ---- Stage 1: Short-term memory (local, synchronous) ----
        short_term_items: list[str] = []
        try:
            for mem in self.tiered_memory.short_term.get_recent(5):
                content = mem.content.strip()
                if content:
                    short_term_items.append(f"- {content[:200]}")
        except Exception as e:
            logger.debug("memory_middleware.short_term_failed", error=str(e))

        # ---- Stage 2: Working memory (local, synchronous) ----
        working_items: list[str] = []
        try:
            for mem in self.tiered_memory.working.get_active()[:3]:
                content = mem.content.strip()
                if content:
                    working_items.append(f"- [{mem.task_id}] {content[:150]}")
        except Exception as e:
            logger.debug("memory_middleware.working_failed", error=str(e))

        # ---- Stage 3: Long-term memory (async, may timeout) ----
        long_term_items: list[str] = []
        try:
            results = await asyncio.wait_for(
                self.tiered_memory.search_long_term(query, limit=5),
                timeout=3.0,
            )
            for r in results:
                if r.relevance_score < self.relevance_threshold:
                    continue
                content = r.memory.content.strip()
                if not content:
                    continue

                # Freshness indicator based on decay
                if r.decay_factor >= 0.8:
                    indicator = ""
                elif r.decay_factor >= 0.5:
                    indicator = " [recent]"
                elif r.decay_factor >= 0.25:
                    indicator = " [aging]"
                else:
                    indicator = " [old]"

                # Category hint for high-importance items
                category_hint = ""
                if r.memory.importance_score >= 0.6:
                    category_hint = f" [{r.memory.category.value}]"

                long_term_items.append(
                    f"- {content[:180]}{indicator}{category_hint}"
                )
        except asyncio.TimeoutError:
            logger.debug("memory_middleware.long_term_timeout", query=query)
        except Exception as e:
            logger.debug("memory_middleware.long_term_failed", error=str(e))

        return self._format_context(short_term_items, working_items, long_term_items)

    async def _retrieve_from_flat(self, query: str) -> str:
        """Retrieve memory from flat MemoryService with structured formatting.

        Args:
            query: The user query.

        Returns:
            Formatted memory context string.
        """
        assert self.memory_service is not None

        try:
            memories = await asyncio.wait_for(
                self.memory_service.search_relevant_memories(query),
                timeout=3.0,
            )
            if not memories:
                return ""

            items: list[str] = []
            for mem in memories:
                text = mem.get("memory", "").strip()
                if not text:
                    continue

                meta = mem.get("metadata", {})
                category = meta.get("category", "")
                importance = meta.get("importance", 0.3)
                hint = ""
                if category and float(importance) >= 0.6:
                    hint = f" [{category}]"

                items.append(f"- {text[:200]}{hint}")

            if not items:
                return ""

            return self._format_context([], [], items)
        except asyncio.TimeoutError:
            logger.debug("memory_middleware.flat_timeout", query=query)
            return ""
        except Exception as e:
            logger.debug("memory_middleware.flat_failed", error=str(e))
            return ""

    # ==================== Formatting ====================

    def _format_context(
        self,
        short_term_items: list[str],
        working_items: list[str],
        long_term_items: list[str],
    ) -> str:
        """Format memory items into a structured, length-bounded context block.

        Sections are ordered by temporal relevance: recent session -> active
        tasks -> historical interactions. Each section is truncated to respect
        the overall length budget.

        Args:
            short_term_items: Short-term memory bullet points.
            working_items: Working memory bullet points.
            long_term_items: Long-term memory bullet points.

        Returns:
            Formatted memory context string, or empty if no items.
        """
        sections: list[tuple[str, list[str]]] = []
        if short_term_items:
            sections.append(("Recent Session Context", short_term_items))
        if working_items:
            sections.append(("Active Tasks", working_items))
        if long_term_items:
            sections.append(("Relevant Past Interactions", long_term_items))

        if not sections:
            return ""

        # Build with per-section length budgeting
        parts: list[str] = []
        budget = self.max_context_length - 200  # Reserve for wrapper text

        for title, items in sections:
            if budget <= 0:
                break

            header = f"## {title}\n"
            body = "\n".join(items)
            full_section = header + body

            if len(full_section) > budget:
                # Truncate items to fit within budget
                truncated: list[str] = []
                used = len(header)
                for item in items:
                    if used + len(item) + 1 > budget:
                        room = budget - used - 4
                        if room > 10:
                            truncated.append(item[:room] + "...")
                        break
                    truncated.append(item)
                    used += len(item) + 1

                if not truncated:
                    continue
                full_section = header + "\n".join(truncated)

            parts.append(full_section)
            budget -= len(full_section) + 2  # Account for \n\n separator

        if not parts:
            return ""

        body = "\n\n".join(parts)

        return (
            "<memory_context>\n"
            "The following information is retrieved from past interactions "
            "to help you assist the user. Use it as reference when relevant, "
            "but prioritize the user's current request.\n\n"
            f"{body}\n"
            "</memory_context>"
        )

    def clear_cache(self) -> None:
        """Clear the memory context cache."""
        self._cache.clear()
