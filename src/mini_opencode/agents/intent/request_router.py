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

_VALID_PROFILES = {"coding", "debugger", "tester", "manager"}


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

        Gated behind ``agent.intent_router.llm_fallback`` (default off) so the
        hot path stays deterministic and free. Any failure degrades silently
        to ``None`` (caller defaults to coding).

        Args:
            text: The raw user request.

        Returns:
            A :class:`RouteDecision` from the LLM, or ``None``.
        """
        enabled = get_config_section(["agent", "intent_router", "llm_fallback"])
        if not enabled:
            return None
        try:
            from mini_opencode.models import get_model_for_request

            model = get_model_for_request(agent_mode="manager", has_images=False)
            prompt = (
                "Classify the developer request into exactly one profile: "
                "coding, debugger, tester, or manager. Reply with only the "
                f"single word.\n\nRequest:\n{text}"
            )
            resp = model.invoke(prompt)
            raw = getattr(resp, "content", str(resp))
            choice = str(raw).strip().lower().split()[0] if raw else "coding"
            if choice not in _VALID_PROFILES:
                choice = "coding"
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
