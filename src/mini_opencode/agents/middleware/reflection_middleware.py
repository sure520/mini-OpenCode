"""Reflection middleware — trigger Reflexion after a completed task.

On ``aafter_agent``, when the task looks complete (no pending todos / the plan
is complete) and no tool calls are outstanding, this middleware runs the
:class:`ReflectionEngine` once and writes the reflection to long-term memory via
:meth:`MemoryManager.on_memory_write`. Gated by ``profile.reflection_enabled``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import structlog
from langchain_core.messages import AIMessage

from langchain.agents.middleware.types import AgentMiddleware, AgentState

from mini_opencode.agents.planning.reflection import ReflectionEngine

if TYPE_CHECKING:
    from mini_opencode.services.memory.manager import MemoryManager

logger = structlog.get_logger()


class ReflectionMiddleware(AgentMiddleware):
    """Run post-task Reflexion and persist the result to memory."""

    def __init__(
        self,
        memory_manager: "MemoryManager",
        *,
        engine: ReflectionEngine | None = None,
        enabled: bool = True,
    ) -> None:
        """Initialise the middleware.

        Args:
            memory_manager: Manager used to write the reflection.
            engine: Reflection engine (heuristic engine built if omitted).
            enabled: Whether reflection runs (from ``profile.reflection_enabled``).
        """
        self.memory_manager = memory_manager
        self.engine = engine or ReflectionEngine()
        self.enabled = enabled

    @property
    def name(self) -> str:
        return "ReflectionMiddleware"

    async def aafter_agent(
        self,
        state: AgentState[Any],
        runtime: Any,
    ) -> dict[str, Any] | None:
        """Reflect once when the task is complete.

        Args:
            state: The agent state.
            runtime: The runtime (unused).

        Returns:
            ``None`` — reflection is a side effect (memory write).
        """
        if not self.enabled:
            return None
        messages = state.get("messages", [])
        if not self._is_complete(state, messages):
            return None
        try:
            reflection = self.engine.reflect(messages, plan=None)
            await self.memory_manager.on_memory_write(
                "add",
                "memory",
                reflection.as_memory_text(),
                {"type": "reflection"},
            )
            logger.info("reflection_written")
        except Exception as exc:  # pragma: no cover - reflection must not break a turn
            logger.warning("reflection_failed", error=str(exc))
        return None

    @staticmethod
    def _is_complete(state: AgentState[Any], messages: list[Any]) -> bool:
        """Heuristic: final AI message with no outstanding tool calls / todos.

        Args:
            state: The agent state.
            messages: The conversation messages.

        Returns:
            ``True`` when the turn appears finished.
        """
        if not messages:
            return False
        last = messages[-1]
        # The turn ends on an assistant message that isn't requesting tools.
        if not isinstance(last, AIMessage) or getattr(last, "tool_calls", None):
            return False
        todos = state.get("todos") or []
        for todo in todos if isinstance(todos, (list, tuple)) else []:
            status = getattr(todo, "status", None)
            if status is None and isinstance(todo, dict):
                status = todo.get("status")
            value = getattr(status, "value", status)
            if value in ("pending", "in_progress"):
                return False
        return True
