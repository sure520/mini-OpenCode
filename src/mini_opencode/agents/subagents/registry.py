"""Subagent registry — single source of truth for subagent specifications.

Each subagent is defined by a SubagentSpec that captures:
- Its role/name
- The tools it has access to
- The prompt template to use
- Its recursion limit

This eliminates duplication between create_subagent_tools() and
create_dispatch_tools() by providing a centralized registry.
"""

from dataclasses import dataclass, field
from pathlib import Path

from langchain_core.tools import BaseTool, tool

from mini_opencode.tools import (
    bash_tool,
    code_search_tool,
    edit_tool,
    grep_tool,
    ls_tool,
    read_tool,
    todo_write_tool,
    tree_tool,
    web_crawl_tool,
    web_search_tool,
    write_tool,
)

from .state import SubagentName


@dataclass(frozen=True)
class SubagentSpec:
    """Specification for a single subagent.

    Attributes:
        name: Unique identifier for the subagent.
        graph_name: Name for the compiled StateGraph (visible in LangGraph Studio).
        tools: Tools available to this subagent.
        prompt_template: Name of the Jinja2 template for the system prompt.
        description: Human-readable description of the subagent's role.
        recursion_limit: Maximum graph transitions for this subagent.
        max_depth: Maximum subagent nesting depth this agent may spawn to
            (Phase 4.3 boundary; default 1 = leaf worker, cannot recurse).
        allowed_tools: Explicit tool-name allowlist enforced by the builder.
            Empty means "derive from ``tools``"; a non-empty set rejects any
            tool not listed (defence-in-depth).
    """

    name: SubagentName
    graph_name: str
    tools: list[BaseTool] = field(default_factory=list)
    prompt_template: str = ""
    description: str = ""
    recursion_limit: int = 50
    max_depth: int = 1
    allowed_tools: frozenset[str] = field(default_factory=frozenset)

    def effective_allowed_tools(self) -> frozenset[str]:
        """Return the enforced tool allowlist.

        Falls back to the names of the declared ``tools`` when no explicit
        ``allowed_tools`` set is configured, so the boundary is always defined.
        """
        if self.allowed_tools:
            return self.allowed_tools
        return frozenset(
            getattr(t, "name", "") for t in self.tools if getattr(t, "name", "")
        )


# ---------------------------------------------------------------------------
# Planner-specific tool (defined here to avoid circular imports)
# ---------------------------------------------------------------------------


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

    Args:
        path: Absolute path to the plan file (must end in .md).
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
        if not str(resolved).startswith(str(plans_resolved)):
            return (
                f"Error: Only plan files under {plans_dir} are allowed. "
                f"Got: {path}"
            )
        if resolved.suffix != ".md":
            return f"Error: Plan files must have .md extension. Got: {path}"
        resolved.parent.mkdir(parents=True, exist_ok=True)
        resolved.write_text(content, encoding="utf-8")
        return f"Plan file written at {resolved}."
    except Exception as e:
        return f"Error writing plan file: {e}"


# ---------------------------------------------------------------------------
# Subagent Specs Registry
# ---------------------------------------------------------------------------


def get_subagent_specs() -> dict[SubagentName, SubagentSpec]:
    """Build the subagent specifications registry.

    Returns a dict keyed by SubagentName with full SubagentSpec for each agent.
    """
    return {
        SubagentName.PLANNER: SubagentSpec(
            name=SubagentName.PLANNER,
            graph_name="planner_subagent",
            tools=[
                read_tool, grep_tool, tree_tool, ls_tool,
                bash_tool, web_search_tool, web_crawl_tool,
                todo_write_tool, write_plan_tool,
            ],
            prompt_template="workflow_planner",
            description="Analyze requests, create plans, write plan files (read-only for source code)",
            recursion_limit=15,
        ),
        SubagentName.EXPLORE: SubagentSpec(
            name=SubagentName.EXPLORE,
            graph_name="explore_subagent",
            tools=[
                read_tool, grep_tool, tree_tool, ls_tool,
                bash_tool, web_search_tool, web_crawl_tool, code_search_tool,
            ],
            prompt_template="workflow_explore",
            description=(
                "Explore codebase, search files and code patterns, gather "
                "information (read-only, no modifications)"
            ),
            recursion_limit=100,
        ),
        SubagentName.CODER: SubagentSpec(
            name=SubagentName.CODER,
            graph_name="coder_subagent",
            tools=[
                read_tool, write_tool, edit_tool,
                grep_tool, ls_tool, bash_tool, web_search_tool, code_search_tool,
            ],
            prompt_template="workflow_coder",
            description="Generate code, create files, implement features, modify existing code",
            recursion_limit=20,
        ),
        SubagentName.TESTER: SubagentSpec(
            name=SubagentName.TESTER,
            graph_name="tester_subagent",
            tools=[bash_tool, read_tool, grep_tool, ls_tool],
            prompt_template="workflow_tester",
            description="Run tests, validate code changes, verify implementations",
            recursion_limit=15,
        ),
        SubagentName.DEBUGGER: SubagentSpec(
            name=SubagentName.DEBUGGER,
            graph_name="debugger_subagent",
            tools=[read_tool, edit_tool, grep_tool, ls_tool, bash_tool],
            prompt_template="workflow_debugger",
            description="Analyze errors, fix bugs, debug failing tests, repair code",
            recursion_limit=20,
        ),
    }


def get_agent_descriptions() -> dict[str, str]:
    """Get a dict of agent name -> description for the list_agents tool."""
    return {
        spec.name.value: spec.description
        for spec in get_subagent_specs().values()
    }


# Convenience aliases (eagerly evaluated — safe since no circular deps remain)
SUBAGENT_SPECS: dict[SubagentName, SubagentSpec] = get_subagent_specs()
AGENT_DESCRIPTIONS: dict[str, str] = get_agent_descriptions()
