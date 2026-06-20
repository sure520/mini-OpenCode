"""Subagent state definitions."""

import operator
from enum import Enum
from typing import Annotated, Any

from mini_opencode.agents.state import MultiAgentState


class SubagentName(str, Enum):
    """Enum of available subagent names for the single dispatch tool.

    This provides type-safe and explicit agent names for the dispatch tool,
    following the "Enum constraint on dispatch tool" approach from LangGraph docs.
    Suitable for small, static agent lists.
    """

    PLANNER = "planner"
    EXPLORE = "explore"
    CODER = "coder"
    TESTER = "tester"
    DEBUGGER = "debugger"


class SubagentsState(MultiAgentState):
    """State for the Subagents workflow.

    Extends MultiAgentState to maintain compatibility with the existing
    multi-agent infrastructure while adding subagent-specific tracking.

    Attributes:
        subagent_history: Record of subagent invocations and results.
        iteration_count: Number of fix-test iterations performed.
        processed_hitl_ids: Set of ``tool_call_id`` values for HITL
            ToolMessages that have already been handled by
            ``question_handler``.  Prevents the node from re-triggering
            ``interrupt()`` on the same question in subsequent iterations.
    """

    subagent_history: list[dict[str, Any]]
    iteration_count: int
    processed_hitl_ids: Annotated[list[str], operator.add] = []
