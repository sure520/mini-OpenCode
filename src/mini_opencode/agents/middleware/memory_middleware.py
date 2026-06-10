"""Memory middleware for memory context injection and message validation.

This middleware serves three purposes using LangChain's native lifecycle hooks:
1. **abefore_agent**: Retrieves working/long-term memory context before the
   agent loop starts and stores it in ``CodingAgentState.memory_context`` via
   state update. **Short-term memory is no longer stored here** — it is carried
   by LangGraph's ``MessagesState`` (``state["messages"]``) and compressed by
   ``SummarizationMiddleware`` when token limits are reached.
2. **awrap_model_call**: On the first model call of an agent run, reads
   ``memory_context`` from the agent state and injects it into the system
   prompt. Also validates and fixes message sequences.
3. **aafter_agent**: Saves the final conversation exchange to long-term
   memory for future cross-session retrieval.

All memory operations are self-contained within this middleware. Callers
simply invoke ``agent.astream({"messages": [...]})`` without any memory-
related code.
"""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING, Any

import structlog
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from langchain.agents.middleware.types import AgentMiddleware, ModelRequest, ModelResponse

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from mini_opencode.services.memory.tiered_memory import TieredMemoryManager
    from mini_opencode.services.memory_service import MemoryService

logger = structlog.get_logger()

_MAX_MEMORY_CONTEXT_TOKENS = 3000
_RELEVANCE_THRESHOLD = 0.25


class MemoryMiddleware(AgentMiddleware):
    """Middleware for message validation, memory retrieval, and storage.

    Uses LangChain's native lifecycle hooks for a self-contained memory layer:

    - **abefore_agent**: Retrieves working/long-term memory context and stores
      it in state. Short-term memory is handled by LangGraph's MessagesState.
    - **awrap_model_call**: Validates messages and injects memory context
      from state into the system prompt (first call only).
    - **aafter_agent**: Saves the conversation to long-term memory for
      future cross-session retrieval.

    Callers do NOT need to perform any memory operations — simply call
    ``agent.astream({"messages": [...]})`` and the middleware handles
    everything automatically.
    """

    def __init__(
        self,
        tiered_memory: TieredMemoryManager | None = None,
        memory_service: MemoryService | None = None,
        max_context_tokens: int = _MAX_MEMORY_CONTEXT_TOKENS,
        relevance_threshold: float = _RELEVANCE_THRESHOLD,
    ) -> None:
        """Initialize the memory middleware.

        Args:
            tiered_memory: Tiered memory manager (preferred).
            memory_service: Flat memory service (fallback).
            max_context_tokens: Maximum length of injected memory context.
            relevance_threshold: Minimum relevance score for long-term memories.
        """
        self.tiered_memory = tiered_memory
        self.memory_service = memory_service
        self.max_context_tokens = max_context_tokens
        self.relevance_threshold = relevance_threshold

    @property
    def name(self) -> str:
        """The name of this middleware instance."""
        return "MemoryMiddleware"

    # ==================== Message Validation ====================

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

    # ==================== Model Call Interception ====================

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        """Intercept model calls: validate messages and inject pre-retrieved memory.

        On every model call:
        1. Fix invalid message sequences (tool_calls without ToolMessages).

        On the first model call of a run only:
        2. Read ``memory_context`` from agent state (set by :meth:`abefore_agent`).
        3. If the system prompt does not already contain a filled
           ``<memory_context>`` block, inject it.

        Subsequent calls skip step 2-3 because the system prompt already
        contains the injected block.

        Args:
            request: The model request containing messages and state.
            handler: The async handler to execute the model call.

        Returns:
            The model response.
        """
        # ---- Step 1: Fix invalid message sequences ----
        fixed_messages = self._validate_and_fix_messages(request.messages)
        if fixed_messages is not request.messages:
            request = request.override(messages=fixed_messages)

        # ---- Step 2: Inject pre-retrieved memory context (first call only) ----
        memory_context = self._get_state_memory_context(request)
        if memory_context and request.system_message:
            content = request.system_message.content or ""
            if not self._has_memory_context(content):
                new_prompt = self._merge_context(content, memory_context)
                request = request.override(
                    system_message=SystemMessage(content=new_prompt)
                )
                logger.debug("memory_middleware.injected_context")

        response = await handler(request)

        # ---- Step 3: Convert invalid_tool_calls to tool_calls + error ToolMessage ----
        # Mimics the normal ToolMessage lifecycle: error ToolMessages satisfy their
        # corresponding tool_call entries, allowing the graph's model_to_tools edge
        # to detect them as "artificial ToolMessages" and route back to the model node.
        if response.result:
            error_msgs, converted = self._convert_invalid_to_tool_calls(response.result)
            if converted:
                response = ModelResponse(
                    result=list(response.result) + error_msgs,
                    structured_response=response.structured_response,
                )

        return response

    @staticmethod
    def _convert_invalid_to_tool_calls(
        results: list[Any],
    ) -> tuple[list[ToolMessage], bool]:
        """Convert ``invalid_tool_calls`` entries to valid ``tool_calls``
        entries paired with error ``ToolMessage`` objects.

        Returns ``(error_ToolMessages, has_converted)``.  The caller injects
        the error ToolMessages into the ``ModelResponse.result`` so that the
        graph's ``model_to_tools`` routing edge detects them as satisfied
        "artificial" ToolMessages and loops back to the model node.
        """
        error_msgs: list[ToolMessage] = []
        converted = False
        for msg in results:
            if not isinstance(msg, AIMessage):
                continue
            invalid_calls = getattr(msg, "invalid_tool_calls", None)
            if not invalid_calls:
                continue
            for tc in list(invalid_calls):
                name = tc.get("name", "unknown")
                tc_id = tc.get("id", "")
                err = tc.get("error") or "Invalid tool call arguments"
                raw_args = str(tc.get("args", ""))
                error_msgs.append(
                    ToolMessage(
                        content=(
                            f"Error: tool call '{name}' failed — "
                            f"{err}. Args: {raw_args}"
                        ),
                        tool_call_id=tc_id,
                        name=name,
                    )
                )
                # Move into tool_calls so the graph treats it as a
                # satisfied (artificial) tool call and routes back to model.
                msg.tool_calls.append(tc)
                logger.warning(
                    "memory_middleware.invalid_tool_call_converted",
                    tool=name,
                    error=str(err)[:200],
                )
            msg.invalid_tool_calls = []
            # Mark converted ids so the TUI layer can display them differently
            converted_ids = [tc.get("id") for tc in list(invalid_calls)]
            msg.additional_kwargs["_converted_invalid_ids"] = converted_ids
            converted = True
        return error_msgs, converted

    def _get_state_memory_context(self, request: ModelRequest) -> str:
        """Extract memory_context from the request state safely.

        Args:
            request: The model request.

        Returns:
            The memory context string, or empty string.
        """
        try:
            state = request.state
            if isinstance(state, dict):
                ctx = state.get("memory_context", "")
            elif hasattr(state, "memory_context"):
                ctx = getattr(state, "memory_context", "")
            else:
                ctx = ""
            return ctx if isinstance(ctx, str) and ctx.strip() else ""
        except Exception:
            return ""

    def _has_memory_context(self, content: str) -> bool:
        """Check whether the system prompt already contains a filled memory context.

        Args:
            content: System prompt content.

        Returns:
            True if the prompt already has a non-empty ``<memory_context>`` block.
        """
        match = re.search(
            r"<memory_context>(.*?)</memory_context>",
            content,
            flags=re.DOTALL,
        )
        return match is not None and match.group(1).strip() != ""

    # ==================== Context Merging ====================

    def _merge_context(self, base_content: str, memory_context: str) -> str:
        """Merge memory context into the system prompt.

        If the base prompt already contains a ``<memory_context>`` block, it is
        replaced with the new one. Otherwise the context is appended.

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

        # Append with clear structural separation
        return f"{base_content.rstrip()}\n\n{memory_context}"

    # ==================== Lifecycle Hooks ====================

    async def abefore_agent(
        self,
        state: dict[str, Any],
        runtime: Any,
    ) -> dict[str, Any] | None:
        """Retrieve memory context before the agent loop starts.

        LangChain calls this hook once before the agent begins execution.
        We extract the user query from the last HumanMessage, perform
        memory retrieval, and return a state update with the formatted
        ``memory_context``.

        Args:
            state: The current agent state (includes ``messages``).
            runtime: The LangGraph runtime context.

        Returns:
            State update dict with ``memory_context``, or ``None``.
        """
        # Extract user query from the last HumanMessage
        query = self._extract_last_user_query(state.get("messages", []))
        if not query:
            return None

        # Retrieve and format memory context
        # Note: Short-term memory is now carried by LangGraph's MessagesState
        # (state["messages"]), no manual storage needed.
        context = await self.retrieve_memory_context(
            query,
            tiered_memory=self.tiered_memory,
            memory_service=self.memory_service,
            max_context_tokens=self.max_context_tokens,
            relevance_threshold=self.relevance_threshold,
        )

        if context:
            logger.debug("memory_middleware.before_agent_retrieved", query_len=len(query))
            return {"memory_context": context}
        return None

    async def aafter_agent(
        self,
        state: dict[str, Any],
        runtime: Any,
    ) -> dict[str, Any] | None:
        """Save conversation to long-term memory after the agent loop completes.

        LangChain calls this hook once after the agent finishes execution.
        We extract the last user-assistant exchange and persist it to
        long-term memory for future cross-session retrieval.

        Note: Short-term memory is no longer stored here — it is carried
        by LangGraph's MessagesState (state["messages"]) and compressed by
        SummarizationMiddleware when token limits are reached.

        Args:
            state: The final agent state.
            runtime: The LangGraph runtime context.

        Returns:
            ``None`` (no state updates).
        """
        messages = state.get("messages", [])

        # Find the last HumanMessage and AIMessage
        last_human = None
        last_ai = None
        for msg in reversed(messages):
            if last_ai is None and isinstance(msg, AIMessage) and not msg.tool_calls:
                last_ai = msg
            elif last_human is None and isinstance(msg, HumanMessage):
                last_human = msg
            if last_human and last_ai:
                break

        if not last_human or not last_ai:
            return None

        user_text = self._extract_text(last_human.content)
        ai_text = self._extract_text(last_ai.content)

        # Save to long-term memory only (short-term is handled by graph state)
        if self.tiered_memory:
            try:
                combined = f"User: {user_text}\nAssistant: {ai_text}"
                await self.tiered_memory.add_to_long_term(
                    content=combined,
                    metadata={},
                )
                logger.debug("memory_middleware.after_agent_saved")
            except Exception as e:
                logger.debug("memory_middleware.after_agent_save_failed", error=str(e))
            return None

        # Fallback to flat MemoryService
        if self.memory_service and self.memory_service.is_enabled:
            try:
                await self.memory_service.add_messages(
                    [last_human, last_ai],
                    metadata={},
                )
            except Exception as e:
                logger.debug("memory_middleware.after_agent_flat_failed", error=str(e))

        return None

    @staticmethod
    def _extract_last_user_query(messages: list[Any]) -> str:
        """Extract text from the last HumanMessage in the message list.

        Handles both plain text and multi-modal content blocks.

        Args:
            messages: List of LangChain messages.

        Returns:
            Extracted text, or empty string.
        """
        for msg in reversed(messages):
            if isinstance(msg, HumanMessage):
                return MemoryMiddleware._extract_text(msg.content)
        return ""

    @staticmethod
    def _extract_text(content: str | list[dict[str, Any]]) -> str:
        """Extract plain text from content that may be multi-modal blocks.

        Args:
            content: Either a string or a list of content block dicts.

        Returns:
            Plain text string.
        """
        if isinstance(content, str):
            return content
        texts: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                texts.append(str(block.get("text", "")))
        return "\n".join(texts)

    # ==================== Public: Memory Retrieval ====================

    @staticmethod
    async def retrieve_memory_context(
        query: str,
        tiered_memory: TieredMemoryManager | None = None,
        memory_service: MemoryService | None = None,
        max_context_tokens: int = _MAX_MEMORY_CONTEXT_TOKENS,
        relevance_threshold: float = _RELEVANCE_THRESHOLD,
    ) -> str:
        """Retrieve and format memory context before agent invocation.

        This is the canonical entry point for pre-agent memory retrieval.
        Callers should invoke this once before ``agent.astream()``, then pass
        the result via ``CodingAgentState.memory_context`` in the initial state.

        Retrieval order (graceful degradation):
        1. Tiered memory (short-term → working → long-term)
        2. Flat MemoryService (fallback)

        Args:
            query: The user query to search memory for.
            tiered_memory: Tiered memory manager (preferred).
            memory_service: Flat memory service (fallback).
            max_context_tokens: Maximum length of formatted context.
            relevance_threshold: Minimum relevance score for long-term memories.

        Returns:
            Formatted ``<memory_context>...</memory_context>`` string,
            or empty string if no memories found.
        """
        # Prefer tiered memory
        if tiered_memory:
            try:
                return await MemoryMiddleware._retrieve_tiered_static(
                    query, tiered_memory, max_context_tokens, relevance_threshold
                )
            except Exception as e:
                logger.warning(
                    "memory_middleware.tiered_retrieval_failed",
                    error=str(e),
                    fallback="flat_memory",
                )

        # Fallback to flat MemoryService
        if memory_service and memory_service.is_enabled:
            try:
                return await MemoryMiddleware._retrieve_flat_static(
                    query, memory_service, max_context_tokens
                )
            except Exception as e:
                logger.warning(
                    "memory_middleware.flat_retrieval_failed",
                    error=str(e),
                )

        return ""

    @staticmethod
    async def _retrieve_tiered_static(
        query: str,
        tiered_memory: TieredMemoryManager,
        max_context_tokens: int,
        relevance_threshold: float,
    ) -> str:
        """Retrieve from TieredMemoryManager (static helper).

        Short-term memory is no longer retrieved here — it is carried
        by LangGraph's MessagesState (state["messages"]). Only working
        memory and long-term memory are fetched for context injection.
        """
        working_items: list[str] = []
        try:
            for mem in tiered_memory.working.get_active()[:3]:
                content = mem.content.strip()
                if content:
                    working_items.append(f"- [{mem.task_id}] {content[:150]}")
        except Exception as e:
            logger.debug("memory_middleware.working_failed", error=str(e))

        long_term_items: list[str] = []
        try:
            results = await asyncio.wait_for(
                tiered_memory.search_long_term(query, limit=5),
                timeout=3.0,
            )
            for r in results:
                if r.relevance_score < relevance_threshold:
                    continue
                content = r.memory.content.strip()
                if not content:
                    continue

                if r.decay_factor >= 0.8:
                    indicator = ""
                elif r.decay_factor >= 0.5:
                    indicator = " [recent]"
                elif r.decay_factor >= 0.25:
                    indicator = " [aging]"
                else:
                    indicator = " [old]"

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

        return MemoryMiddleware._format_context_static(
            [], working_items, long_term_items, max_context_tokens
        )

    @staticmethod
    async def _retrieve_flat_static(
        query: str,
        memory_service: MemoryService,
        max_context_tokens: int,
    ) -> str:
        """Retrieve from flat MemoryService (static helper)."""
        try:
            memories = await asyncio.wait_for(
                memory_service.search_relevant_memories(query),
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

            return MemoryMiddleware._format_context_static(
                [], [], items, max_context_tokens
            )
        except asyncio.TimeoutError:
            logger.debug("memory_middleware.flat_timeout", query=query)
            return ""
        except Exception as e:
            logger.debug("memory_middleware.flat_failed", error=str(e))
            return ""

    @staticmethod
    def _format_context_static(
        short_term_items: list[str],
        working_items: list[str],
        long_term_items: list[str],
        max_context_tokens: int,
    ) -> str:
        """Format memory items into a structured, token-bounded context block.

        Sections are ordered by temporal relevance: active tasks →
        historical interactions.  Truncation uses estimated token counts
        (4 chars ≈ 1 token) to stay within budget.

        Args:
            short_term_items: Short-term memory bullet points.
            working_items: Working memory bullet points.
            long_term_items: Long-term memory bullet points.
            max_context_tokens: Maximum tokens for the context block.

        Returns:
            Formatted ``<memory_context>...</memory_context>`` string.
        """
        sections: list[tuple[str, list[str]]] = []
        if working_items:
            sections.append(("Active Tasks", working_items))
        if long_term_items:
            sections.append(("Relevant Past Interactions", long_term_items))

        if not sections:
            return ""

        parts: list[str] = []
        budget_chars = max_context_tokens * 4  # ~4 chars per token
        reserve = 600  # Reserve for wrapper text (~150 tokens)
        budget_chars = max(0, budget_chars - reserve)

        for title, items in sections:
            if budget_chars <= 0:
                break

            header = f"## {title}\n"
            body = "\n".join(items)
            full_section = header + body

            if len(full_section) > budget_chars:
                truncated: list[str] = []
                used = len(header)
                for item in items:
                    if used + len(item) + 1 > budget_chars:
                        room = budget_chars - used - 4
                        if room > 10:
                            truncated.append(item[:room] + "...")
                        break
                    truncated.append(item)
                    used += len(item) + 1

                if not truncated:
                    continue
                full_section = header + "\n".join(truncated)

            parts.append(full_section)
            budget_chars -= len(full_section) + 2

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
