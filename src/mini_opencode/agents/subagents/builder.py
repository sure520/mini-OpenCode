"""Subagent graph builder and tool-creation patterns.

Contains:
- _build_subagent_graph: Build a ReAct-style subagent using native StateGraph.
- _load_system_prompt: Load system prompts from Jinja2 templates.
- create_subagent_tools: Tool-per-Agent pattern.
- create_dispatch_tools: Single Dispatch pattern.
"""

from pathlib import Path
from typing import Any

import structlog
from langchain_core.messages import SystemMessage, ToolMessage
from langchain_core.tools import BaseTool, tool
from langgraph.graph import END, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from mini_opencode.agents.middleware.message_validation import fix_incomplete_tool_calls
from mini_opencode.config import get_config_section
from mini_opencode.models import init_chat_model
from mini_opencode.platform_info import get_platform_info
from mini_opencode.prompts.template import apply_prompt_template
from mini_opencode.skills import load_skills

from .boundary import (
    boundary_error,
    depth_exceeded,
    filter_allowed_tools,
    make_subagent_semaphore,
)
from .isolation import build_isolated_input, summarize_subagent_output
from .registry import AGENT_DESCRIPTIONS, get_subagent_specs, write_plan_tool  # noqa: F401
from .state import SubagentName

logger = structlog.get_logger()


def _isolation_enabled() -> bool:
    """Whether subagent context isolation is on (default: True)."""
    flag = get_config_section(["agent", "subagents", "isolate_context"])
    return flag is not False

# Subagent trace saver (lazy import to keep module load clean)
_save_subagent_trace = None  # type: ignore[assignment]


def _ensure_trace_saver():
    """Lazily import save_subagent_trace to avoid circular deps."""
    global _save_subagent_trace
    if _save_subagent_trace is None:
        from mini_opencode.logging_config import save_subagent_trace as _func
        _save_subagent_trace = _func


MAX_FIX_ITERATIONS = 3


def _load_system_prompt(
    template_name: str,
    project_root: str | None = None,
    skills_list: str | None = None,
    memory_context: str = '',
) -> str:
    """Load a system prompt from template with project context.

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
        PLATFORM=get_platform_info(),
        MEMORY_CONTEXT=memory_context,
    )


def _build_subagent_graph(
    model: Any,
    tools: list[BaseTool],
    system_prompt: str,
    name: str,
) -> Any:
    """Build a ReAct-style subagent graph using native StateGraph API.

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

    graph_log = logger.bind(component="subagent_graph", name=name)
    graph_log.info("building_subagent_graph", tool_count=len(tools))

    subagent_log = get_subagent_logger(name.replace("_subagent", ""))

    graph = StateGraph(MessagesState)
    model_with_tools = model.bind_tools(tools)

    async def agent_node(state: dict[str, Any]) -> dict[str, Any]:
        """Call LLM with system prompt and conversation history."""
        messages = [SystemMessage(content=system_prompt), *state["messages"]]
        messages = fix_incomplete_tool_calls(messages)

        subagent_log.debug(
            "agent_node_llm_invoke",
            message_count=len(messages),
        )

        response = await model_with_tools.ainvoke(messages)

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

    raw_tool_node = ToolNode(tools)

    async def logging_tool_node(state: dict[str, Any]) -> dict[str, Any]:
        """Execute tools with logging of start/completion."""
        messages = state.get("messages", [])
        last_msg = messages[-1] if messages else None

        if last_msg and hasattr(last_msg, "tool_calls"):
            for tc in last_msg.tool_calls:
                tool_name = tc.get("name", "unknown")
                args = tc.get("args", {})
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
            subagent_log.error("tool_execution_failed", error=str(e))
            raise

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
# Tool per Agent Pattern
# ---------------------------------------------------------------------------


def _build_registry_graphs(model: Any) -> dict[str, Any]:
    """Build all subagent graphs from the registry.

    Args:
        model: Language model to use for all subagents.

    Returns:
        Dict mapping subagent name (str) to compiled graph.
    """
    specs = get_subagent_specs()
    graphs: dict[str, Any] = {}
    for spec in specs.values():
        prompt = _load_system_prompt(spec.prompt_template)
        # Boundary (Phase 4.3): a subagent may only wield the tools its spec
        # permits; over-privileged tools are dropped before the graph is built.
        allowed = filter_allowed_tools(list(spec.tools), spec.effective_allowed_tools())
        graphs[spec.name.value] = _build_subagent_graph(
            model=model,
            tools=allowed,
            system_prompt=prompt,
            name=spec.graph_name,
        )
    return graphs


def create_subagent_tools(model: Any = None) -> list[BaseTool]:
    """Create subagent tools using the 'Tool per Agent' pattern.

    Each subagent is a native StateGraph agent wrapped as a tool.
    The supervisor can call these tools to delegate work to specialized agents.

    Args:
        model: Language model to use. If None, initializes default model.

    Returns:
        List of subagent tools for the supervisor.
    """
    model = model or init_chat_model()
    graphs = _build_registry_graphs(model)
    specs = get_subagent_specs()

    # Boundary (Phase 4.3): cap concurrent subagent execution (default 1).
    semaphore = make_subagent_semaphore()

    subagent_tools: list[BaseTool] = []

    for spec in specs.values():
        agent_graph = graphs[spec.name.value]
        recursion_limit = spec.recursion_limit
        max_depth = spec.max_depth

        @tool(
            f"call_{spec.name.value}_agent" if spec.name != SubagentName.PLANNER else "plan_task",
            description=f"Invoke the {spec.name.value.capitalize()} subagent. {spec.description}",
        )
        async def _invoke_subagent(
            query: str,
            _graph=agent_graph,
            _name=spec.name.value,
            _limit=recursion_limit,
            _max_depth=max_depth,
        ) -> str:
            log = logger.bind(subagent=_name)
            # Depth boundary: the supervisor runs at depth 0; a leaf worker
            # (max_depth=1) may be spawned but must not recurse further.
            if depth_exceeded(0, _max_depth):
                log.warning("subagent_depth_blocked", max_depth=_max_depth)
                return boundary_error(_name, 0, _max_depth)
            log.info(f"{_name}_invoked", query_length=len(query))
            try:
                async with semaphore:
                    result = await _graph.ainvoke(
                        build_isolated_input(query),
                        config={"recursion_limit": _limit},
                    )
                _ensure_trace_saver()
                if _save_subagent_trace:
                    _save_subagent_trace(_name, result["messages"])
                output = str(result["messages"][-1].content)
                if _isolation_enabled():
                    output = summarize_subagent_output(_name, output)
                log.info(f"{_name}_completed", output_length=len(output))
                return output
            except Exception as e:
                log.error(f"{_name}_failed", error=str(e))
                return f"{_name.capitalize()} agent failed: {str(e)}"

        subagent_tools.append(_invoke_subagent)

    return subagent_tools


def create_dispatch_tools(model: Any = None) -> list[BaseTool]:
    """Create tools using the 'Single Dispatch Tool' pattern.

    A single ``task`` tool dispatches to any registered subagent by name.
    Includes a ``list_agents`` discovery tool.

    Args:
        model: Language model to use. If None, initializes default model.

    Returns:
        List containing the task dispatch tool and list_agents tool.
    """
    model = model or init_chat_model()
    graphs = _build_registry_graphs(model)
    specs = get_subagent_specs()

    # Boundary (Phase 4.3): cap concurrent subagent execution (default 1).
    semaphore = make_subagent_semaphore()

    @tool
    async def list_agents(query: str = "") -> str:
        """List available subagents, optionally filtered by query.

        Args:
            query: Optional search query to filter agents.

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

        Available agents: planner, explore, coder, tester, debugger.

        Args:
            agent_name: Name of the subagent to invoke.
            description: Clear description of the task.

        Returns:
            Subagent's output result.
        """
        log = logger.bind(subagent=agent_name.value, dispatch="single")
        log.info("dispatching_task", description_length=len(description))

        agent = graphs.get(agent_name.value)
        if not agent:
            available = ", ".join(graphs.keys())
            return (
                f"Unknown agent: {agent_name.value}. "
                f"Available agents: {available}. "
                f"Use list_agents to see all available agents."
            )

        try:
            spec = specs[agent_name]
            recursion_limit = spec.recursion_limit
            # Depth boundary: block spawns that would exceed the spec's depth.
            if depth_exceeded(0, spec.max_depth):
                log.warning("subagent_depth_blocked", max_depth=spec.max_depth)
                return boundary_error(agent_name.value, 0, spec.max_depth)
            async with semaphore:
                result = await agent.ainvoke(
                    build_isolated_input(description),
                    config={"recursion_limit": recursion_limit},
                )
            _ensure_trace_saver()
            if _save_subagent_trace:
                _save_subagent_trace(agent_name.value, result["messages"])
            output = str(result["messages"][-1].content)
            if _isolation_enabled():
                output = summarize_subagent_output(agent_name.value, output)
            log.info("subagent_completed", agent=agent_name.value)
            return output
        except Exception as e:
            log.error("subagent_failed", agent=agent_name.value, error=str(e))
            return f"Subagent '{agent_name.value}' failed: {str(e)}"

    return [list_agents, task]
