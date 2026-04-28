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
   supervisor, not to the user. The supervisor synthesizes and presents
   the final response to the user.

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

## Tool Patterns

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
from pathlib import Path
from typing import Any

import structlog
from langchain.agents import create_agent
from langchain_core.messages import HumanMessage
from langchain_core.tools import BaseTool, tool

from mini_opencode.agents.state import MultiAgentState
from mini_opencode.agents.types import CoordinationState
from mini_opencode.agents.workers import ManagerAgent
from mini_opencode.models import init_chat_model
from mini_opencode.prompts.template import apply_prompt_template
from mini_opencode.skills import load_skills
from mini_opencode.tools import (
    bash_tool,
    edit_tool,
    grep_tool,
    ls_tool,
    read_tool,
    write_tool,
)

logger = structlog.get_logger()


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
        MEMORY_CONTEXT=memory_context,
    )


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
    """

    subagent_history: list[dict[str, Any]]
    iteration_count: int


# ---------------------------------------------------------------------------
# Tool per Agent Pattern
# ---------------------------------------------------------------------------
# Each subagent is exposed as a separate tool. The supervisor sees each
# subagent as a distinct capability with a descriptive name and description.
# This is the recommended pattern for small, static agent lists (< 10 agents)
# as described in LangGraph docs.


def create_subagent_tools(model: Any = None) -> list[BaseTool]:
    """Create subagent tools using the 'Tool per Agent' pattern.

    Each subagent is a full LangGraph agent (created via ``create_agent``)
    wrapped as a tool.  The supervisor can call these tools to delegate work
    to specialized agents.  Subagent invocations start with fresh state,
    providing context isolation.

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

    # --- Planner Tool ---
    # The planner uses ManagerAgent for task decomposition.
    # Unlike other subagents, it doesn't need code tools — it only
    # reasons about task structure and outputs a plan.
    @tool(
        "plan_task",
        description=(
            "Analyze a coding request and decompose it into structured subtasks. "
            "Use this when you need to break down a complex request into smaller, "
            "manageable tasks with clear types (coder/tester/debugger) and dependencies."
        ),
    )
    async def plan_task(query: str) -> str:
        """Decompose a coding request into subtasks.

        Args:
            query: The coding request or task description to plan.

        Returns:
            Structured task plan with subtasks and execution order.
        """
        log = logger.bind(subagent="planner")
        log.info("planner_invoked", query_length=len(query))

        manager = ManagerAgent(model=model)
        try:
            plan = await manager.decompose_task(query)

            # Format plan as readable text for the supervisor
            subtask_lines: list[str] = []
            for i, subtask in enumerate(plan.subtasks, 1):
                deps = (
                    f" (depends on: {', '.join(subtask.dependencies)})"
                    if subtask.dependencies
                    else ""
                )
                subtask_lines.append(
                    f"{i}. [{subtask.task_type.value.upper()}] "
                    f"{subtask.description}{deps}"
                )

            execution_info = ""
            if plan.execution_order:
                execution_info = f"\n\nExecution order: {plan.execution_order}"

            result = (
                f"## Task Plan\n\n"
                f"**Parent Task**: {plan.parent_task.original_request}\n\n"
                f"### Subtasks ({len(plan.subtasks)} total)\n"
                + "\n".join(subtask_lines)
                + execution_info
            )

            log.info("planner_completed", subtask_count=len(plan.subtasks))
            return result

        except Exception as e:
            log.error("planner_failed", error=str(e))
            return f"Planning failed: {str(e)}. Proceed with the task directly."

    # --- Coder Subagent ---
    # The coder is a full LangGraph agent with code editing tools.
    # It runs in its own context window (stateless invocation).
    coder_agent = create_agent(
        model=model,
        tools=[read_tool, write_tool, edit_tool, grep_tool, ls_tool],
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
            )
            output = result["messages"][-1].content
            log.info("coder_completed", output_length=len(str(output)))
            return str(output)

        except Exception as e:
            log.error("coder_failed", error=str(e))
            return f"Coder agent failed: {str(e)}"

    # --- Tester Subagent ---
    # The tester is a full LangGraph agent with test execution tools.
    tester_agent = create_agent(
        model=model,
        tools=[bash_tool, read_tool, grep_tool],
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
            )
            output = result["messages"][-1].content
            log.info("tester_completed", output_length=len(str(output)))
            return str(output)

        except Exception as e:
            log.error("tester_failed", error=str(e))
            return f"Tester agent failed: {str(e)}"

    # --- Debugger Subagent ---
    # The debugger is a full LangGraph agent with code analysis and fixing tools.
    debugger_agent = create_agent(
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
            )
            output = result["messages"][-1].content
            log.info("debugger_completed", output_length=len(str(output)))
            return str(output)

        except Exception as e:
            log.error("debugger_failed", error=str(e))
            return f"Debugger agent failed: {str(e)}"

    return [plan_task, call_coder_agent, call_tester_agent, call_debugger_agent]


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
    CODER = "coder"
    TESTER = "tester"
    DEBUGGER = "debugger"


# Registry of subagent descriptions used by both the dispatch tool and
# the list_agents discovery tool.
AGENT_DESCRIPTIONS: dict[str, str] = {
    "planner": "Analyze and decompose coding requests into structured subtasks",
    "coder": "Generate code, create files, implement features, modify existing code",
    "tester": "Run tests, validate code changes, verify implementations",
    "debugger": "Analyze errors, fix bugs, debug failing tests, repair code",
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
    # Each subagent is a full LangGraph agent that runs in its own context.
    subagents: dict[str, Any] = {
        "planner": create_agent(
            model=model,
            tools=[],
            system_prompt=_load_system_prompt('workflow_planner'),
            name='planner_subagent',
        ),
        "coder": create_agent(
            model=model,
            tools=[read_tool, write_tool, edit_tool, grep_tool, ls_tool],
            system_prompt=_load_system_prompt('workflow_coder'),
            name='coder_subagent',
        ),
        "tester": create_agent(
            model=model,
            tools=[bash_tool, read_tool, grep_tool],
            system_prompt=_load_system_prompt('workflow_tester'),
            name='tester_subagent',
        ),
        "debugger": create_agent(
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
        - planner: Analyze and decompose coding requests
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
            result = await agent.ainvoke(
                {"messages": [HumanMessage(content=description)]},
            )
            output = result["messages"][-1].content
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
) -> Any:
    """Build the Subagents workflow with a supervisor agent.

    Creates a supervisor agent that coordinates specialized subagents
    by calling them as tools.  The supervisor has full control over which
    subagent to invoke and how to combine their results.

    This is the main entry point for creating a subagents workflow.
    The returned compiled graph can be invoked directly or used with
    LangGraph CLI for debugging.

    Args:
        model: Language model for the supervisor. If None, uses default.
        pattern: Tool pattern to use. Options:
            - ``"tool_per_agent"``: Each subagent is a separate tool (default).
              Best for small, static agent lists. Provides fine-grained control.
            - ``"single_dispatch"``: Single ``task`` tool that dispatches by name.
              Best for large or dynamic agent registries. Simpler composition.
        custom_tools: Additional tools to add to the supervisor alongside
            the subagent tools.

    Returns:
        Compiled LangGraph supervisor agent ready for invocation.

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

    # Combine subagent tools with any custom tools
    all_tools = subagent_tools + (custom_tools or [])

    # Create the supervisor agent.
    # The supervisor is a full ReAct-style LangGraph agent that:
    # 1. Receives the user's request
    # 2. Decides which subagent tool(s) to call
    # 3. Waits for subagent results
    # 4. Decides next steps based on results
    # 5. Synthesizes the final response
    supervisor = create_agent(
        model=model,
        tools=all_tools,
        system_prompt=_load_system_prompt('subagents_supervisor'),
        state_schema=SubagentsState,
        name='supervisor_agent',
    )

    log.info(
        "subagents_workflow_built",
        pattern=pattern,
        tool_count=len(all_tools),
    )

    return supervisor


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

    Attributes:
        workflow: The compiled supervisor agent.
        pattern: The tool pattern being used.
        max_iterations: Maximum fix-test cycles (informational hint).
    """

    def __init__(
        self,
        model: Any = None,
        pattern: str = "tool_per_agent",
        max_iterations: int = MAX_FIX_ITERATIONS,
    ):
        """Initialize the Subagents workflow runner.

        Args:
            model: Language model. If None, uses default.
            pattern: Tool pattern (``"tool_per_agent"`` or ``"single_dispatch"``).
            max_iterations: Maximum fix-test cycles. This is informational —
                the supervisor agent decides the actual iteration count based
                on the situation, but is guided by the system prompt to not
                exceed this limit.
        """
        self.workflow = build_subagents_workflow(model=model, pattern=pattern)
        self.pattern = pattern
        self.max_iterations = max_iterations
        self._logger = logger.bind(runner="SubagentsWorkflowRunner")

    async def run(
        self,
        user_request: str,
        user_id: str = "default",
        memory_context: str = "",
        config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run the Subagents workflow for a user request.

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

        # Build the user message with optional memory context
        message_content = user_request
        if memory_context:
            message_content = (
                f"## Memory Context\n{memory_context}\n\n"
                f"## User Request\n{user_request}"
            )

        # Create initial state compatible with SubagentsState
        initial_state: dict[str, Any] = {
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

        # Run the supervisor agent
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
