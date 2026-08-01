"""Request-level intent routing.

Routes an incoming user request to the most appropriate agent profile
(coding / debugger / tester / manager) and flags whether the task warrants
an explicit planning pass. Routing is rule-based first (fast, deterministic,
zero-cost) with an optional LLM fallback that is only consulted when the
rules are inconclusive *and* it is enabled in config.

The router never mutates state; the controller calls :meth:`route` at the
start of a turn to pick the profile and decide whether to engage planning.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from mini_opencode.config import get_config_section
from mini_opencode.logging_config import get_agent_logger

log = get_agent_logger()

# Keyword sets (lower-cased). Chinese + English cover the common phrasings.
_DEBUGGER_KEYWORDS: tuple[str, ...] = (
    "修复", "修一下", "报错", "错误", "异常", "崩溃", "调试", "堆栈",
    "traceback", "exception", "error", "stack trace", "debug", "fix",
    "bug", "not working", "fails", "failed",
)
_TESTER_KEYWORDS: tuple[str, ...] = (
    "测试", "单测", "跑测试", "覆盖率", "验证",
    "pytest", "unittest", "test", "coverage",
)
_PLANNING_KEYWORDS: tuple[str, ...] = (
    "重构", "多文件", "迁移", "架构", "设计", "从零", "端到端",
    "整个项目", "批量", "系统性", "一整套", "分步",
    "refactor", "migrate", "architecture", "design", "end-to-end",
    "multiple files", "whole project", "step by step", "implement a",
)

# Ordered so a model reply containing several profile words resolves
# deterministically (a ``set`` iteration order depends on PYTHONHASHSEED).
_VALID_PROFILES: tuple[str, ...] = ("coding", "debugger", "tester", "manager")


@dataclass
class RouteDecision:
    """Outcome of routing a user request.

    Attributes:
        profile_name: Selected profile (coding/debugger/tester/manager).
        need_planning: Whether the task warrants an explicit planning pass.
        suggested_subagents: Ordered subagents suited to the task.
        source: ``rule`` or ``llm`` — where the decision came from.
        matched_keywords: Keywords that triggered the routing (rule mode).
    """

    profile_name: str
    need_planning: bool = False
    suggested_subagents: tuple[str, ...] = ()
    source: str = "rule"
    matched_keywords: tuple[str, ...] = field(default_factory=tuple)


class RequestIntentRouter:
    """Route user requests to profiles and decide whether to plan."""

    def __init__(self, llm_fallback: bool | None = None) -> None:
        """Initialise the router.

        Args:
            llm_fallback: Force-enable/disable the semantic LLM fallback,
                overriding the ``agent.intent_router.llm_fallback`` config flag.
                ``None`` (default) defers to config, keeping the hot path
                deterministic unless explicitly opted in.
        """
        self._llm_fallback_override = llm_fallback

    def route(self, text: str) -> RouteDecision:
        """Route a user request.

        Args:
            text: The raw user request.

        Returns:
            A :class:`RouteDecision`.
        """
        raw = text or ""
        lowered = raw.lower()

        debugger_hits = [k for k in _DEBUGGER_KEYWORDS if k in lowered]
        tester_hits = [k for k in _TESTER_KEYWORDS if k in lowered]
        planning_hits = [k for k in _PLANNING_KEYWORDS if k in lowered]
        need_planning = bool(planning_hits)

        # Priority: debugging distress > testing > planning-heavy > coding.
        if debugger_hits:
            return self._decision(
                "debugger", need_planning, debugger_hits + planning_hits
            )
        if tester_hits:
            return self._decision(
                "tester", need_planning, tester_hits + planning_hits
            )
        if need_planning:
            return self._decision("manager", True, planning_hits)

        # Rules inconclusive → optional LLM fallback, else default to coding.
        fallback = self._llm_fallback(raw)
        if fallback is not None:
            return fallback
        return RouteDecision("coding", False, self._subagents("coding", False))

    def _decision(
        self, profile: str, need_planning: bool, matched: list[str]
    ) -> RouteDecision:
        """Assemble a rule-based decision."""
        return RouteDecision(
            profile_name=profile,
            need_planning=need_planning,
            suggested_subagents=self._subagents(profile, need_planning),
            source="rule",
            matched_keywords=tuple(dict.fromkeys(matched)),
        )

    @staticmethod
    def _subagents(profile: str, need_planning: bool) -> tuple[str, ...]:
        """Suggest an ordered subagent lineup for a profile."""
        chain: list[str] = []
        if need_planning:
            chain.append("PLANNER")
        if profile == "debugger":
            chain += ["EXPLORE", "DEBUGGER"]
        elif profile == "tester":
            chain += ["TESTER"]
        else:
            chain += ["EXPLORE", "CODER"]
        return tuple(dict.fromkeys(chain))

    def _llm_fallback(self, text: str) -> RouteDecision | None:
        """Optionally classify with an LLM when rules are inconclusive.

        Enabled by the constructor override or ``agent.intent_router.llm_fallback``
        (default off) so the hot path stays deterministic and free. Trivial or
        empty input never triggers a model call. Any failure degrades silently
        to ``None`` (caller defaults to coding).

        Args:
            text: The raw user request.

        Returns:
            A :class:`RouteDecision` from the LLM, or ``None``.
        """
        if not self._fallback_enabled():
            return None
        if len(text.strip()) < 6:
            return None
        try:
            from mini_opencode.models import get_model_for_request

            model = get_model_for_request(agent_mode="manager", has_images=False)
            resp = model.invoke(self._fallback_prompt(text))
            raw = getattr(resp, "content", str(resp))
            choice = self._parse_choice(str(raw))
            need_planning = choice == "manager"
            return RouteDecision(
                profile_name=choice,
                need_planning=need_planning,
                suggested_subagents=self._subagents(choice, need_planning),
                source="llm",
            )
        except Exception as exc:  # pragma: no cover - defensive degrade
            log.warning("intent_router_llm_fallback_failed", error=str(exc))
            return None

    def _fallback_enabled(self) -> bool:
        """Whether the semantic fallback is active (override wins over config)."""
        if self._llm_fallback_override is not None:
            return self._llm_fallback_override
        return bool(get_config_section(["agent", "intent_router", "llm_fallback"]))

    @staticmethod
    def _fallback_prompt(text: str) -> str:
        """Build the profile-classification prompt with explicit definitions."""
        return (
            "You route a developer request to exactly one agent profile. "
            "Definitions:\n"
            "- coding: implement or modify a small, self-contained piece of code "
            "(add a function/parameter, write a short script/utility).\n"
            "- debugger: diagnose or fix a defect — an error, crash, exception, "
            "traceback, or wrong/unexpected output for some input.\n"
            "- tester: write or run tests, add coverage, or verify behavior via "
            "automated checks/assertions.\n"
            "- manager: a large, multi-file or architectural effort — refactor, "
            "migration, redesign, or end-to-end/system-wide change needing planning.\n"
            "Reply with ONLY one word: coding, debugger, tester, or manager.\n\n"
            f"Request:\n{text}"
        )

    @staticmethod
    def _parse_choice(raw: str) -> str:
        """Extract a valid profile name from a model reply."""
        lowered = raw.strip().lower()
        for profile in _VALID_PROFILES:
            if profile in lowered:
                return profile
        return "coding"
