"""Memory middleware — thin delegation layer to MemoryManager and ContextCompressor.

This middleware serves as the integration point between LangGraph's agent
lifecycle hooks and the new memory architecture. All business logic lives in
MemoryManager (provider orchestration) and ContextCompressor (context window
management).

Hooks:
- abefore_agent: Prefetch memory + check if compression needed
- awrap_model_call: Validate messages + inject memory context into system prompt
- aafter_agent: Sync turn to all providers

This is intentionally slim (~150 lines) — complexity belongs in the modules.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, NotRequired

import structlog
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from langchain.agents.middleware.types import (
    AgentMiddleware,
    AgentState,
    ModelRequest,
    ModelResponse,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from mini_opencode.services.memory.compressor import ContextCompressor
    from mini_opencode.services.memory.manager import MemoryManager
    from mini_opencode.services.session_manager import SessionManager

logger = structlog.get_logger()


class MemoryState(AgentState):
    """State fields contributed by MemoryMiddleware via `state_schema`."""

    memory_context: NotRequired[str]


class MemoryMiddleware(AgentMiddleware):
    """Thin delegation layer — all logic handled by MemoryManager and ContextCompressor.

    Lifecycle:
    - abefore_agent: prefetch memory context from all providers
    - awrap_model_call: validate messages + inject memory context (first call only)
    - aafter_agent: sync turn to all providers for persistence
    """

    state_schema = MemoryState

    def __init__(
        self,
        memory_manager: MemoryManager,
        compressor: ContextCompressor | None = None,
        session_manager: SessionManager | None = None,
        pipeline: Any | None = None,
    ) -> None:
        self.memory_manager = memory_manager
        self.compressor = compressor
        self.session_manager = session_manager
        self.pipeline = pipeline
        self._turn_count: int = 0
        self._last_pipeline_stats: dict[str, Any] = {}

    @property
    def name(self) -> str:
        return "MemoryMiddleware"

    # ==================== Lifecycle Hooks ====================

    async def abefore_agent(
        self,
        state: dict[str, Any],
        runtime: Any,
    ) -> dict[str, Any] | None:
        """Prefetch memory context and check compression.

        Steps:
        1. Extract user query from last HumanMessage
        2. Notify providers of turn start
        3. Check if compression is needed → compress if so
        4. Prefetch from all providers → build context block
        """
        messages = state.get("messages", [])
        query = self._extract_last_user_query(messages)
        if not query:
            return None

        self._turn_count += 1

        # Notify turn start
        await self.memory_manager.on_turn_start(
            self._turn_count, query
        )

        # Preferred path: run the staged context pipeline (Phase 2).
        if self.pipeline is not None and messages:
            return await self._run_pipeline(messages, query)

        # Check compression
        if self.compressor and messages:
            prompt_tokens = self.compressor._estimate_messages_tokens(messages)
            if self.compressor.should_compress(prompt_tokens):
                logger.info("memory_middleware.compressing_context", tokens=prompt_tokens)
                # Archive complete messages before compression (mainstream approach)
                if self.session_manager:
                    await self.session_manager.archive_before_compression(messages)
                # Notify providers before compression
                await self.memory_manager.on_pre_compress(
                    [self._msg_to_dict(m) for m in messages]
                )
                # Execute compression
                compressed = await self.compressor.compress(messages)
                # Return compressed messages as state update (destructive replacement)
                return {
                    "messages": compressed,
                    "memory_context": await self._build_context(query),
                }

        # Normal path: just prefetch
        context = await self._build_context(query)
        if context:
            return {"memory_context": context}
        return None

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        """Validate messages and inject memory context.

        Steps:
        1. Fix invalid message sequences (tool_calls without ToolMessages)
        2. Inject memory context into system prompt (first call only)
        3. Handle invalid_tool_calls conversion
        """
        # Step 1: Fix invalid message sequences
        fixed_messages = self._validate_and_fix_messages(request.messages)
        if fixed_messages is not request.messages:
            request = request.override(messages=fixed_messages)

        # Step 2: Inject memory context from state (first call only)
        memory_context = self._get_state_memory_context(request)
        if memory_context and request.system_message:
            content = request.system_message.content or ""
            if not self._has_memory_context(content):
                # Also inject MemoryManager's system prompt block
                system_block = self.memory_manager.build_system_prompt()
                full_context = memory_context
                if system_block:
                    full_context = f"{system_block}\n\n{memory_context}"

                new_prompt = self._merge_context(content, full_context)
                request = request.override(
                    system_message=SystemMessage(content=new_prompt)
                )

        response = await handler(request)

        # Step 3: Convert invalid_tool_calls
        if response.result:
            error_msgs, converted = self._convert_invalid_to_tool_calls(response.result)
            if converted:
                response = ModelResponse(
                    result=list(response.result) + error_msgs,
                    structured_response=response.structured_response,
                )

        return response

    async def aafter_agent(
        self,
        state: dict[str, Any],
        runtime: Any,
    ) -> dict[str, Any] | None:
        """Sync turn to all providers for persistence.

        Extracts last user-assistant exchange and delegates to MemoryManager.
        """
        messages = state.get("messages", [])

        # Find last user/assistant pair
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

        # Delegate sync to all providers
        await self.memory_manager.sync_all(user_text, ai_text)

        return None

    # ==================== Incremental Hooks (P2 T2.1) ====================

    async def on_context_overflow(self, token_count: int, limit: int) -> None:
        """Log an early-warning breadcrumb when the context window nears its limit.

        Compression itself is driven by the staged pipeline / compressor in
        ``abefore_agent``; this incremental hook surfaces the pressure signal
        for observability and lets future providers pre-flush on overflow.
        """
        logger.warning(
            "memory_middleware.context_overflow",
            token_count=token_count,
            limit=limit,
        )

    # ==================== Private Helpers ====================

    async def _run_pipeline(self, messages: list[Any], query: str) -> dict[str, Any] | None:
        """Run the staged context pipeline and build the state update.

        Compressed messages are only written back when the pipeline actually
        compressed (over budget); otherwise only the memory context (if any) is
        returned, so normal turns never rewrite the checkpoint history.

        Args:
            messages: Current conversation messages.
            query: The latest user query.

        Returns:
            A state update dict, or ``None`` when there is nothing to change.
        """
        from mini_opencode.services.context_pipeline import PipelineContext

        ctx = PipelineContext(messages=list(messages), query=query)
        ctx = await self.pipeline.run(ctx)
        self._last_pipeline_stats = ctx.stats
        if ctx.compressed:
            logger.info(
                "memory_middleware.pipeline_compressed",
                saved_pct=ctx.stats.get("total_saved_pct"),
                saved_tokens=ctx.stats.get("total_saved_tokens"),
            )
        update: dict[str, Any] = {}
        if ctx.compressed:
            update["messages"] = ctx.messages
        if ctx.memory_context:
            update["memory_context"] = ctx.memory_context
        return update or None

    async def _build_context(self, query: str) -> str:
        """Prefetch from all providers and wrap in context block."""
        from mini_opencode.services.memory.manager import build_memory_context_block

        raw = await self.memory_manager.prefetch_all(query)
        return build_memory_context_block(raw)

    def _extract_last_user_query(self, messages: list[Any]) -> str:
        """Extract the last human message text."""
        for msg in reversed(messages):
            if isinstance(msg, HumanMessage):
                return self._extract_text(msg.content)
        return ""

    @staticmethod
    def _extract_text(content: Any) -> str:
        """Extract text from message content (handles multimodal)."""
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict) and "text" in item:
                    parts.append(item["text"])
            return "\n".join(parts)
        return str(content) if content else ""

    @staticmethod
    def _msg_to_dict(msg: Any) -> dict[str, Any]:
        """Convert BaseMessage to dict for provider hooks."""
        return {
            "role": getattr(msg, "type", "unknown"),
            "content": msg.content if hasattr(msg, "content") else str(msg),
        }

    def _get_state_memory_context(self, request: ModelRequest) -> str:
        """Extract memory_context from the request state."""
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

    @staticmethod
    def _has_memory_context(content: str) -> bool:
        """Check if system prompt already has a filled memory context block."""
        match = re.search(
            r"<memory[-_]context>(.*?)</memory[-_]context>",
            content,
            flags=re.DOTALL,
        )
        return match is not None and match.group(1).strip() != ""

    @staticmethod
    def _merge_context(base_content: str, memory_context: str) -> str:
        """Merge memory context into system prompt."""
        if not base_content:
            return memory_context

        # Replace existing block if present
        if re.search(r"<memory[-_]context>", base_content):
            return re.sub(
                r"<memory[-_]context>.*?</memory[-_]context>",
                memory_context,
                base_content,
                flags=re.DOTALL,
            )

        return f"{base_content.rstrip()}\n\n{memory_context}"

    def _validate_and_fix_messages(self, messages: list[Any]) -> list[Any]:
        """Fix invalid message sequences to prevent OpenAI 400 errors."""
        if not messages:
            return messages

        fixed = list(messages)

        for i in range(len(fixed) - 1, -1, -1):
            msg = fixed[i]
            if isinstance(msg, AIMessage) and msg.tool_calls:
                tool_call_ids = {tc["id"] for tc in msg.tool_calls}

                found_ids = set()
                for j in range(i + 1, len(fixed)):
                    if isinstance(fixed[j], ToolMessage):
                        found_ids.add(fixed[j].tool_call_id)

                missing_ids = tool_call_ids - found_ids
                if missing_ids:
                    logger.warning(
                        "memory_middleware.fixing_invalid_sequence",
                        missing=len(missing_ids),
                    )
                    # Remove non-ToolMessages interrupting the sequence
                    j = i + 1
                    while j < len(fixed):
                        if isinstance(fixed[j], ToolMessage):
                            j += 1
                            continue
                        fixed.pop(j)

                    # Recheck
                    recheck_found = set()
                    for j in range(i + 1, len(fixed)):
                        if isinstance(fixed[j], ToolMessage):
                            recheck_found.add(fixed[j].tool_call_id)
                    still_missing = tool_call_ids - recheck_found
                    if still_missing:
                        fixed[i].tool_calls = []

                break

        return fixed

    @staticmethod
    def _convert_invalid_to_tool_calls(
        results: list[Any],
    ) -> tuple[list[ToolMessage], bool]:
        """Convert invalid_tool_calls to valid tool_calls + error ToolMessages."""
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
                        content=f"Error: tool call '{name}' failed — {err}. Args: {raw_args}",
                        tool_call_id=tc_id,
                        name=name,
                    )
                )
                msg.tool_calls.append(tc)
            msg.invalid_tool_calls = []
            converted_ids = [tc.get("id") for tc in list(invalid_calls)]
            msg.additional_kwargs["_converted_invalid_ids"] = converted_ids
            converted = True
        return error_msgs, converted
