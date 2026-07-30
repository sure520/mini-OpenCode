"""Message validation for preventing LLM API 400 errors.

When a conversation is cancelled mid-execution (after the LLM made tool_calls
but before tool results were received), the message list may contain AIMessages
with ``tool_calls`` but no corresponding ``ToolMessage`` responses.  The LLM
API requires every ``tool_call_id`` to have a matching ``ToolMessage``, so this
module provides both a shared function and a middleware wrapper that add
placeholder ToolMessages for any missing tool responses.

Users:
- ``MessageValidationMiddleware`` — agent middleware stack (per model call)
- ``subagents_workflow.py`` — supervisor_node and subagent agent_node
- ``agent_controller.py`` — checkpoint sanitization before new turns
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import structlog
from langchain_core.messages import AIMessage, ToolMessage

from langchain.agents.middleware.types import AgentMiddleware, ModelRequest, ModelResponse

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

logger = structlog.get_logger()


def fix_incomplete_tool_calls(messages: list[Any]) -> list[Any]:
    """Add placeholder ToolMessages for any missing tool_call responses.

    Scans the message list for AIMessages with ``tool_calls`` that do not
    have corresponding ``ToolMessage`` responses.  For any missing
    ToolMessages, inserts a placeholder with content indicating the tool
    call was cancelled.

    This prevents the LLM API 400 error::

        An assistant message with 'tool_calls' must be followed by
        tool messages responding to each 'tool_call_id'

    Args:
        messages: The message list to fix.

    Returns:
        Fixed message list with placeholder ToolMessages inserted,
        or the original list if no fix was needed.
    """
    if not messages:
        return messages

    # Find all tool_call_ids and track which have ToolMessages
    all_tool_call_ids: dict[str, int] = {}  # tool_call_id -> index of AIMessage
    satisfied_ids: set[str] = set()

    for i, msg in enumerate(messages):
        if isinstance(msg, AIMessage) and msg.tool_calls:
            for tc in msg.tool_calls:
                tc_id = tc.get('id')
                if tc_id:
                    all_tool_call_ids[tc_id] = i
        elif isinstance(msg, ToolMessage):
            satisfied_ids.add(msg.tool_call_id)

    missing_ids = set(all_tool_call_ids.keys()) - satisfied_ids
    if not missing_ids:
        return messages  # Nothing to fix

    # Group missing IDs by their AIMessage index
    missing_by_aimsg: dict[int, list[str]] = {}
    for tc_id in missing_ids:
        aimsg_idx = all_tool_call_ids[tc_id]
        missing_by_aimsg.setdefault(aimsg_idx, []).append(tc_id)

    # Build the fixed message list with placeholders inserted
    # right after each AIMessage that has missing ToolMessages.
    fixed: list[Any] = []
    for i, msg in enumerate(messages):
        fixed.append(msg)
        if i in missing_by_aimsg:
            for tc_id in sorted(missing_by_aimsg[i]):
                fixed.append(ToolMessage(
                    content="Operation was cancelled by the user.",
                    tool_call_id=tc_id,
                ))
            logger.warning(
                "fixed_incomplete_tool_calls",
                missing_count=len(missing_by_aimsg[i]),
                aimessage_index=i,
            )

    return fixed


class MessageValidationMiddleware(AgentMiddleware):
    """Repair incomplete tool-call sequences before each model call.

    Wraps :func:`fix_incomplete_tool_calls` as a standard ``AgentMiddleware``
    so the repair runs inside the middleware stack instead of ad-hoc call
    sites.
    """

    @property
    def name(self) -> str:
        return "MessageValidationMiddleware"

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        fixed = fix_incomplete_tool_calls(request.messages)
        if fixed is not request.messages:
            request = request.override(messages=fixed)
        return await handler(request)
