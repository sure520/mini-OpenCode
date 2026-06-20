"""Subagents (Supervisor-Worker) architecture package.

This package implements the mainstream Supervisor-Worker multi-agent pattern
using LangGraph's native StateGraph API. The supervisor agent dynamically
coordinates specialized subagents by calling them as tools.

Public API:
    - SubagentsWorkflowRunner: High-level runner for the subagents workflow.
    - build_subagents_workflow: Build the compiled supervisor workflow graph.
    - create_subagent_tools: Create subagent tools (Tool per Agent pattern).
    - create_dispatch_tools: Create dispatch tools (Single Dispatch pattern).
    - create_subagents_for_debug: LangGraph CLI debug entry point.
    - SubagentName: Enum of available subagent names.
    - SubagentsState: State schema for the subagents workflow.
    - SubagentSpec: Specification dataclass for a subagent.
    - SUBAGENT_SPECS: Registry of all subagent specifications.
"""

from .builder import create_dispatch_tools, create_subagent_tools
from .registry import SUBAGENT_SPECS, SubagentSpec
from .runner import SubagentsWorkflowRunner
from .state import SubagentName, SubagentsState
from .supervisor import build_subagents_workflow, create_subagents_for_debug

__all__ = [
    "SubagentsWorkflowRunner",
    "build_subagents_workflow",
    "create_subagent_tools",
    "create_dispatch_tools",
    "create_subagents_for_debug",
    "SubagentName",
    "SubagentsState",
    "SubagentSpec",
    "SUBAGENT_SPECS",
]
