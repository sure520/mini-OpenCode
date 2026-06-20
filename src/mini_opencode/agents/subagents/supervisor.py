"""Supervisor agent and HITL question handler.

The supervisor agent coordinates subagents by calling them as tools.
It uses native StateGraph API with a simple topology:

    supervisor -> tools_condition -> tools / END
    tools -> question_handler -> supervisor

The question_handler intercepts HITL markers and triggers interrupt().
"""

import json as _json
from typing import Any

import structlog
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.types import interrupt

from mini_opencode.agents.middleware.message_validation import fix_incomplete_tool_calls
from mini_opencode.models import init_chat_model
from mini_opencode.tools import question_tool

from .builder import (
    MAX_FIX_ITERATIONS,
    _load_system_prompt,
    create_dispatch_tools,
    create_subagent_tools,
)
from .state import SubagentsState

logger = structlog.get_logger()


# ---------------------------------------------------------------------------
# HITL Question Handler
# ---------------------------------------------------------------------------


def _extract_hitl_payload(content: str) -> dict | None:
    """Try to parse a HITL JSON payload from a ToolMessage content string.

    Returns the parsed dict if ``__hitl__`` key is present, else None.
    """
    # Fast path: content is pure JSON
    try:
        data = _json.loads(content)
        if isinstance(data, dict) and data.get("__hitl__") == "question":
            return data
    except (_json.JSONDecodeError, TypeError):
        pass

    # Slow path: JSON embedded in larger text
    start = content.find('{')
    while start != -1:
        end = content.rfind('}', start)
        if end <= start:
            break
        try:
            data = _json.loads(content[start:end + 1])
            if isinstance(data, dict) and data.get("__hitl__") == "question":
                return data
        except (_json.JSONDecodeError, TypeError):
            pass
        start = content.find('{', start + 1)

    return None


async def question_handler(state: dict[str, Any]) -> dict[str, Any]:
    """Supervisor-graph node that checks tool results for HITL questions.

    Scans recent ToolMessage results for ``__hitl__"question"`` markers.
    When found, calls ``interrupt()`` to pause graph execution.
    On resume, injects the user's answer as a HumanMessage.
    """
    messages = state.get("messages", [])
    processed_ids = set(state.get("processed_hitl_ids", []))

    for msg in reversed(messages):
        if not isinstance(msg, ToolMessage):
            continue

        msg_id = getattr(msg, "tool_call_id", None) or ""
        if msg_id in processed_ids:
            continue

        content = str(msg.content)
        payload = _extract_hitl_payload(content)
        if payload is None:
            continue

        log = logger.bind(component="question_handler")
        user_answer = interrupt(payload)

        log.info(
            "hitl_resumed",
            question=payload.get("question", "")[:80],
            answer=str(user_answer)[:200],
            tool_call_id=msg_id,
        )
        return {
            "messages": [HumanMessage(content=str(user_answer))],
            "processed_hitl_ids": [msg_id],
        }

    # No HITL question found → pass through
    return {}


# ---------------------------------------------------------------------------
# Build Supervisor Workflow
# ---------------------------------------------------------------------------


def build_subagents_workflow(
    model: Any = None,
    pattern: str = "tool_per_agent",
    custom_tools: list[BaseTool] | None = None,
    checkpointer: Any | None = None,
) -> Any:
    """Build the Subagents workflow with a native StateGraph supervisor.

    Creates a supervisor agent that coordinates specialized subagents
    by calling them as tools.

    Args:
        model: Language model for the supervisor. If None, uses default.
        pattern: Tool pattern ("tool_per_agent" or "single_dispatch").
        custom_tools: Additional tools for the supervisor.
        checkpointer: LangGraph checkpointer for state persistence.

    Returns:
        Compiled LangGraph workflow ready for invocation.

    Raises:
        ValueError: If an invalid pattern is specified.
    """
    log = logger.bind(workflow="subagents")
    log.info("building_subagents_workflow", pattern=pattern)

    model = model or init_chat_model()

    # Create subagent tools based on the selected pattern
    if pattern == "single_dispatch":
        subagent_tools = create_dispatch_tools(model=model)
    elif pattern == "tool_per_agent":
        subagent_tools = create_subagent_tools(model=model)
    else:
        raise ValueError(
            f"Invalid pattern: {pattern}. "
            f"Must be 'tool_per_agent' or 'single_dispatch'."
        )

    # Combine subagent tools with question_tool and custom tools
    all_tools = [question_tool] + subagent_tools + (custom_tools or [])

    # Build supervisor workflow
    supervisor_prompt = _load_system_prompt('subagents_supervisor')
    model_with_tools = model.bind_tools(all_tools)

    async def supervisor_node(state: dict[str, Any]) -> dict[str, Any]:
        """Supervisor LLM node: call model with system prompt and history."""
        messages = [SystemMessage(content=supervisor_prompt), *state["messages"]]
        messages = fix_incomplete_tool_calls(messages)
        response = await model_with_tools.ainvoke(messages)
        return {"messages": [response]}

    tool_node = ToolNode(all_tools)

    workflow = StateGraph(SubagentsState)
    workflow.add_node("supervisor", supervisor_node)
    workflow.add_node("tools", tool_node)
    workflow.add_node("question_handler", question_handler)
    workflow.set_entry_point("supervisor")
    workflow.add_conditional_edges(
        "supervisor",
        tools_condition,
        {"tools": "tools", END: END},
    )
    workflow.add_edge("tools", "question_handler")
    workflow.add_edge("question_handler", "supervisor")

    compiled = workflow.compile(
        name="subagents_workflow",
        checkpointer=checkpointer,
    )

    log.info(
        "subagents_workflow_built",
        pattern=pattern,
        tool_count=len(all_tools),
    )

    return compiled


# ---------------------------------------------------------------------------
# Debug Function for LangGraph CLI
# ---------------------------------------------------------------------------


def create_subagents_for_debug(config: dict[str, Any]) -> Any:
    """Create a subagents workflow for LangGraph CLI debugging.

    Usage in ``langgraph.json``::

        {
            "graphs": {
                "subagents_agent": "mini_opencode.agents.subagents:create_subagents_for_debug"
            }
        }

    Args:
        config: Configuration dictionary from LangGraph CLI.

    Returns:
        Compiled supervisor agent ready for invocation.
    """
    return build_subagents_workflow()
