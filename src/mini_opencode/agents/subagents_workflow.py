"""Subagents Workflow - Supervisor-Worker pattern based on LangGraph Subagents architecture.

This module implements the Subagents architecture as described in the LangGraph
documentation (docs/agent_design/langgraph.txt). Unlike the fixed DAG workflow
(workflow.py), the Subagents pattern uses a centralized supervisor agent that
dynamically coordinates specialized subagents by calling them as tools.

## Architecture Overview

The Subagents pattern follows these core principles from LangGraph docs:

1. **Centralized Control**: All routing passes through the supervisor agent.
   The supervisor decides which subagent to invoke, what input to provide,
   and how to combine results. This differs from a router in that the
   supervisor maintains conversation context and dynamically decides which
   subagents to call across multiple turns.

2. **Subagents via Tools**: Each subagent is exposed as a tool that the
   supervisor can call. When the supervisor calls a subagent tool, the
   subagent runs in its own context window and returns results. This is
   the core mechanism of the subagents pattern.

3. **Stateless Subagents**: Each subagent invocation starts with fresh
   context. All conversation memory is maintained by the supervisor agent.
   This provides context isolation: each subagent works in a clean context
   window, preventing context bloat in the main conversation.

4. **No Direct User Interaction**: Subagents return results to the
   supervisor, not to the user.  The supervisor synthesizes and presents
   the final response to the user.  For human-in-the-loop (HITL)
   clarification questions, the supervisor itself calls the ``question``
   tool, which triggers ``interrupt()`` via the ``question_handler``
   node to pause execution until the user responds.

## Comparison with DAG Workflow (workflow.py)

| Aspect              | DAG Workflow                      | Subagents Workflow               |
|---------------------|-----------------------------------|----------------------------------|
| Routing             | Fixed graph edges                 | Dynamic LLM decisions           |
| Flexibility         | Pre-defined pipeline              | Free composition                |
| Context             | Shared state across nodes         | Isolated per-subagent           |
| Control flow        | Conditional edges                 | Supervisor reasoning            |
| Extensibility       | Add nodes/edges                   | Add subagent tools              |
| Memory              | State dict propagation            | Supervisor message history      |
| Error handling      | Explicit node logic               | Supervisor decides              |

## Workflow

    User → Supervisor Agent → [plan_task | call_coder_agent | call_tester_agent | call_debugger_agent]
                                      ↑                         |
                                      |_________________________|
                                  (supervisor decides next step)

The supervisor can call subagents in any order and any number of times,
unlike the DAG workflow which follows a fixed planner→coder→tester→fixer pipeline.

## HITL Data Flow (Question Tool)

The ``question`` tool is a **supervisor-level tool** — only the
supervisor can call it.  This design is essential because LangGraph
subagents are "one-shot tools" that cannot be paused/resumed.
Placing the question tool at the supervisor level ensures:

- The interrupt happens in a graph that has a checkpointer
- Resume preserves the full supervisor state (conversation history)
- Subagents remain stateless and disposable

Data flow:

1. **Supervisor LLM** calls ``question_tool("Which framework?", ["FastAPI", "Flask"])``
2. **ToolNode** executes the tool → ``ToolMessage(content='{"__hitl__":"question",...}')``
3. **question_handler** node scans the ToolMessage, finds the ``__hitl__``
   marker, and calls ``interrupt(payload)`` to pause the graph
4. **User** answers via TUI ``QuestionCard``
5. **resume_run()** sends ``Command(resume=answer)`` → graph resumes
6. **question_handler** returns ``HumanMessage(answer)`` → supervisor
   continues with the user's answer in its conversation history

This module supports two tool patterns as described in LangGraph docs:

1. **Tool per Agent** (default): Each subagent is a separate tool with a
   descriptive name and description. The supervisor sees each subagent as a
   distinct capability. This provides fine-grained control over each subagent's
   input/output but requires more setup.

2. **Single Dispatch Tool**: A single `task` tool that can invoke any
   registered subagent by name. Useful when there are many agents, distributed
   teams, or a growing registry. Also includes a `list_agents` tool for
   progressive discovery (tool-based discovery pattern from LangGraph docs).

## Context Engineering

Following LangGraph's context engineering recommendations:

- **Subagent Specs**: Each subagent tool has carefully crafted names and
  descriptions that help the supervisor route correctly.

- **Subagent Inputs**: Subagent tools accept a `query` parameter with clear
  descriptions. Context can be included in the query string.

- **Subagent Outputs**: Each subagent returns its final message content,
  formatted for the supervisor to understand and act upon.
"""

from enum import Enum
import operator
from pathlib import Path
from typing import Annotated, Any

import structlog
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool, tool
from langgraph.graph import END, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.types import interrupt
from langgraph.config import get_stream_writer

from mini_opencode.agents.middleware.message_validation import fix_incomplete_tool_calls
from mini_opencode.agents.state import MultiAgentState
from mini_opencode.agents.types import CoordinationState
from mini_opencode.models import init_chat_model
from mini_opencode.prompts.template import apply_prompt_template
from mini_opencode.skills import load_skills
from mini_opencode.tools import (
    bash_tool,
    edit_tool,
    get_today_date_tool,
    grep_tool,
    ls_tool,
    question_tool,
    read_tool,
    todo_write_tool,
    tree_tool,
    web_crawl_tool,
    web_search_tool,
    write_tool,
)

logger = structlog.get_logger()


# 子智能体执行轨迹保存（按需局部导入以保持模块加载干净）
_save_subagent_trace = None  # type: ignore[assignment]

def _ensure_trace_saver():
    """延迟导入 save_subagent_trace，避免模块级循环依赖。"""
    global _save_subagent_trace
    if _save_subagent_trace is None:
        from mini_opencode.logging_config import save_subagent_trace as _func
        _save_subagent_trace = _func


# ---------------------------------------------------------------------------
# Constants & System Prompts
# ---------------------------------------------------------------------------

MAX_FIX_ITERATIONS = 3

# Note: System prompts are now managed via Jinja2 templates in
# src/mini_opencode/prompts/templates/. This allows centralized management
# with support for PROJECT_ROOT, SKILLS_PATH, SKILLS_LIST, and MEMORY_CONTEXT.
#
# Template files:
# - subagents_supervisor.md: Supervisor agent prompt
# - workflow_planner.md: Planner agent prompt
# - workflow_coder.md: Coder agent prompt
# - workflow_tester.md: Tester agent prompt
# - workflow_debugger.md: Debugger agent prompt
#
# To load a prompt with context:
#   from mini_opencode.prompts.template import apply_prompt_template
#   from mini_opencode.skills import load_skills
#   from mini_opencode import project
#
#   skills_dir = Path(project.root_dir) / 'skills'
#   skills = load_skills(skills_dir)
#   skills_list_str = '\n'.join(
#       [f'- {skill.name}: {skill.path}\n  {skill.description}' for skill in skills]
#   )
#
#   system_prompt = apply_prompt_template(
#       'subagents_supervisor',
#       PROJECT_ROOT=project.root_dir,
#       SKILLS_PATH=str(skills_dir.absolute()),
#       SKILLS_LIST=skills_list_str,
#       MEMORY_CONTEXT='',
#   )


def _get_platform_info() -> str:
    """Generate a platform description for injection into system prompts.

    The returned string describes the current OS and shell so the LLM can
    generate platform-appropriate commands from the start, rather than
    relying on trial-and-error or tool-layer translation.
    """
    import sys as _sys

    if _sys.platform == "win32":
        return (
            "You are running on **Windows** with **PowerShell** as the default shell.\n"
            "Commands MUST use PowerShell syntax:\n"
            "- Use `;` to chain commands (NOT `&&` or `||`)\n"
            "- Use `Get-ChildItem` or `ls` for directory listing\n"
            "- Use `Select-String` or `findstr` for text search\n"
            "- Use `Get-Content` or `cat` for reading files\n"
            "- Use `Test-Path` to check if files/directories exist\n"
            "- For conditional fallback, use: `cmd1; if ($LASTEXITCODE -ne 0) { cmd2 }`"
        )
    return (
        "You are running on **Linux/macOS** with **Bash** as the default shell.\n"
        "Commands use standard Unix/Bash syntax:\n"
        "- Use `&&` and `||` to chain commands with conditional logic\n"
        "- Use `ls`, `cat`, `grep`, `find` for file operations"
    )


def _load_system_prompt(
    template_name: str,
    project_root: str | None = None,
    skills_list: str | None = None,
    memory_context: str = '',
) -> str:
    """Load a system prompt from template with project context.

    This helper function loads system prompts from Jinja2 templates
    with support for project-specific context variables.

    Args:
        template_name: Name of the template file (without .md extension).
        project_root: Project root directory path. If None, uses default.
        skills_list: Formatted skills list string. If None, loads from skills dir.
        memory_context: Memory context string (default: empty).

    Returns:
        Rendered system prompt string.
    """
    from mini_opencode import project

    root = project_root or project.root_dir
    skills_dir = Path(root) / 'skills'

    # Load skills if not provided
    if skills_list is None:
        skills = load_skills(skills_dir)
        skills_list = '\n'.join(
            [f'- {skill.name}: {skill.path}\n  {skill.description}' for skill in skills]
        )

    return apply_prompt_template(
        template_name,
        PROJECT_ROOT=root,
        SKILLS_PATH=str(skills_dir.absolute()),
        SKILLS_LIST=skills_list,
        PLATFORM=_get_platform_info(),
        MEMORY_CONTEXT=memory_context,
    )


# ---------------------------------------------------------------------------
# Subagent Graph Builder (Native StateGraph)
# ---------------------------------------------------------------------------


def _build_subagent_graph(
    model: Any,
    tools: list[BaseTool],
    system_prompt: str,
    name: str,
) -> Any:
    """Build a ReAct-style subagent graph using native StateGraph API.

    This is equivalent to ``create_agent(model, tools, system_prompt, name)``
    but uses LangGraph's native ``StateGraph`` API to explicitly define
    the agent loop (agent -> tools -> agent -> ... -> END).

    The graph structure:
        agent_node (LLM call) -> tools_condition -> tool_node / END
        tool_node -> agent_node

    Each subagent's internal behavior (LLM calls, tool execution, errors)
    is logged via ``get_subagent_logger`` to the agent log file.

    Args:
        model: Language model to bind tools to.
        tools: List of tools available to this subagent.
        system_prompt: System prompt prepended to every LLM call.
        name: Name for the compiled graph (visible in LangGraph Studio).

    Returns:
        Compiled LangGraph subagent ready for invocation.
    """
    from mini_opencode.logging_config import get_subagent_logger

    # Main app logger for graph build events
    graph_log = logger.bind(component="subagent_graph", name=name)
    graph_log.info("building_subagent_graph", tool_count=len(tools))

    # Subagent behavioral logger → agent_{date}.log
    subagent_log = get_subagent_logger(name.replace("_subagent", ""))

    graph = StateGraph(MessagesState)

    # Bind tools to model for this subagent
    model_with_tools = model.bind_tools(tools)

    async def agent_node(state: dict[str, Any]) -> dict[str, Any]:
        """Call LLM with system prompt and conversation history."""
        messages = [SystemMessage(content=system_prompt), *state["messages"]]
        # Fix incomplete tool_call sequences before sending to the LLM.
        messages = fix_incomplete_tool_calls(messages)

        subagent_log.debug(
            "agent_node_llm_invoke",
            message_count=len(messages),
        )

        response = await model_with_tools.ainvoke(messages)

        # Log tool calls if the LLM decided to use tools
        tool_calls = getattr(response, "tool_calls", None) or []
        if tool_calls:
            tool_names = [tc.get("name", "unknown") for tc in tool_calls]
            subagent_log.info(
                "agent_node_tool_calls",
                tools=tool_names,
                tool_count=len(tool_calls),
            )
        else:
            content_len = len(str(response.content)) if response.content else 0
            subagent_log.debug(
                "agent_node_response",
                content_length=content_len,
            )

        return {"messages": [response]}

    # Tool execution node wrapped with logging
    raw_tool_node = ToolNode(tools)

    async def logging_tool_node(state: dict[str, Any]) -> dict[str, Any]:
        """Execute tools with logging of start/completion."""
        messages = state.get("messages", [])
        last_msg = messages[-1] if messages else None

        # Log tool execution start
        if last_msg and hasattr(last_msg, "tool_calls"):
            for tc in last_msg.tool_calls:
                tool_name = tc.get("name", "unknown")
                args = tc.get("args", {})
                # Truncate long args for readability
                args_preview = {
                    k: (str(v)[:100] if isinstance(v, str) and len(str(v)) > 100 else v)
                    for k, v in args.items()
                }
                subagent_log.info(
                    "tool_executing",
                    tool=tool_name,
                    args=args_preview,
                )

        try:
            result = await raw_tool_node.ainvoke(state)
        except Exception as e:
            subagent_log.error(
                "tool_execution_failed",
                error=str(e),
            )
            raise

        # Log tool results
        result_messages = result.get("messages", [])
        for msg in result_messages:
            if isinstance(msg, ToolMessage):
                content_str = str(msg.content)
                content_preview = content_str[:200]
                subagent_log.info(
                    "tool_completed",
                    tool=msg.name,
                    result_length=len(content_str),
                    result_preview=content_preview,
                )

        return result

    # Define graph topology
    graph.add_node("agent", agent_node)
    graph.add_node("tools", logging_tool_node)
    graph.set_entry_point("agent")
    graph.add_conditional_edges(
        "agent",
        tools_condition,
        {"tools": "tools", END: END},
    )
    graph.add_edge("tools", "agent")

    compiled = graph.compile(name=name)
    graph_log.info("subagent_graph_built")
    return compiled


# ---------------------------------------------------------------------------
# Subagent-Specific Tools
# ---------------------------------------------------------------------------
# The question_tool is defined in mini_opencode/tools/question/ and
# returns a JSON payload with an ``__hitl__`` marker.  It is available
# as a **supervisor-level tool** — the supervisor decides when to ask
# the user a clarification question, and the supervisor's
# ``question_handler`` node recognises the marker and triggers
# ``interrupt()`` to pause execution until the user responds.
#
# Subagents do NOT have access to ``question_tool`` because LangGraph
# subagents are "one-shot tools" that cannot be paused/resumed.
# Placing the question tool at the supervisor level ensures:
# - The interrupt happens in a graph that has a checkpointer
# - Resume preserves the full supervisor state (conversation history)
# - Subagents remain stateless and disposable
#
# write_plan_tool remains inline because it is specific to the planner
# subagent and has no cross-agent reuse requirements.


@tool(
    "write_plan",
    description=(
        "Write a plan file to the project plans directory. "
        "Only files under .mini-opencode/project/plans/ with .md "
        "extension are allowed. Use this to save implementation plans."
    ),
)
def write_plan_tool(path: str, content: str) -> str:
    """Write a plan markdown file.

    Only paths under .mini-opencode/project/plans/*.md are permitted.
    This tool is restricted to prevent the planner from editing
    source code or other project files.

    Args:
        path: Absolute path to the plan file (must end in .md
              and reside under the plans directory).
        content: The markdown content to write.

    Returns:
        Success or error message.
    """
    from mini_opencode import project as proj

    _path = Path(path)
    plans_dir = Path(proj.root_dir) / ".mini-opencode" / "project" / "plans"
    try:
        resolved = _path.resolve()
        plans_resolved = plans_dir.resolve()
        # Security: only allow writes under the plans directory
        if not str(resolved).startswith(str(plans_resolved)):
            return (
                f"Error: Only plan files under {plans_dir} are allowed. "
                f"Got: {path}"
            )
        if resolved.suffix != ".md":
            return f"Error: Plan files must have .md extension. Got: {path}"
        # Ensure directory exists
        resolved.parent.mkdir(parents=True, exist_ok=True)
        resolved.write_text(content, encoding="utf-8")
        return f"Plan file written at {resolved}."
    except Exception as e:
        return f"Error writing plan file: {e}"


# ---------------------------------------------------------------------------
# HITL Question Handler (supervisor-graph-level interrupt)
# ---------------------------------------------------------------------------
# The ``question`` tool is a supervisor-level tool.  When the supervisor
# LLM calls it, the ToolNode produces a ToolMessage with a JSON payload
# containing an ``__hitl__`` marker.  The ``question_handler`` node
# scans the ToolMessage content and, when the marker is found, calls
# ``interrupt()`` to pause the graph until the user responds.
#
# This design avoids placing ``question_tool`` inside subagents because
# LangGraph subagents are "one-shot tools" — they run to completion and
# cannot be paused/resumed.  By keeping the question tool at the
# supervisor level:
# - The interrupt happens in a graph that has a checkpointer
# - Resume preserves the full supervisor state (conversation history)
# - Subagents remain stateless and disposable


def _extract_hitl_payload(content: str) -> dict | None:
    """Try to parse a HITL JSON payload from a ToolMessage content string.

    Returns the parsed dict if ``__hitl__`` key is present, else None.
    Handles both pure-JSON and mixed-text-with-JSON payloads.
    """
    import json as _json

    # Fast path: content is pure JSON
    try:
        data = _json.loads(content)
        if isinstance(data, dict) and data.get("__hitl__") == "question":
            return data
    except (_json.JSONDecodeError, TypeError):
        pass

    # Slow path: JSON embedded in a larger text
    # Look for a JSON object containing __hitl__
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
    When found, calls ``interrupt()`` to pause graph execution and wait
    for the user's response.  On resume, the interrupt() return value
    is the user's answer, which is injected as a HumanMessage.

    **Critical**: Each HITL ToolMessage is identified by its
    ``tool_call_id``.  After processing, the ID is added to
    ``processed_hitl_ids`` so that subsequent iterations skip it.
    Without this guard, the node would re-trigger ``interrupt()``
    on the same old ToolMessage every time the ``tools`` node
    completes, causing duplicate QuestionCards in the TUI.

    If no HITL marker is found, this node is a no-op pass-through.
    """
    messages = state.get("messages", [])
    processed_ids = set(state.get("processed_hitl_ids", []))

    # Scan recent ToolMessage results (most recent first)
    for msg in reversed(messages):
        if not isinstance(msg, ToolMessage):
            continue

        # Skip ToolMessages whose HITL marker was already handled
        # in a previous iteration (prevents duplicate interrupts).
        msg_id = getattr(msg, "tool_call_id", None) or ""
        if msg_id in processed_ids:
            continue

        content = str(msg.content)
        payload = _extract_hitl_payload(content)
        if payload is None:
            continue

        # Found a HITL question marker → interrupt and wait for user
        log = logger.bind(component="question_handler")

        # interrupt() pauses the graph on the first invocation.
        # On resume (Command(resume=answer)), the node is re-invoked
        # from the beginning and interrupt() returns the answer
        # immediately.  We only log *after* interrupt() returns so
        # that the log is not duplicated between initial call and
        # resume re-invocation.
        user_answer = interrupt(payload)

        # Inject the user's answer as a HumanMessage so the
        # supervisor can see it in the next iteration.
        # Also record the tool_call_id in processed_hitl_ids so
        # this question is never re-triggered.
        log.info("hitl_resumed", question=payload.get("question", "")[:80], answer=str(user_answer)[:200], tool_call_id=msg_id)
        return {
            "messages": [HumanMessage(content=str(user_answer))],
            "processed_hitl_ids": [msg_id],
        }

    # No HITL question found → pass through unchanged
    return {}


# ---------------------------------------------------------------------------
# Subagent State
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Tool per Agent Pattern
# ---------------------------------------------------------------------------
# Each subagent is exposed as a separate tool. The supervisor sees each
# subagent as a distinct capability with a descriptive name and description.
# This is the recommended pattern for small, static agent lists (< 10 agents)
# as described in LangGraph docs.


def create_subagent_tools(model: Any = None) -> list[BaseTool]:
    """Create subagent tools using the 'Tool per Agent' pattern.

    Each subagent is a native StateGraph agent (built via
    ``_build_subagent_graph``) wrapped as a tool.  The supervisor can
    call these tools to delegate work to specialized agents.  Subagent
    invocations start with fresh state, providing context isolation.

    Tool assignments are strictly scoped by subagent role:

    - **Planner**: read-only tools + write_plan + todo_write.
      Cannot edit source code — only plan files.
    - **Explore**: pure read-only tools for codebase exploration.
      No write/edit capabilities at all.
    - **Coder**: full code editing tools (read, write, edit) + search.
    - **Tester**: test execution tools (bash, read, grep).
    - **Debugger**: targeted fix tools (read, edit) + search + bash.

    Key design choices (following LangGraph subagents docs):
    - **Subagent specs**: Tool names and descriptions help the supervisor
      route correctly.  Each description clearly states when and why to
      use the subagent.
    - **Subagent inputs**: A single ``query`` string that includes all
      necessary context (file paths, error messages, requirements).
    - **Subagent outputs**: The subagent's final message content, returned
      as the tool result for the supervisor to process.

    Args:
        model: Language model to use. If None, initializes default model.

    Returns:
        List of subagent tools for the supervisor.
    """
    model = model or init_chat_model()

    # --- Planner Subagent ---
    # Read-only exploration + restricted plan-file writing.
    # Cannot edit source code — only .mini-opencode/project/plans/*.md.
    # Note: question_tool is NOT included here — it belongs to the
    # supervisor level because subagents cannot be paused/resumed.
    planner_agent = _build_subagent_graph(
        model=model,
        tools=[
            read_tool, grep_tool, tree_tool, ls_tool,
            bash_tool, web_search_tool, web_crawl_tool,
            todo_write_tool, write_plan_tool,
        ],
        system_prompt=_load_system_prompt('workflow_planner'),
        name='planner_subagent',
    )

    @tool(
        "plan_task",
        description=(
            "Invoke the Planner subagent to analyze a coding request and create "
            "an implementation plan. The planner can read files, search the codebase, "
            "and write plan files. "
            "It cannot modify source code. Use this for task decomposition, "
            "requirements analysis, and creating structured plans."
        ),
    )
    async def plan_task(query: str) -> str:
        """Invoke the Planner subagent.

        Args:
            query: The coding request or task description to plan.

        Returns:
            Structured task plan with subtasks and execution order.
        """
        log = logger.bind(subagent="planner")
        log.info("planner_invoked", query_length=len(query))

        try:
            result = await planner_agent.ainvoke(
                {"messages": [HumanMessage(content=query)]},
                config={"recursion_limit": 50},
            )
            _ensure_trace_saver()
            if _save_subagent_trace:
                _save_subagent_trace("planner", result["messages"])
            output = str(result["messages"][-1].content)
            log.info("planner_completed", output_length=len(str(output)))
            return str(output)

        except Exception as e:
            log.error("planner_failed", error=str(e))
            return f"Planner agent failed: {str(e)}"

    # --- Explore Subagent ---
    # Pure read-only codebase exploration. No write/edit capabilities.
    explore_agent = _build_subagent_graph(
        model=model,
        tools=[
            read_tool, grep_tool, tree_tool, ls_tool,
            bash_tool, web_search_tool, web_crawl_tool,
        ],
        system_prompt=_load_system_prompt('workflow_explore'),
        name='explore_subagent',
    )

    @tool(
        "call_explore_agent",
        description=(
            "Invoke the Explore subagent for fast codebase exploration and search. "
            "Use this when you need to: understand project structure, find files, "
            "search code patterns, or gather information without making any changes. "
            "This agent is read-only and cannot modify any files."
        ),
    )
    async def call_explore_agent(query: str) -> str:
        """Invoke the Explore subagent.

        Args:
            query: Description of what to explore or search for.

        Returns:
            Exploration findings and relevant information.
        """
        log = logger.bind(subagent="explore")
        log.info("explore_invoked", query_length=len(query))

        try:
            result = await explore_agent.ainvoke(
                {"messages": [HumanMessage(content=query)]},
                config={"recursion_limit": 50},
            )
            _ensure_trace_saver()
            if _save_subagent_trace:
                _save_subagent_trace("explore", result["messages"])
            output = str(result["messages"][-1].content)
            log.info("explore_completed", output_length=len(str(output)))
            return str(output)

        except Exception as e:
            log.error("explore_failed", error=str(e))
            return f"Explore agent failed: {str(e)}"

    # --- Coder Subagent ---
    # Full code editing capabilities: read, write, edit + search + bash.
    coder_agent = _build_subagent_graph(
        model=model,
        tools=[
            read_tool, write_tool, edit_tool,
            grep_tool, ls_tool, bash_tool, web_search_tool,
        ],
        system_prompt=_load_system_prompt('workflow_coder'),
        name='coder_subagent',
    )

    @tool(
        "call_coder_agent",
        description=(
            "Invoke the Coder subagent for code generation and implementation tasks. "
            "Use this when you need to: write new code, create files, implement features, "
            "or modify existing code. Provide a clear description of what needs to be done, "
            "including file paths and requirements."
        ),
    )
    async def call_coder_agent(query: str) -> str:
        """Invoke the Coder subagent.

        Args:
            query: Clear description of the coding task, including context.

        Returns:
            Coder's output summary.
        """
        log = logger.bind(subagent="coder")
        log.info("coder_invoked", query_length=len(query))

        try:
            result = await coder_agent.ainvoke(
                {"messages": [HumanMessage(content=query)]},
                config={"recursion_limit": 50},
            )
            _ensure_trace_saver()
            if _save_subagent_trace:
                _save_subagent_trace("coder", result["messages"])
            output = str(result["messages"][-1].content)
            log.info("coder_completed", output_length=len(str(output)))
            return str(output)

        except Exception as e:
            log.error("coder_failed", error=str(e))
            return f"Coder agent failed: {str(e)}"

    # --- Tester Subagent ---
    # Test execution: bash for running tests, read/grep for analysis.
    tester_agent = _build_subagent_graph(
        model=model,
        tools=[bash_tool, read_tool, grep_tool, ls_tool],
        system_prompt=_load_system_prompt('workflow_tester'),
        name='tester_subagent',
    )

    @tool(
        "call_tester_agent",
        description=(
            "Invoke the Tester subagent for testing and validation tasks. "
            "Use this when you need to: run tests, validate code changes, "
            "check if implementations work correctly, or verify bug fixes. "
            "Provide details about what needs to be tested and how."
        ),
    )
    async def call_tester_agent(query: str) -> str:
        """Invoke the Tester subagent.

        Args:
            query: Description of what needs to be tested.

        Returns:
            Test results and any error information.
        """
        log = logger.bind(subagent="tester")
        log.info("tester_invoked", query_length=len(query))

        try:
            result = await tester_agent.ainvoke(
                {"messages": [HumanMessage(content=query)]},
                config={"recursion_limit": 50},
            )
            _ensure_trace_saver()
            if _save_subagent_trace:
                _save_subagent_trace("tester", result["messages"])
            output = str(result["messages"][-1].content)
            log.info("tester_completed", output_length=len(str(output)))
            return str(output)

        except Exception as e:
            log.error("tester_failed", error=str(e))
            return f"Tester agent failed: {str(e)}"

    # --- Debugger Subagent ---
    # Targeted fix: read + edit (no write), search + bash for verification.
    debugger_agent = _build_subagent_graph(
        model=model,
        tools=[read_tool, edit_tool, grep_tool, ls_tool, bash_tool],
        system_prompt=_load_system_prompt('workflow_debugger'),
        name='debugger_subagent',
    )

    @tool(
        "call_debugger_agent",
        description=(
            "Invoke the Debugger subagent for code analysis and bug fixing. "
            "Use this when you need to: analyze error messages, fix bugs, "
            "debug failing tests, or repair broken code. "
            "Provide the error message, relevant file paths, and any context."
        ),
    )
    async def call_debugger_agent(query: str) -> str:
        """Invoke the Debugger subagent.

        Args:
            query: Description of the bug or error with context.

        Returns:
            Debugging results and fix summary.
        """
        log = logger.bind(subagent="debugger")
        log.info("debugger_invoked", query_length=len(query))

        try:
            result = await debugger_agent.ainvoke(
                {"messages": [HumanMessage(content=query)]},
                config={"recursion_limit": 50},
            )
            _ensure_trace_saver()
            if _save_subagent_trace:
                _save_subagent_trace("debugger", result["messages"])
            output = str(result["messages"][-1].content)
            log.info("debugger_completed", output_length=len(str(output)))
            return str(output)

        except Exception as e:
            log.error("debugger_failed", error=str(e))
            return f"Debugger agent failed: {str(e)}"

    return [plan_task, call_explore_agent, call_coder_agent, call_tester_agent, call_debugger_agent]


# ---------------------------------------------------------------------------
# Single Dispatch Tool Pattern
# ---------------------------------------------------------------------------
# A single parameterized `task` tool that can invoke any registered subagent
# by name.  Useful when there are many agents, distributed teams, or a
# growing/dynamic registry.  Includes a `list_agents` tool for progressive
# discovery (tool-based discovery pattern from LangGraph docs).
#
# As noted in LangGraph docs: "An interesting aspect of this approach is that
# sub-agents may have the exact same capabilities as the main agent. In such
# cases, invoking a sub-agent is really about context isolation as the primary
# reason — allowing complex, multi-step tasks to run in isolated context
# windows without bloating the main agent's conversation history."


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


# Registry of subagent descriptions used by both the dispatch tool and
# the list_agents discovery tool.
AGENT_DESCRIPTIONS: dict[str, str] = {
    "planner": "Analyze requests, create plans, write plan files (read-only for source code)",
    "explore": "Explore codebase, search files and code patterns, gather information (read-only, no modifications)",
    "coder": "Generate code, create files, implement features, modify existing code",
    "tester": "Run tests, validate code changes, verify implementations",
    "debugger": "Analyze errors, fix bugs, debug failing tests, repair code",
}

# Per-agent recursion limits to prevent infinite exploration loops.
# Each agent+tools round consumes 2 graph transitions;
# a limit of 10 allows up to ~5 tool-calling rounds.
AGENT_RECURSION_LIMITS: dict[str, int] = {
    "planner": 15,
    "explore": 10,
    "coder": 20,
    "tester": 15,
    "debugger": 20,
}


def create_dispatch_tools(model: Any = None) -> list[BaseTool]:
    """Create tools using the 'Single Dispatch Tool' pattern.

    Instead of separate tools for each subagent, this pattern uses a single
    ``task`` tool that can invoke any registered subagent by name.  This is
    useful when there are many agents or the registry is dynamic.

    Also includes a ``list_agents`` tool for agent discovery, following the
    "Tool-based discovery" approach from LangGraph docs.  This enables
    progressive disclosure and supports dynamic registries.

    Args:
        model: Language model to use. If None, initializes default model.

    Returns:
        List containing the task dispatch tool and list_agents tool.
    """
    model = model or init_chat_model()

    # Create subagents for the registry.
    # Each subagent is a native StateGraph agent that runs in its own context.
    # Tool assignments are strictly scoped by role to prevent cross-concern access.
    subagents: dict[str, Any] = {
        "planner": _build_subagent_graph(
            model=model,
            tools=[
                read_tool, grep_tool, tree_tool, ls_tool,
                bash_tool, web_search_tool, web_crawl_tool,
                todo_write_tool, write_plan_tool,
            ],
            system_prompt=_load_system_prompt('workflow_planner'),
            name='planner_subagent',
        ),
        "explore": _build_subagent_graph(
            model=model,
            tools=[
                read_tool, grep_tool, tree_tool, ls_tool,
                bash_tool, web_search_tool, web_crawl_tool,
            ],
            system_prompt=_load_system_prompt('workflow_explore'),
            name='explore_subagent',
        ),
        "coder": _build_subagent_graph(
            model=model,
            tools=[
                read_tool, write_tool, edit_tool,
                grep_tool, ls_tool, bash_tool, web_search_tool,
            ],
            system_prompt=_load_system_prompt('workflow_coder'),
            name='coder_subagent',
        ),
        "tester": _build_subagent_graph(
            model=model,
            tools=[bash_tool, read_tool, grep_tool, ls_tool],
            system_prompt=_load_system_prompt('workflow_tester'),
            name='tester_subagent',
        ),
        "debugger": _build_subagent_graph(
            model=model,
            tools=[read_tool, edit_tool, grep_tool, ls_tool, bash_tool],
            system_prompt=_load_system_prompt('workflow_debugger'),
            name='debugger_subagent',
        ),
    }

    @tool
    async def list_agents(query: str = "") -> str:
        """List available subagents, optionally filtered by query.

        Use this tool to discover which subagents are available and what
        they can do, especially when you're unsure which subagent to use.

        Args:
            query: Optional search query to filter agents by name or capability.

        Returns:
            Formatted list of available subagents with descriptions.
        """
        agents_info: list[str] = []
        for name, desc in AGENT_DESCRIPTIONS.items():
            if (
                not query
                or query.lower() in name.lower()
                or query.lower() in desc.lower()
            ):
                agents_info.append(f"- {name}: {desc}")

        return "Available subagents:\n" + "\n".join(agents_info)

    @tool
    async def task(agent_name: SubagentName, description: str) -> str:
        """Launch an ephemeral subagent for a task.

        Available agents:
        - planner: Analyze requests, create plans, write plan files
        - explore: Explore codebase and search for information (read-only)
        - coder: Generate code and implement features
        - tester: Run tests and validate code
        - debugger: Fix bugs and debug errors

        Args:
            agent_name: Name of the subagent to invoke.
            description: Clear description of the task for the subagent.

        Returns:
            Subagent's output result.
        """
        log = logger.bind(subagent=agent_name.value, dispatch="single")
        log.info("dispatching_task", description_length=len(description))

        agent = subagents.get(agent_name.value)
        if not agent:
            available = ", ".join(subagents.keys())
            return (
                f"Unknown agent: {agent_name.value}. "
                f"Available agents: {available}. "
                f"Use list_agents to see all available agents."
            )

        try:
            recursion_limit = AGENT_RECURSION_LIMITS.get(agent_name.value, 50)
            result = await agent.ainvoke(
                {"messages": [HumanMessage(content=description)]},
                config={"recursion_limit": recursion_limit},
            )
            _ensure_trace_saver()
            if _save_subagent_trace:
                _save_subagent_trace(agent_name.value, result["messages"])
            output = str(result["messages"][-1].content)
            log.info("subagent_completed", agent=agent_name.value)
            return str(output)

        except Exception as e:
            log.error("subagent_failed", agent=agent_name.value, error=str(e))
            return f"Subagent '{agent_name.value}' failed: {str(e)}"

    return [list_agents, task]


# ---------------------------------------------------------------------------
# Supervisor Agent Creation
# ---------------------------------------------------------------------------


def build_subagents_workflow(
    model: Any = None,
    pattern: str = "tool_per_agent",
    custom_tools: list[BaseTool] | None = None,
    checkpointer: Any | None = None,
) -> Any:
    """Build the Subagents workflow with a native StateGraph supervisor.

    Creates a supervisor agent using LangGraph's native ``StateGraph`` API
    that coordinates specialized subagents by calling them as tools.
    The supervisor has full control over which subagent to invoke
    and how to combine their results.

    The graph structure:
        supervisor_node -> tools_condition -> tool_node / END
        tool_node -> question_handler -> supervisor_node

    The ``question_handler`` node scans ToolMessage results for HITL
    markers (from ``question_tool``) and triggers ``interrupt()``
    to pause execution until the user responds.

    A ``checkpointer`` is required for the interrupt/resume mechanism
    to work – it persists the graph state so execution can resume
    after the user's answer is provided via ``Command(resume=...)``.

    Args:
        model: Language model for the supervisor. If None, uses default.
        pattern: Tool pattern to use. Options:
            - ``"tool_per_agent"``: Each subagent is a separate tool (default).
              Best for small, static agent lists. Provides fine-grained control.
            - ``"single_dispatch"``: Single ``task`` tool that dispatches by name.
              Best for large or dynamic agent registries. Simpler composition.
        custom_tools: Additional tools to add to the supervisor alongside
            the subagent tools.
        checkpointer: LangGraph checkpointer for persisting state. Required
            for interrupt/resume (HITL question) support.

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

    # Combine subagent tools with question_tool and any custom tools.
    # question_tool is a supervisor-level tool — the supervisor decides
    # when to ask the user a clarification question.  The supervisor's
    # question_handler node detects the ``__hitl__`` marker in the
    # ToolMessage and triggers interrupt() to pause execution.
    all_tools = [question_tool] + subagent_tools + (custom_tools or [])

    # Build the supervisor workflow using native StateGraph API.
    supervisor_prompt = _load_system_prompt('subagents_supervisor')
    model_with_tools = model.bind_tools(all_tools)

    async def supervisor_node(state: dict[str, Any]) -> dict[str, Any]:
        """Supervisor LLM node: call model with system prompt and history."""
        messages = [SystemMessage(content=supervisor_prompt), *state["messages"]]
        # Fix incomplete tool_call sequences (e.g. from a cancelled session)
        # before sending to the LLM to prevent 400 errors.
        messages = fix_incomplete_tool_calls(messages)
        response = await model_with_tools.ainvoke(messages)
        return {"messages": [response]}

    # Tool execution node using LangGraph prebuilt
    tool_node = ToolNode(all_tools)

    # Build the StateGraph
    # Topology: supervisor -> tools_condition -> tools / END
    #            tools -> question_handler -> supervisor
    # The question_handler intercepts HITL markers in tool results
    # and triggers interrupt() for human-in-the-loop questions.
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
# Workflow Runner
# ---------------------------------------------------------------------------


class SubagentsWorkflowRunner:
    """Runner for executing the Subagents workflow.

    This class provides a high-level interface for running the
    Supervisor-Worker subagents workflow.  Unlike the DAG workflow runner
    (``CodingWorkflowRunner``), this runner delegates all coordination
    decisions to the supervisor agent — there is no fixed pipeline.

    The supervisor dynamically decides:
    - Which subagent to call
    - What input to provide
    - How many iterations to perform
    - When to synthesize the final response

    Supports both blocking execution (``run``) and streaming execution
    (``stream_run``) for real-time TUI progress updates.

    Attributes:
        workflow: The compiled supervisor workflow.
        pattern: The tool pattern being used.
        max_iterations: Maximum fix-test cycles (informational hint).
    """

    def __init__(
        self,
        model: Any = None,
        pattern: str = "tool_per_agent",
        max_iterations: int = MAX_FIX_ITERATIONS,
        checkpointer: Any | None = None,
    ):
        """Initialize the Subagents workflow runner.

        Args:
            model: Language model. If None, uses default.
            pattern: Tool pattern (``"tool_per_agent"`` or ``"single_dispatch"``).
            max_iterations: Maximum fix-test cycles. This is informational —
                the supervisor agent decides the actual iteration count based
                on the situation, but is guided by the system prompt to not
                exceed this limit.
            checkpointer: LangGraph checkpointer for persisting state.
                Required for interrupt/resume (HITL question) support.
        """
        self.workflow = build_subagents_workflow(
            model=model, pattern=pattern, checkpointer=checkpointer,
        )
        self.pattern = pattern
        self.max_iterations = max_iterations
        self._checkpointer = checkpointer
        self._logger = logger.bind(runner="SubagentsWorkflowRunner")

    def _build_initial_state(
        self,
        user_request: str,
        user_id: str = "default",
        memory_context: str = "",
    ) -> dict[str, Any]:
        """Build the initial state for a workflow invocation.

        Args:
            user_request: The user's coding request.
            user_id: User identifier for memory isolation.
            memory_context: Context from long-term memory.

        Returns:
            Initial state dictionary compatible with SubagentsState.
        """
        message_content = user_request
        if memory_context:
            message_content = (
                f"## Memory Context\n{memory_context}\n\n"
                f"## User Request\n{user_request}"
            )

        return {
            "messages": [HumanMessage(content=message_content)],
            "todos": [],
            "memory_context": memory_context,
            "user_id": user_id,
            "parent_task": None,
            "subtasks": [],
            "worker_results": {},
            "coordination": CoordinationState(),
            "active_workers": set(),
            "shared_context": {},
            "subagent_history": [],
            "iteration_count": 0,
        }

    async def run(
        self,
        user_request: str,
        user_id: str = "default",
        memory_context: str = "",
        config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run the Subagents workflow for a user request (blocking).

        The supervisor agent will dynamically decide which subagents
        to call based on the nature of the request.  Complex requests
        may involve planning, coding, testing, and debugging; simple
        requests may be handled by a single subagent.

        Args:
            user_request: The user's coding request.
            user_id: User identifier for memory isolation.
            memory_context: Context from long-term memory.
            config: Additional LangGraph configuration.

        Returns:
            Final workflow state with results.
        """
        self._logger.info(
            "workflow_started",
            user_id=user_id,
            request_length=len(user_request),
            pattern=self.pattern,
        )

        initial_state = self._build_initial_state(
            user_request, user_id, memory_context,
        )

        try:
            final_state = await self.workflow.ainvoke(
                initial_state,
                config=config or {},
            )
            self._logger.info("workflow_completed")
            return final_state

        except Exception as e:
            self._logger.error("workflow_failed", error=str(e))
            raise

    async def stream_run(
        self,
        user_request: str,
        user_id: str = "default",
        memory_context: str = "",
        config: dict[str, Any] | None = None,
    ) -> Any:
        """Stream the Subagents workflow, yielding events.

        Uses ``astream(stream_mode=["messages", "updates"])`` to provide
        both token-by-token AI output (``messages`` events) and complete
        node outputs (``updates`` events).

        Yields tuples of ``(event_type, chunk)`` where:

        - ``("messages", (AIMessageChunk, metadata))`` — streaming token
          chunks from the LLM, suitable for real-time display.
        - ``("updates", {node_name: node_output})`` — complete node
          outputs (same format as the old ``stream_mode="updates"``),
          used for progress display and tool-call extraction.

        When the graph encounters a ``GraphInterrupt`` (from the
        ``question_handler`` node), the interrupt payload is yielded
        as a special ``updates`` chunk:

            ``("updates", {"__interrupt__": [Interrupt(value=payload, ...)]})``

        The caller (agent_controller) should detect this chunk,
        render a ``QuestionCard`` in the TUI, wait for the user's
        answer, and then call ``resume_run()`` to continue.

        Yields:
            Async generator of ``(event_type, chunk)`` tuples.
        """
        from langgraph.errors import GraphInterrupt

        self._logger.info(
            "workflow_stream_started",
            user_id=user_id,
            request_length=len(user_request),
            pattern=self.pattern,
        )

        initial_state = self._build_initial_state(
            user_request, user_id, memory_context,
        )

        # Track whether the interrupt was already yielded as a
        # regular stream chunk (LangGraph >= 1.0 does this).
        # If so, skip the exception handler to prevent duplicates.
        _interrupt_in_stream = False

        try:
            async for event_type, chunk in self.workflow.astream(
                initial_state,
                stream_mode=["messages", "updates"],
                config=config or {},
            ):
                if event_type == "updates" and isinstance(chunk, dict) and "__interrupt__" in chunk:
                    _interrupt_in_stream = True
                yield (event_type, chunk)
        except GraphInterrupt as e:
            if not _interrupt_in_stream:
                self._logger.info(
                    "hitl_interrupt_captured", interrupt_count=len(e.interrupts),
                )
                yield ("updates", {"__interrupt__": e.interrupts})

        self._logger.info("workflow_stream_completed")

    async def resume_run(
        self,
        thread_id: str,
        user_answer: str,
        config: dict[str, Any] | None = None,
    ) -> Any:
        """Resume the workflow after a HITL interrupt.

        After the user responds to a ``QuestionCard``, the TUI
        controller calls this method with the user's answer.
        It uses ``Command(resume=user_answer)`` to resume the
        graph from the interrupted state.

        Yields the same ``(event_type, chunk)`` tuples as
        ``stream_run`` (``messages`` + ``updates`` dual-stream).

        Args:
            thread_id: The thread_id used in the original stream_run
                (same as session_id in agent_controller).
            user_answer: The user's response to the HITL question.
            config: Additional LangGraph configuration.

        Yields:
            Async generator of ``(event_type, chunk)`` tuples.
        """
        from langgraph.types import Command
        from langgraph.errors import GraphInterrupt

        self._logger.info(
            "workflow_resume_started",
            thread_id=thread_id,
            answer_length=len(str(user_answer)),
        )

        resume_config = {
            "configurable": {"thread_id": thread_id},
            **(config or {}),
        }

        _interrupt_in_stream = False

        try:
            async for event_type, chunk in self.workflow.astream(
                Command(resume=user_answer),
                config=resume_config,
                stream_mode=["messages", "updates"],
            ):
                if event_type == "updates" and isinstance(chunk, dict) and "__interrupt__" in chunk:
                    _interrupt_in_stream = True
                yield (event_type, chunk)
        except GraphInterrupt as e:
            if not _interrupt_in_stream:
                self._logger.info(
                    "hitl_interrupt_captured_resume",
                    interrupt_count=len(e.interrupts),
                )
                yield ("updates", {"__interrupt__": e.interrupts})

        self._logger.info("workflow_resume_completed")

    def get_result(self, state: dict[str, Any]) -> str:
        """Extract the final response from workflow state.

        Looks for the last AI message in the conversation history,
        which is the supervisor's final synthesized response.

        Args:
            state: The final workflow state.

        Returns:
            The supervisor's final response string.
        """
        messages = state.get("messages", [])
        if messages:
            for msg in reversed(messages):
                if hasattr(msg, "type") and msg.type == "ai":
                    return str(msg.content)
                elif isinstance(msg, dict) and msg.get("type") == "ai":
                    return str(msg.get("content", ""))
        return "工作流执行完成，但未生成最终响应。"

    def get_summary(self, state: dict[str, Any]) -> dict[str, Any]:
        """Get a summary of the workflow execution.

        Args:
            state: The final workflow state.

        Returns:
            Summary dict with statistics.
        """
        messages = state.get("messages", [])
        tool_call_count = 0
        for msg in messages:
            if hasattr(msg, "type") and msg.type == "tool":
                tool_call_count += 1

        return {
            "total_messages": len(messages),
            "subagent_calls": tool_call_count,
            "pattern": self.pattern,
            "subagent_history": state.get("subagent_history", []),
            "iteration_count": state.get("iteration_count", 0),
        }


# ---------------------------------------------------------------------------
# Debug Function for LangGraph CLI
# ---------------------------------------------------------------------------


def create_subagents_for_debug(config: dict[str, Any]) -> Any:
    """Create a subagents workflow for LangGraph CLI debugging.

    This function is used by LangGraph CLI to load the workflow for
    visualization and interactive debugging.  It can be registered in
    ``langgraph.json`` alongside the existing workflow agent.

    Usage in ``langgraph.json``::

        {
            "graphs": {
                "subagents_agent": "mini_opencode.agents.subagents_workflow:create_subagents_for_debug"
            }
        }

    Args:
        config: Configuration dictionary from LangGraph CLI.

    Returns:
        Compiled supervisor agent ready for invocation.
    """
    from mini_opencode import project

    # Use the centralized project initialization
    # project module already handles PROJECT_ROOT env var on import

    # Build and return the subagents workflow
    return build_subagents_workflow()
