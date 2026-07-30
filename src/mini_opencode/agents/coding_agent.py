from pathlib import Path
from typing import Any

from langchain.agents import create_agent as _lc_create_agent
from langchain.agents.middleware import SummarizationMiddleware
from langchain.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver

from mini_opencode import project
from mini_opencode.agents.intent.tool_intent import ToolIntentClassifier
from mini_opencode.agents.middleware import (
    MemoryMiddleware,
    MessageValidationMiddleware,
    ReflectionMiddleware,
    build_middleware_stack,
    collect_middleware_tools,
)
from mini_opencode.agents.middleware.tool_guard import (
    ToolGuardMiddleware,
    register_builtin_policies,
)
from mini_opencode.agents.middleware.tool_result_offload import (
    ToolResultOffloadMiddleware,
    is_offload_enabled,
)
from mini_opencode.agents.planning import plan_review_tool
from mini_opencode.agents.profile import (
    AgentProfile,
    HarnessProfile,
    get_profile,
    normalize_model_spec,
    resolve_harness_profile,
)
from mini_opencode.agents.session import AgentSession
from mini_opencode.platform_info import get_platform_info
from mini_opencode.config import get_config_section
from mini_opencode.logging_config import get_agent_logger
from mini_opencode.models import get_model_for_request
from mini_opencode.prompts import apply_prompt_template
from mini_opencode.prompts.templates.prompts import SUMMARY_TEMPLATE
from mini_opencode.services.context_pipeline import build_default_pipeline
from mini_opencode.services.context_window import resolve_context_window
from mini_opencode.services.memory.compressor import ContextCompressor
from mini_opencode.services.memory.manager import MemoryManager
from mini_opencode.services.memory.tiered_memory import TieredMemoryManager
from mini_opencode.services.memory_service import MemoryService
from mini_opencode.services.session_manager import SessionManager
from mini_opencode.skills import load_skills
from mini_opencode.tools import (
    bash_tool,
    code_search_tool,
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
    "code_search": code_search_tool,
    "edit": edit_tool,
    "get_today_date": get_today_date_tool,
    "grep": grep_tool,
    "ls": ls_tool,
    "plan_review": plan_review_tool,
    "read": read_tool,
    "todo_write": todo_write_tool,
    "tree": tree_tool,
    "web_crawl": web_crawl_tool,
    "web_search": web_search_tool,
    "write": write_tool,
}


def _resolve_tools(profile: AgentProfile) -> list[BaseTool]:
    """Resolve a profile's tool names to tool objects.

    The profile declares the *allowed* tool set. When ``tools.enabled`` is
    configured it acts as a global filter (``todo_write`` and
    ``get_today_date`` are always permitted). Tool names not present in
    :data:`TOOL_MAP` are skipped, so a profile may reference tools that are
    registered in a later phase (e.g. ``code_search``).

    Args:
        profile: The active agent profile.

    Returns:
        The resolved list of builtin tools.
    """
    names = list(profile.tool_names)
    enabled = get_config_section(["tools", "enabled"])
    if isinstance(enabled, list):
        allowed = set(enabled) | {"todo_write", "get_today_date"}
        names = [n for n in names if n in allowed]
    return [TOOL_MAP[n] for n in names if n in TOOL_MAP]


def _apply_harness_to_tools(
    tools: list[BaseTool], harness: HarnessProfile
) -> list[BaseTool]:
    """Apply harness tool exclusions and description overrides.

    Overridden tools are copied so the global TOOL_MAP singletons stay
    untouched across agents.
    """
    result: list[BaseTool] = []
    for tool in tools:
        name = getattr(tool, "name", None)
        if name in harness.excluded_tools:
            continue
        override = harness.tool_description_overrides.get(name or "")
        if override:
            tool = tool.model_copy(update={"description": override})
        result.append(tool)
    return result


def _apply_harness_to_middleware(
    middleware: list[Any], harness: HarnessProfile
) -> list[Any]:
    """Strip harness-excluded middleware from the assembled stack by name."""
    excluded = harness.excluded_middleware_names()
    if not excluded:
        return middleware
    return [
        mw for mw in middleware
        if getattr(mw, "name", type(mw).__name__) not in excluded
    ]


def create_agent(
    profile: AgentProfile,
    session: AgentSession,
    *,
    plugin_tools: list[BaseTool] | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    session_manager: SessionManager | None = None,
    custom_middleware: list[Any] | None = None,
    **kwargs: Any,
) -> Any:
    """Create a runnable agent from a static profile and a runtime session.

    Args:
        profile: The static agent definition (role, tools, prompt, policies).
        session: The runtime container (memory manager, governor, tracker).
        plugin_tools: Additional tools (e.g. MCP tools) to append.
        checkpointer: LangGraph checkpointer for state persistence.
        session_manager: Session manager for pre-compression archiving.
        custom_middleware: User middleware merged into the base layer by name
            (same-name replaces in place, new names append before the tail).
        **kwargs: Extra keyword arguments forwarded to LangGraph's
            ``create_agent``.

    Returns:
        The compiled coding agent.
    """
    log = get_agent_logger()
    plugin_tools = plugin_tools or []

    # Bootstrap Profile registries (built-ins + entry points + config) once.
    from mini_opencode.profiles import initialize_profiles

    initialize_profiles()

    # Model — selected by the profile's agent mode.
    model = get_model_for_request(agent_mode=profile.agent_mode, has_images=False)
    model_name = (
        getattr(model, "model_name", None)
        or getattr(model, "model", None)
        or str(type(model).__name__)
    )
    log.info("model_initialized", model=str(model_name), agent_mode=profile.agent_mode)

    # HarnessProfile — 按模型自动匹配运行时行为（prompt/工具/中间件增减）。
    # 非 gateway 路径下 model_name 是裸模型名，必须传入 config 的 provider
    # 才能命中 provider 级注册（如 register_harness_profile("deepseek", ...)）。
    chat_settings = get_config_section(["models", "chat_model"]) or {}
    provider = chat_settings.get("type") if isinstance(chat_settings, dict) else None
    harness = resolve_harness_profile(
        normalize_model_spec(str(model_name), provider=provider)
    )

    memory_manager = session.memory_manager

    # Context compressor — driven by the profile's context policy.
    context_length = resolve_context_window(str(model_name))
    compressor = ContextCompressor(
        context_length=context_length,
        threshold_percent=profile.context.threshold_percent,
        protect_first_n=profile.context.protect_first_n,
        summary_target_ratio=profile.context.summary_target_ratio,
    )

    # Tools resolved from the profile, then filtered/overridden by the harness.
    tools = _apply_harness_to_tools(_resolve_tools(profile), harness)
    tool_names = [t.name if hasattr(t, "name") else str(t) for t in tools]
    plugin_tool_names = [t.name if hasattr(t, "name") else str(t) for t in plugin_tools]
    log.info("tools_loaded", builtin_tools=tool_names, plugin_tools=plugin_tool_names)

    # System prompt.
    skills_dir = Path(project.root_dir) / "skills"
    skills = load_skills(skills_dir)
    skills_list_str = "\n".join(
        [f"- {skill.name}: {skill.path}\n  {skill.description}" for skill in skills]
    )
    system_prompt = apply_prompt_template(
        profile.prompt_template,
        PROJECT_ROOT=project.root_dir,
        SKILLS_PATH=str(skills_dir.absolute()),
        SKILLS_LIST=skills_list_str,
        PLATFORM=get_platform_info(),
        MEMORY_CONTEXT="",
    )
    # HarnessProfile prompt overlay（base 替换 / suffix 追加）
    system_prompt = harness.apply_prompt(system_prompt)

    # Memory middleware (thin delegation to MemoryManager).
    # Wrap compression + archive + memory prefetch into the staged
    # ContextPipeline (Phase 2) and drive the middleware through it.
    context_pipeline = build_default_pipeline(
        compressor=compressor,
        memory_manager=memory_manager,
        session_manager=session_manager,
    )
    session.context_pipeline = context_pipeline
    memory_middleware = MemoryMiddleware(
        memory_manager=memory_manager,
        compressor=compressor,
        session_manager=session_manager,
        pipeline=context_pipeline,
    )

    # Summarization middleware (kept for backward compat; compressor is primary).
    summary_middleware = SummarizationMiddleware(
        model=model,
        trigger=("tokens", 200000),
        keep=("messages", 12),
        summary_prompt=SUMMARY_TEMPLATE,
    )

    # Tool guard middleware — tiered permission enforcement + HITL + audit.
    # Sits closest to tool execution (last in the middleware list). Its mode
    # comes from config when set, otherwise from the profile.
    register_builtin_policies(session.governor)
    perm_cfg = get_config_section(["agent", "permission_mode"])
    permission_mode = perm_cfg if isinstance(perm_cfg, str) else profile.permission_mode
    tool_guard = ToolGuardMiddleware(
        classifier=ToolIntentClassifier(),
        governor=session.governor,
        mode=permission_mode,
    )

    # Reflection middleware (Phase 4.2) — post-task Reflexion into long-term
    # memory. Gated by ``profile.reflection_enabled``, overridable by
    # ``agent.reflection_enabled`` in config (one-line ablation switch). Its
    # ``aafter_agent`` side effect runs regardless of ordering, so it precedes
    # the tool guard (which must stay closest to tool execution).
    refl_cfg = get_config_section(["agent", "reflection_enabled"])
    reflection_on = refl_cfg if isinstance(refl_cfg, bool) else profile.reflection_enabled

    # Base layer: infrastructure middleware in fixed order.
    core_mws: list[Any] = [
        summary_middleware,
        memory_middleware,
        MessageValidationMiddleware(),
    ]

    # Tail layer: policy & safety middleware, always last. The tool-result
    # offload sits just outside the tool guard so it observes the final tool
    # result and can shrink oversized outputs before they enter the context
    # window; the guard stays closest to execution.
    tail_mws: list[Any] = []
    if reflection_on:
        tail_mws.append(ReflectionMiddleware(memory_manager, enabled=True))
    if is_offload_enabled():
        tail_mws.append(ToolResultOffloadMiddleware())
    tail_mws.append(tool_guard)

    # 用户/Harness 中间件合并后组装，再按 harness 排除名单过滤全栈
    harness_mws = harness.materialize_extra_middleware()
    merged_custom = [*harness_mws, *(custom_middleware or [])]
    middleware = build_middleware_stack(core_mws, merged_custom, tail_mws)
    middleware = _apply_harness_to_middleware(middleware, harness)

    # Middleware-contributed tools (native `tools` attribute) are collected by
    # LangChain's create_agent factory; log them here for observability.
    contributed_tools = collect_middleware_tools(middleware)
    if contributed_tools:
        log.info(
            "middleware_tools_contributed",
            tools=[getattr(t, "name", str(t)) for t in contributed_tools],
        )

    agent = _lc_create_agent(
        model=model,
        tools=[*tools, *plugin_tools],
        system_prompt=system_prompt,
        state_schema=CodingAgentState,  # type: ignore
        checkpointer=checkpointer,
        middleware=middleware,
        name="coding_agent",
        **kwargs,
    )

    # Attach runtime handles for callers to use.
    agent.memory_middleware = memory_middleware  # type: ignore
    agent.memory_manager = memory_manager  # type: ignore
    agent.agent_session = session  # type: ignore
    agent.agent_profile = profile  # type: ignore
    agent.model = model  # type: ignore
    agent.model_name = str(model_name)  # type: ignore

    log.info("coding_agent_created", total_tools=len(tools) + len(plugin_tools))
    return agent


def create_coding_agent(
    plugin_tools: list[BaseTool] | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    memory_service: MemoryService | None = None,
    tiered_memory: TieredMemoryManager | None = None,
    memory_manager: MemoryManager | None = None,
    session_manager: SessionManager | None = None,
    agent_mode: str = "coding",
    **kwargs: Any,
) -> Any:
    """Create a coding agent.

    Backward-compatible entry point. Builds an :class:`AgentProfile` from
    ``agent_mode`` and an :class:`AgentSession`, then delegates to
    :func:`create_agent`.

    Args:
        plugin_tools: Additional tools to add to the agent.
        checkpointer: Checkpointer to use for the agent.
        memory_service: Legacy memory service (attached for callers).
        tiered_memory: Deprecated — accepted for compat, ignored with a
            DeprecationWarning. Use ``memory_manager`` instead.
        memory_manager: New MemoryManager orchestrator (preferred).
        session_manager: Session manager for pre-compression archiving.
        agent_mode: Agent mode (coding, debugger, tester, manager).
        **kwargs: Additional keyword arguments passed to the agent.

    Returns:
        The coding agent.
    """
    if tiered_memory is not None:
        import warnings

        warnings.warn(
            "create_coding_agent(tiered_memory=...) is deprecated and ignored; "
            "pass memory_manager instead.",
            DeprecationWarning,
            stacklevel=2,
        )
    profile = get_profile(agent_mode)
    session = AgentSession.create(profile, memory_manager=memory_manager)
    agent = create_agent(
        profile,
        session,
        plugin_tools=plugin_tools,
        checkpointer=checkpointer,
        session_manager=session_manager,
        **kwargs,
    )
    # Legacy handle attached for existing callers.
    agent.memory_service = memory_service  # type: ignore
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
