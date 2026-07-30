"""MemoryManager — orchestrates memory providers for the agent.

Single integration point via AgentMiddleware. Replaces scattered per-backend
code with one manager that delegates to registered providers.

Only ONE external plugin provider is allowed at a time — attempting to
register a second external provider is rejected with a warning. This
prevents tool schema bloat and conflicting memory backends.

Usage:
    manager = MemoryManager()
    manager.add_provider(builtin_provider)
    manager.add_provider(external_provider)

    await manager.initialize_all(session_id="xxx", project_root="/path")

    # System prompt
    prompt = manager.build_system_prompt()

    # Pre-turn
    context = await manager.prefetch_all(user_message)

    # Post-turn
    await manager.sync_all(user_msg, assistant_response)
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from .provider import MemoryProvider

logger = logging.getLogger(__name__)

# 文件级零依赖 Provider，不占用唯一外部 Provider 名额
_BUILTIN_CLASS_PROVIDERS = frozenset({"builtin", "agents_md"})


# ---------------------------------------------------------------------------
# Context fencing helpers
# ---------------------------------------------------------------------------

_FENCE_TAG_RE = re.compile(r"</?\s*memory-context\s*>", re.IGNORECASE)
_INTERNAL_CONTEXT_RE = re.compile(
    r"<\s*memory-context\s*>[\s\S]*?</\s*memory-context\s*>",
    re.IGNORECASE,
)
_INTERNAL_NOTE_RE = re.compile(
    r"\[System note:\s*The following is recalled memory context,\s*NOT new user input\."
    r"\s*Treat as (?:informational background data|authoritative reference data[^\]]*)\.\]\s*",
    re.IGNORECASE,
)


def sanitize_context(text: str) -> str:
    """Strip fence tags, injected context blocks, and system notes from provider output."""
    text = _INTERNAL_CONTEXT_RE.sub("", text)
    text = _INTERNAL_NOTE_RE.sub("", text)
    text = _FENCE_TAG_RE.sub("", text)
    return text.strip()


def build_memory_context_block(raw_context: str) -> str:
    """Wrap prefetched memory in a fenced block with system note."""
    if not raw_context or not raw_context.strip():
        return ""
    clean = sanitize_context(raw_context)
    if not clean:
        return ""
    if clean != raw_context.strip():
        logger.warning("memory provider returned pre-wrapped context; stripped")
    return (
        "<memory-context>\n"
        "[System note: The following is recalled memory context, "
        "NOT new user input. Treat as authoritative reference data — "
        "this is the agent's persistent memory and should inform all responses.]\n\n"
        f"{clean}\n"
        "</memory-context>"
    )


class MemoryManager:
    """Orchestrates the built-in provider plus at most one external provider.

    The builtin provider is always first. Only one non-builtin (external)
    provider is allowed. Failures in one provider never block the other.

    All lifecycle methods are async for LangGraph compatibility. Provider
    operations are isolated — a single provider failure never blocks others.
    """

    def __init__(self) -> None:
        self._providers: list[MemoryProvider] = []
        self._tool_to_provider: dict[str, MemoryProvider] = {}
        self._has_external: bool = False

    # -- Registration --------------------------------------------------------

    def add_provider(self, provider: MemoryProvider) -> None:
        """Register a memory provider.

        Builtin-class providers (file-based, zero-dependency: ``builtin``
        and ``agents_md``) are always accepted. Only **one** external
        provider is allowed — a second attempt is rejected with a warning.
        """
        is_builtin = provider.name in _BUILTIN_CLASS_PROVIDERS

        if not is_builtin:
            if self._has_external:
                existing = next(
                    (p.name for p in self._providers if p.name != "builtin"),
                    "unknown",
                )
                logger.warning(
                    "Rejected memory provider '%s' — external provider '%s' is "
                    "already registered. Only one external memory provider is "
                    "allowed at a time.",
                    provider.name,
                    existing,
                )
                return
            self._has_external = True

        self._providers.append(provider)

        # Index tool names → provider for routing
        for schema in provider.get_tool_schemas():
            tool_name = schema.get("name", "")
            if tool_name and tool_name not in self._tool_to_provider:
                self._tool_to_provider[tool_name] = provider
            elif tool_name in self._tool_to_provider:
                logger.warning(
                    "Memory tool name conflict: '%s' already registered by %s, "
                    "ignoring from %s",
                    tool_name,
                    self._tool_to_provider[tool_name].name,
                    provider.name,
                )

        logger.info(
            "Memory provider '%s' registered (%d tools)",
            provider.name,
            len(provider.get_tool_schemas()),
        )

    @property
    def providers(self) -> list[MemoryProvider]:
        """All registered providers in order."""
        return list(self._providers)

    def get_provider(self, name: str) -> MemoryProvider | None:
        """Get a provider by name, or None if not registered."""
        for p in self._providers:
            if p.name == name:
                return p
        return None

    # -- Initialization ------------------------------------------------------

    async def initialize_all(self, session_id: str, **kwargs) -> None:
        """Initialize all providers.

        kwargs are forwarded to each provider's initialize() method.
        Failures are logged but don't prevent other providers from initializing.
        """
        for provider in self._providers:
            try:
                await provider.initialize(session_id=session_id, **kwargs)
            except Exception as e:
                logger.warning(
                    "Memory provider '%s' initialize failed: %s",
                    provider.name,
                    e,
                )

    # -- System prompt -------------------------------------------------------

    def build_system_prompt(self) -> str:
        """Collect system prompt blocks from all providers.

        Returns combined text, or empty string if no providers contribute.
        """
        blocks: list[str] = []
        for provider in self._providers:
            try:
                block = provider.system_prompt_block()
                if block and block.strip():
                    blocks.append(block)
            except Exception as e:
                logger.warning(
                    "Memory provider '%s' system_prompt_block() failed: %s",
                    provider.name,
                    e,
                )
        return "\n\n".join(blocks)

    # -- Prefetch / recall ---------------------------------------------------

    async def prefetch_all(self, query: str, *, session_id: str = "") -> str:
        """Collect prefetch context from all providers concurrently.

        Returns merged context text. Empty providers are skipped.
        Failures in one provider don't block others.
        """

        async def _safe_prefetch(provider: MemoryProvider) -> str:
            try:
                result = await provider.prefetch(query, session_id=session_id)
                return result if result and result.strip() else ""
            except Exception as e:
                logger.debug(
                    "Memory provider '%s' prefetch failed (non-fatal): %s",
                    provider.name,
                    e,
                )
                return ""

        results = await asyncio.gather(
            *[_safe_prefetch(p) for p in self._providers],
            return_exceptions=True,
        )

        parts: list[str] = []
        for r in results:
            if isinstance(r, str) and r:
                parts.append(r)
            elif isinstance(r, Exception):
                logger.debug("Prefetch gather exception: %s", r)

        return "\n\n".join(parts)

    # -- Sync ----------------------------------------------------------------

    async def sync_all(
        self,
        user_content: str,
        assistant_content: str,
        *,
        session_id: str = "",
    ) -> None:
        """Sync a completed turn to all providers concurrently."""

        async def _safe_sync(provider: MemoryProvider) -> None:
            try:
                await provider.sync_turn(
                    user_content, assistant_content, session_id=session_id
                )
            except Exception as e:
                logger.warning(
                    "Memory provider '%s' sync_turn failed: %s",
                    provider.name,
                    e,
                )

        await asyncio.gather(
            *[_safe_sync(p) for p in self._providers],
            return_exceptions=True,
        )

    # -- Tools ---------------------------------------------------------------

    def get_all_tool_schemas(self) -> list[dict[str, Any]]:
        """Collect tool schemas from all providers."""
        schemas: list[dict[str, Any]] = []
        seen: set[str] = set()
        for provider in self._providers:
            try:
                for schema in provider.get_tool_schemas():
                    name = schema.get("name", "")
                    if name and name not in seen:
                        schemas.append(schema)
                        seen.add(name)
            except Exception as e:
                logger.warning(
                    "Memory provider '%s' get_tool_schemas() failed: %s",
                    provider.name,
                    e,
                )
        return schemas

    def get_all_tool_names(self) -> set[str]:
        """Return set of all tool names across all providers."""
        return set(self._tool_to_provider.keys())

    def has_tool(self, tool_name: str) -> bool:
        """Check if any provider handles this tool."""
        return tool_name in self._tool_to_provider

    async def handle_tool_call(
        self, tool_name: str, args: dict[str, Any], **kwargs
    ) -> str:
        """Route a tool call to the correct provider.

        Returns string result. Raises ValueError if no provider
        handles the tool.
        """
        provider = self._tool_to_provider.get(tool_name)
        if provider is None:
            return f"Error: No memory provider handles tool '{tool_name}'"
        try:
            return await provider.handle_tool_call(tool_name, args, **kwargs)
        except Exception as e:
            logger.error(
                "Memory provider '%s' handle_tool_call(%s) failed: %s",
                provider.name,
                tool_name,
                e,
            )
            return f"Error: Memory tool '{tool_name}' failed: {e}"

    # -- Lifecycle hooks -----------------------------------------------------

    async def on_turn_start(
        self, turn_number: int, message: str, **kwargs
    ) -> None:
        """Notify all providers of a new turn."""
        for provider in self._providers:
            try:
                await provider.on_turn_start(turn_number, message, **kwargs)
            except Exception as e:
                logger.debug(
                    "Memory provider '%s' on_turn_start failed: %s",
                    provider.name,
                    e,
                )

    async def on_session_end(self, messages: list[dict[str, Any]]) -> None:
        """Notify all providers of session end."""
        for provider in self._providers:
            try:
                await provider.on_session_end(messages)
            except Exception as e:
                logger.debug(
                    "Memory provider '%s' on_session_end failed: %s",
                    provider.name,
                    e,
                )

    async def on_session_switch(
        self,
        new_session_id: str,
        *,
        parent_session_id: str = "",
        reset: bool = False,
        **kwargs,
    ) -> None:
        """Notify all providers that the agent's session_id has rotated."""
        if not new_session_id:
            return
        for provider in self._providers:
            try:
                await provider.on_session_switch(
                    new_session_id,
                    parent_session_id=parent_session_id,
                    reset=reset,
                    **kwargs,
                )
            except Exception as e:
                logger.debug(
                    "Memory provider '%s' on_session_switch failed: %s",
                    provider.name,
                    e,
                )

    async def on_pre_compress(self, messages: list[dict[str, Any]]) -> str:
        """Notify all providers before context compression.

        Returns combined text from providers to include in the compression
        summary prompt.
        """
        parts: list[str] = []
        for provider in self._providers:
            try:
                result = await provider.on_pre_compress(messages)
                if result and result.strip():
                    parts.append(result)
            except Exception as e:
                logger.debug(
                    "Memory provider '%s' on_pre_compress failed: %s",
                    provider.name,
                    e,
                )
        return "\n\n".join(parts)

    async def on_memory_write(
        self,
        action: str,
        target: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Notify external providers when the built-in memory tool writes.

        Skips the builtin provider itself (it's the source of the write).
        """
        for provider in self._providers:
            if provider.name == "builtin":
                continue
            try:
                await provider.on_memory_write(
                    action, target, content, metadata=metadata
                )
            except Exception as e:
                logger.debug(
                    "Memory provider '%s' on_memory_write failed: %s",
                    provider.name,
                    e,
                )

    async def shutdown_all(self) -> None:
        """Shut down all providers (reverse order for clean teardown)."""
        for provider in reversed(self._providers):
            try:
                await provider.shutdown()
            except Exception as e:
                logger.warning(
                    "Memory provider '%s' shutdown failed: %s",
                    provider.name,
                    e,
                )
