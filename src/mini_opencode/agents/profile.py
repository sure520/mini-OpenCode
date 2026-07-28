"""Agent profile definitions — static, reusable agent templates.

An :class:`AgentProfile` captures the *definition* of an agent (role, tool
set, model mode, prompt template, permission and context policies) separate
from its *runtime* (session state, memory, context pipeline — see
:mod:`mini_opencode.agents.session`).

This separation lets the same profile spawn multiple isolated runtime
sessions and supports role reuse / hot-switching, mirroring the
"Agent is a static template" philosophy.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RetrievalConfig:
    """Retrieval behaviour for a profile.

    Attributes:
        hybrid: Fuse multiple retrieval providers (BM25 + vector) via RRF.
        rrf_k: Reciprocal Rank Fusion constant.
        rerank: Apply a second-stage reranker over fused candidates.
        query_transform: Rewrite/expand the query (HyDE) before recall.
        top_k: Number of candidates to inject into context.
    """

    hybrid: bool = True
    rrf_k: int = 60
    rerank: bool = True
    query_transform: bool = False
    top_k: int = 5


@dataclass(frozen=True)
class ContextConfig:
    """Context-window management policy for a profile.

    Attributes:
        threshold_percent: Fraction of the context window that triggers
            compression.
        protect_first_n: Number of head messages always preserved.
        summary_target_ratio: Target ratio of the summary versus the
            compressed span.
        isolate_subagents: Give subagents their own isolated context
            (do not forward the parent's full message history).
    """

    threshold_percent: float = 0.50
    protect_first_n: int = 3
    summary_target_ratio: float = 0.20
    isolate_subagents: bool = True


@dataclass(frozen=True)
class AgentProfile:
    """Static definition of an agent.

    Attributes:
        name: Unique profile identifier.
        agent_mode: Mode used for model selection (coding/debugger/tester/manager).
        tool_names: Tool identifiers this profile is allowed to use. Names that
            are not registered in the tool map are silently skipped, so a
            profile may reference tools that are added in a later phase.
        prompt_template: Jinja2 template name for the system prompt.
        permission_mode: Tool guard mode — one of ``auto_approve_safe``,
            ``ask_sensitive``, ``deny_dangerous``.
        max_subagent_depth: Maximum subagent nesting depth.
        reflection_enabled: Whether the post-task reflection loop runs.
        retrieval: Retrieval configuration.
        context: Context-management configuration.
    """

    name: str
    agent_mode: str
    tool_names: tuple[str, ...]
    prompt_template: str = "coding_agent"
    permission_mode: str = "ask_sensitive"
    max_subagent_depth: int = 1
    reflection_enabled: bool = True
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    context: ContextConfig = field(default_factory=ContextConfig)


# Default builtin tool loadout shared by general-purpose profiles.
_BASE: tuple[str, ...] = (
    "bash", "edit", "read", "write", "grep", "ls", "tree",
    "web_search", "web_crawl", "todo_write", "get_today_date",
    "code_search", "plan_review",
)


PROFILES: dict[str, AgentProfile] = {
    "coding": AgentProfile(
        name="coding",
        agent_mode="coding",
        tool_names=_BASE,
    ),
    "debugger": AgentProfile(
        name="debugger",
        agent_mode="debugger",
        tool_names=("read", "edit", "grep", "ls", "bash", "code_search"),
    ),
    "tester": AgentProfile(
        name="tester",
        agent_mode="tester",
        tool_names=("bash", "read", "grep", "ls", "code_search"),
    ),
    "manager": AgentProfile(
        name="manager",
        agent_mode="manager",
        tool_names=_BASE,
        reflection_enabled=False,
    ),
}


def get_profile(name: str) -> AgentProfile:
    """Return the profile for ``name``, falling back to the coding profile.

    Args:
        name: Profile identifier (also used as the agent mode).

    Returns:
        The matching :class:`AgentProfile`, or the ``coding`` profile if the
        name is unknown.
    """
    return PROFILES.get(name, PROFILES["coding"])
