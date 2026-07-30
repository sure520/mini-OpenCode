"""Agent profile definitions — static, reusable agent templates.

An :class:`AgentProfile` captures the *definition* of an agent (role, tool
set, model mode, prompt template, permission and context policies) separate
from its *runtime* (session state, memory, context pipeline — see
:mod:`mini_opencode.agents.session`).

This separation lets the same profile spawn multiple isolated runtime
sessions and supports role reuse / hot-switching, mirroring the
"Agent is a static template" philosophy.

P1 adds the harness layer (aligned with deepagents harness profiles):
:class:`HarnessProfile` tunes *runtime* behavior per provider/model — prompt
assembly, tool visibility, middleware add/remove — after the chat model has
been constructed, orthogonal to
:class:`mini_opencode.models.provider_profile.ProviderProfile` which controls
the model-construction phase.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import structlog

from mini_opencode.profiles.keys import validate_profile_key

if TYPE_CHECKING:
    from langchain.agents.middleware.types import AgentMiddleware

logger = structlog.get_logger()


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


# ====================================================================
# HarnessProfile — per-provider/model runtime behavior (P1, aligned
# with deepagents harness_profiles.py)
# ====================================================================

# 必需脚手架中间件：承担权限执行，不允许通过 excluded_middleware 剔除
_REQUIRED_MIDDLEWARE_NAMES: frozenset[str] = frozenset({"ToolGuardMiddleware"})


def _validate_excluded_middleware_entry(entry: Any) -> None:
    """Reject malformed or scaffolding-removing exclusion entries at construction."""
    if isinstance(entry, str):
        if not entry or entry.isspace():
            raise ValueError("excluded_middleware entries must be non-empty strings")
        if ":" in entry:
            raise ValueError(
                f"excluded_middleware entry {entry!r} must be a plain middleware "
                "name; class-path entries are not supported"
            )
        if entry.startswith("_"):
            raise ValueError(
                f"excluded_middleware entry {entry!r} cannot start with '_'"
            )
        name = entry
    elif isinstance(entry, type):
        name = entry.__name__
    else:
        raise TypeError(
            f"excluded_middleware entries must be middleware classes or name "
            f"strings, got {type(entry).__name__}"
        )
    if name in _REQUIRED_MIDDLEWARE_NAMES:
        raise ValueError(
            f"required scaffolding cannot be excluded: {name!r} "
            "(use excluded_tools for per-tool visibility instead)"
        )


@dataclass(frozen=True)
class HarnessProfile:
    """Runtime configuration applied per provider/model after model construction.

    Attributes:
        base_system_prompt: Replaces the assembled base system prompt when set.
        system_prompt_suffix: Appended after the base prompt (model tuning text).
        tool_description_overrides: Per-tool description replacements by name.
        excluded_tools: Tool names removed from the visible tool set.
        excluded_middleware: Middleware (class or ``.name`` string) stripped
            from the assembled stack. Required scaffolding is rejected.
        extra_middleware: Middleware appended to the stack — a static sequence
            or a zero-arg factory (runtime-only, not serializable).
    """

    base_system_prompt: str | None = None
    system_prompt_suffix: str | None = None
    tool_description_overrides: Mapping[str, str] = field(default_factory=dict)
    excluded_tools: frozenset[str] = frozenset()
    excluded_middleware: frozenset[Any] = frozenset()
    extra_middleware: Sequence[AgentMiddleware] | Callable[[], Sequence[AgentMiddleware]] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.tool_description_overrides, MappingProxyType):
            object.__setattr__(
                self,
                "tool_description_overrides",
                MappingProxyType(dict(self.tool_description_overrides)),
            )
        extra = self.extra_middleware
        if not callable(extra) and not isinstance(extra, tuple):
            object.__setattr__(self, "extra_middleware", tuple(extra))
        for entry in self.excluded_middleware:
            _validate_excluded_middleware_entry(entry)

    def materialize_extra_middleware(self) -> list[AgentMiddleware]:
        """Return a fresh list of extra middleware, invoking the factory if set."""
        extra = self.extra_middleware
        if callable(extra):
            return list(extra())
        return list(extra)

    def excluded_middleware_names(self) -> frozenset[str]:
        """Normalize exclusion entries (class or string) to name strings."""
        names = set()
        for entry in self.excluded_middleware:
            names.add(entry if isinstance(entry, str) else entry.__name__)
        return frozenset(names)

    def apply_prompt(self, base_prompt: str) -> str:
        """Apply this profile's prompt overlay to ``base_prompt``.

        ``base_system_prompt`` replaces the base outright when set;
        ``system_prompt_suffix`` is appended with a blank-line separator.
        """
        prompt = (
            self.base_system_prompt
            if self.base_system_prompt is not None
            else base_prompt
        )
        if self.system_prompt_suffix is not None:
            prompt = (
                f"{prompt}\n\n{self.system_prompt_suffix}"
                if prompt
                else self.system_prompt_suffix
            )
        return prompt


_HARNESS_CONFIG_KEYS: frozenset[str] = frozenset({
    "base_system_prompt",
    "system_prompt_suffix",
    "tool_description_overrides",
    "excluded_tools",
    "excluded_middleware",
})


@dataclass(frozen=True)
class HarnessProfileConfig:
    """Declarative (YAML/JSON-friendly) subset of :class:`HarnessProfile`.

    Contains only plain strings/lists/dicts; ``excluded_middleware`` accepts
    name strings only. Runtime-only fields such as ``extra_middleware`` live
    on :class:`HarnessProfile`.
    """

    base_system_prompt: str | None = None
    system_prompt_suffix: str | None = None
    tool_description_overrides: Mapping[str, str] = field(default_factory=dict)
    excluded_tools: frozenset[str] = frozenset()
    excluded_middleware: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not isinstance(self.tool_description_overrides, MappingProxyType):
            object.__setattr__(
                self,
                "tool_description_overrides",
                MappingProxyType(dict(self.tool_description_overrides)),
            )
        for entry in self.excluded_middleware:
            _validate_excluded_middleware_entry(entry)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.base_system_prompt is not None:
            out["base_system_prompt"] = self.base_system_prompt
        if self.system_prompt_suffix is not None:
            out["system_prompt_suffix"] = self.system_prompt_suffix
        if self.tool_description_overrides:
            out["tool_description_overrides"] = dict(self.tool_description_overrides)
        if self.excluded_tools:
            out["excluded_tools"] = sorted(self.excluded_tools)
        if self.excluded_middleware:
            out["excluded_middleware"] = sorted(self.excluded_middleware)
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> HarnessProfileConfig:
        unknown = set(data.keys()) - _HARNESS_CONFIG_KEYS
        if unknown:
            raise TypeError(
                f"Unknown keys in HarnessProfileConfig dict: {sorted(unknown)}"
            )
        return cls(
            base_system_prompt=data.get("base_system_prompt"),
            system_prompt_suffix=data.get("system_prompt_suffix"),
            tool_description_overrides=dict(data.get("tool_description_overrides") or {}),
            excluded_tools=frozenset(data.get("excluded_tools") or ()),
            excluded_middleware=frozenset(data.get("excluded_middleware") or ()),
        )

    def to_harness_profile(self) -> HarnessProfile:
        return HarnessProfile(
            base_system_prompt=self.base_system_prompt,
            system_prompt_suffix=self.system_prompt_suffix,
            tool_description_overrides=self.tool_description_overrides,
            excluded_tools=self.excluded_tools,
            excluded_middleware=frozenset(self.excluded_middleware),
        )


def _merge_extra_middleware(
    base: Sequence[AgentMiddleware] | Callable[[], Sequence[AgentMiddleware]],
    override: Sequence[AgentMiddleware] | Callable[[], Sequence[AgentMiddleware]],
) -> Sequence[AgentMiddleware] | Callable[[], Sequence[AgentMiddleware]]:
    """Merge two extra-middleware slots by concrete class (override wins in place)."""
    if (callable(base) or base) and (callable(override) or override):
        def factory() -> Sequence[AgentMiddleware]:
            base_seq = list(base()) if callable(base) else list(base)
            override_seq = list(override()) if callable(override) else list(override)
            override_by_type = {type(m): m for m in override_seq}
            merged: list[AgentMiddleware] = []
            replaced: set[type] = set()
            for entry in base_seq:
                entry_type = type(entry)
                if entry_type in override_by_type:
                    if entry_type not in replaced:
                        merged.append(override_by_type[entry_type])
                        replaced.add(entry_type)
                else:
                    merged.append(entry)
            merged.extend(m for m in override_seq if type(m) not in replaced)
            return merged

        return factory
    return override if (callable(override) or override) else base


def merge_harness_profiles(base: HarnessProfile, override: HarnessProfile) -> HarnessProfile:
    """Layer ``override`` on top of ``base``.

    Scalars prefer the override when set; mappings merge per key (override
    wins); exclusion sets union; extra middleware merges by concrete class.
    """
    return HarnessProfile(
        base_system_prompt=(
            override.base_system_prompt
            if override.base_system_prompt is not None
            else base.base_system_prompt
        ),
        system_prompt_suffix=(
            override.system_prompt_suffix
            if override.system_prompt_suffix is not None
            else base.system_prompt_suffix
        ),
        tool_description_overrides={
            **base.tool_description_overrides,
            **override.tool_description_overrides,
        },
        excluded_tools=base.excluded_tools | override.excluded_tools,
        excluded_middleware=base.excluded_middleware | override.excluded_middleware,
        extra_middleware=_merge_extra_middleware(
            base.extra_middleware, override.extra_middleware
        ),
    )


_HARNESS_REGISTRY: dict[str, HarnessProfile] = {}


def register_harness_profile(
    key: str, profile: HarnessProfile | HarnessProfileConfig
) -> None:
    """Register a harness profile under ``provider`` or ``provider:model``.

    Registrations are additive: re-registering under the same key merges the
    new profile on top of the existing one.
    """
    validate_profile_key(key)
    if isinstance(profile, HarnessProfileConfig):
        profile = profile.to_harness_profile()
    existing = _HARNESS_REGISTRY.get(key)
    if existing is not None:
        logger.info("harness_profile_merged", key=key)
        profile = merge_harness_profiles(existing, profile)
    _HARNESS_REGISTRY[key] = profile


def clear_harness_registry() -> None:
    """Reset the harness registry (test isolation helper)."""
    _HARNESS_REGISTRY.clear()


def normalize_model_spec(model_name: str, provider: str | None = None) -> str:
    """Build a ``provider:model`` spec from gateway/config model identifiers.

    ``"deepseek/deepseek-chat"`` → ``"deepseek:deepseek-chat"``; when
    ``provider`` is given and the name has no separator, they are combined.
    """
    name = model_name.replace("/", ":", 1) if "/" in model_name else model_name
    if provider and ":" not in name:
        return f"{provider}:{name}"
    return name


def resolve_harness_profile(spec: str) -> HarnessProfile:
    """Look up the harness profile for a model spec.

    Resolution: exact ``provider:model`` match → provider prefix → empty
    default. When both exist they are merged (exact overrides provider).
    """
    if not spec or spec.count(":") > 1:
        return _HARNESS_REGISTRY.get("default", HarnessProfile())
    provider, sep, model = spec.partition(":")
    if sep and (not provider or not model):
        return _HARNESS_REGISTRY.get("default", HarnessProfile())

    exact = _HARNESS_REGISTRY.get(spec)
    base = _HARNESS_REGISTRY.get(provider) if sep else None
    if exact is not None and base is not None:
        return merge_harness_profiles(base, exact)
    if exact is not None:
        return exact
    if base is not None:
        return base
    return _HARNESS_REGISTRY.get("default", HarnessProfile())


def load_harness_profiles_from_config() -> None:
    """Load declarative harness profiles from the ``profiles.harness`` config section.

    Config-file registrations layer on top of any code/entry-point
    registrations under the same key (additive merge).
    """
    from mini_opencode.config import get_config_section

    section = get_config_section(["profiles", "harness"])
    if not isinstance(section, dict):
        return
    for key, raw in section.items():
        if not isinstance(raw, dict):
            logger.warning("harness_profile_config_invalid", key=key)
            continue
        try:
            register_harness_profile(key, HarnessProfileConfig.from_dict(raw))
        except (TypeError, ValueError) as e:
            logger.warning("harness_profile_config_rejected", key=key, error=str(e))
