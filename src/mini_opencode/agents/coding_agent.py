from pathlib import Path
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import SummarizationMiddleware
from langchain.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver

from mini_opencode import project
from mini_opencode.agents.middleware import MemoryMiddleware
from mini_opencode.agents.subagents_workflow import _get_platform_info
from mini_opencode.config import get_config_section
from mini_opencode.logging_config import get_agent_logger
from mini_opencode.models import get_model_for_request
from mini_opencode.prompts import apply_prompt_template
from mini_opencode.prompts.templates.prompts import SUMMARY_TEMPLATE
from mini_opencode.services.memory.tiered_memory import TieredMemoryManager
from mini_opencode.services.memory_service import MemoryService
from mini_opencode.skills import load_skills
from mini_opencode.tools import (
    bash_tool,
    edit_tool,
    get_today_date_tool,
    grep_tool,
    ls_tool,
    read_tool,
    todo_write_tool,
    tree_tool,
    web_crawl_tool,
    web_search_tool,
    write_tool,
)

from .state import CodingAgentState

TOOL_MAP = {
    "bash": bash_tool,
    "edit": edit_tool,
    "get_today_date": get_today_date_tool,
    "grep": grep_tool,
    "ls": ls_tool,
    "read": read_tool,
    "todo_write": todo_write_tool,
    "tree": tree_tool,
    "web_crawl": web_crawl_tool,
    "web_search": web_search_tool,
    "write": write_tool,
}


def create_coding_agent(
    plugin_tools: list[BaseTool] | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    memory_service: MemoryService | None = None,
    tiered_memory: TieredMemoryManager | None = None,
    agent_mode: str = "coding",
    **kwargs: Any,
) -> Any:
    """Create a coding agent.

    Args:
        plugin_tools: Additional tools to add to the agent.
        checkpointer: Checkpointer to use for the agent.
        memory_service: Memory service for long-term memory operations.
        tiered_memory: Tiered memory manager for dynamic memory retrieval.
        agent_mode: Agent mode (coding, debugger, tester, manager).
        **kwargs: Additional keyword arguments to pass to the agent.

    Returns:
        The coding agent.
    """
    log = get_agent_logger()
    plugin_tools = plugin_tools or []

    # Initialize model - use gateway if enabled, otherwise legacy mode
    model = get_model_for_request(agent_mode=agent_mode, has_images=False)
    model_name = getattr(model, 'model_name', None) or getattr(model, 'model', None) or str(type(model).__name__)
    log.info("model_initialized", model=str(model_name), agent_mode=agent_mode)

    # Initialize memory service if not provided
    if memory_service is None:
        memory_enabled = get_config_section(['memory', 'enabled'])
        memory_enabled = memory_enabled if isinstance(memory_enabled, bool) else True
        memory_user_id = get_config_section(['memory', 'user_id'])
        memory_user_id = (
            memory_user_id if isinstance(memory_user_id, str) else 'default'
        )
        memory_service = MemoryService(
            enabled=memory_enabled, user_id=memory_user_id
        )

    # Initialize tools
    enabled_tools_config = get_config_section(["tools", "enabled"])
    if enabled_tools_config is not None and isinstance(enabled_tools_config, list):
        tools = [TOOL_MAP[name] for name in enabled_tools_config if name in TOOL_MAP]
        # Add todo_write_tool and get_today_date_tool if not enabled
        if "todo_write" not in enabled_tools_config:
            tools.append(todo_write_tool)
        if "get_today_date" not in enabled_tools_config:
            tools.append(get_today_date_tool)
    else:
        tools = [
            bash_tool,
            edit_tool,
            grep_tool,
            ls_tool,
            read_tool,
            get_today_date_tool,
            todo_write_tool,
            tree_tool,
            web_crawl_tool,
            web_search_tool,
            write_tool,
        ]

    tool_names = [t.name if hasattr(t, 'name') else str(t) for t in tools]
    plugin_tool_names = [t.name if hasattr(t, 'name') else str(t) for t in plugin_tools]
    log.info("tools_loaded", builtin_tools=tool_names, plugin_tools=plugin_tool_names)

    # Initialize system prompt
    skills_dir = Path(project.root_dir) / 'skills'
    skills = load_skills(skills_dir)
    skills_list_str = '\n'.join(
        [f'- {skill.name}: {skill.path}\n  {skill.description}' for skill in skills]
    )

    # Memory context is now dynamically injected by MemoryMiddleware
    # on each model call, so we pass an empty string to the template.
    system_prompt = apply_prompt_template(
        'coding_agent',
        PROJECT_ROOT=project.root_dir,
        SKILLS_PATH=str(skills_dir.absolute()),
        SKILLS_LIST=skills_list_str,
        PLATFORM=_get_platform_info(),
        MEMORY_CONTEXT='',
    )

    # Create memory middleware for message validation and state-based memory injection.
    # Memory retrieval now happens before agent invocation (see retrieve_memory_context).
    memory_middleware = MemoryMiddleware(
        tiered_memory=tiered_memory,
        memory_service=memory_service,
    )
    # TODO: Currently, the summarization model is hardcoded,
    # And support for passing in a custom summarization model will be provided later.
    summary_middleware = SummarizationMiddleware(
        model=model,
        trigger=("tokens", 200000),
        keep=("messages", 12),
        summary_prompt=SUMMARY_TEMPLATE,
    )

    agent = create_agent(
        model=model,
        tools=[
            *tools,
            *plugin_tools,
        ],
        system_prompt=system_prompt,
        state_schema=CodingAgentState,  # type: ignore
        checkpointer=checkpointer,
        middleware=[summary_middleware, memory_middleware],
        name='coding_agent',
        **kwargs,
    )

    # Attach memory service and middleware to agent for callers to use
    agent.memory_service = memory_service  # type: ignore
    agent.memory_middleware = memory_middleware  # type: ignore

    log.info("coding_agent_created", total_tools=len(tools) + len(plugin_tools))

    return agent


def create_coding_agent_for_debug(config: dict[str, Any]) -> Any:
    """Create a coding agent for debugging.

    Args:
        config: Configuration dictionary.

    Returns:
        The coding agent.
    """
    # Use the centralized project initialization
    # project module already handles PROJECT_ROOT env var on import
    return create_coding_agent(debug=True)
