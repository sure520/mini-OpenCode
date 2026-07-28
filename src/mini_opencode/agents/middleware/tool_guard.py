"""Tool-call permission guard middleware.

Intercepts every tool call via LangChain's :meth:`AgentMiddleware.awrap_tool_call`
hook and enforces a three-tier permission policy driven by
:class:`~mini_opencode.agents.intent.tool_intent.ToolIntentClassifier`.

Permission modes (``permission_mode`` on the profile / ``agent.permission_mode``
in config):
    - ``auto_approve_safe``: safe + sensitive auto-run; ``dangerous`` → ask.
    - ``ask_sensitive`` (default): safe auto-run; ``sensitive`` + ``dangerous`` → ask.
    - ``deny_dangerous``: safe auto-run; ``sensitive`` → ask; ``dangerous`` → block.

Regardless of mode, two hard rules always apply:
    - A ``CRITICAL`` risk pattern (``rm -rf /``, ``mkfs``, ``dd if=`` …) is
      denied outright — it is never merely "asked".
    - A governor policy violation (blocked-arg pattern / rate limit) on a
      dangerous call is a hard block.

The confirmation step raises a LangGraph ``interrupt`` (HITL); the supervisor
resumes with the user's answer. Every decision is audit-logged via the
:class:`~mini_opencode.tools.mcp.governor.SecurityGovernor`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from langchain_core.messages import ToolMessage
from langgraph.types import interrupt

from langchain.agents.middleware.types import AgentMiddleware, ToolCallRequest

from mini_opencode.agents.intent.tool_intent import ToolIntentClassifier
from mini_opencode.tools.mcp.security_policy import (
    DEFAULT_HIGH_RISK_PATTERNS,
    RiskLevel,
    ToolPermission,
    ToolSecurityPolicy,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from mini_opencode.tools.mcp.governor import SecurityGovernor

# Which intent categories require a HITL confirmation, per permission mode.
_CONFIRM_CATEGORIES: dict[str, set[str]] = {
    "auto_approve_safe": {"dangerous"},
    "ask_sensitive": {"sensitive", "dangerous"},
    "deny_dangerous": {"sensitive"},
}

# Answers accepted as an affirmative confirmation.
_AFFIRMATIVE = {"yes", "y", "确认", "同意", "ok", "approve", "allow"}


def _flattened_high_risk_patterns() -> list[str]:
    """Return every high-risk regex pattern as a flat list."""
    patterns: list[str] = []
    for pattern_list in DEFAULT_HIGH_RISK_PATTERNS.values():
        patterns.extend(pattern_list)
    return patterns


def register_builtin_policies(governor: SecurityGovernor) -> None:
    """Register permission policies for builtin write/execute tools.

    Approval is handled by this middleware's HITL flow, so policies are
    registered with ``requires_approval=False``. That keeps
    :meth:`SecurityGovernor.validate_call` as a *hard* gate that only fires
    on genuine danger (a blocked-arg pattern match or rate-limit), instead of
    blocking every execute call outright.

    Args:
        governor: The session's security governor.
    """
    governor.register_tool(
        "bash",
        ToolSecurityPolicy(
            tool_name="bash",
            permission=ToolPermission.EXECUTE,
            risk_level=RiskLevel.HIGH,
            requires_approval=False,
            blocked_args=_flattened_high_risk_patterns(),
        ),
    )
    for name in ("write", "edit"):
        governor.register_tool(
            name,
            ToolSecurityPolicy(
                tool_name=name,
                permission=ToolPermission.WRITE,
                risk_level=RiskLevel.MEDIUM,
                requires_approval=False,
            ),
        )


class ToolGuardMiddleware(AgentMiddleware):
    """Enforce tiered tool-call permissions with HITL confirmation."""

    def __init__(
        self,
        classifier: ToolIntentClassifier,
        governor: SecurityGovernor,
        mode: str = "ask_sensitive",
    ) -> None:
        """Initialise the guard.

        Args:
            classifier: The tool intent classifier.
            governor: The security governor for validation + audit.
            mode: Permission mode (``auto_approve_safe`` / ``ask_sensitive`` /
                ``deny_dangerous``).
        """
        self.classifier = classifier
        self.governor = governor
        self.mode = mode

    @property
    def name(self) -> str:
        return "ToolGuardMiddleware"

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: "Callable[[ToolCallRequest], Awaitable[ToolMessage | Any]]",
    ) -> ToolMessage | Any:
        """Guard a single tool call before it executes.

        Args:
            request: The tool-call request (``tool_call`` carries name/args/id).
            handler: The downstream handler that actually runs the tool.

        Returns:
            The tool result, or a ``[BLOCKED]`` :class:`ToolMessage` when the
            call is denied.
        """
        tc = request.tool_call
        name = tc["name"]
        args = tc.get("args", {}) or {}
        tc_id = tc.get("id") or ""

        decision = self.classifier.classify(name, args)
        allowed, reason = self.governor.validate_call(name, args)

        # --- Hard blocks (apply before any confirmation) ---
        if decision.category == "dangerous":
            if not allowed:
                return self._block(
                    name, tc_id, args,
                    reason or f"policy blocked ({decision.matched_pattern})",
                )
            if decision.risk is RiskLevel.CRITICAL:
                return self._block(
                    name, tc_id, args,
                    f"critical operation denied ({decision.matched_pattern})",
                )
            if self.mode == "deny_dangerous":
                return self._block(
                    name, tc_id, args,
                    f"dangerous operation denied ({decision.matched_pattern or name})",
                )

        # --- HITL confirmation for the current mode ---
        if decision.category in _CONFIRM_CATEGORIES.get(
            self.mode, {"sensitive", "dangerous"}
        ):
            answer = interrupt(
                {
                    "__hitl__": "question",
                    "question": f"确认执行 {name}? 参数:{str(args)[:200]}",
                    "tool": name,
                    "category": decision.category,
                }
            )
            if str(answer).strip().lower() not in _AFFIRMATIVE:
                return self._block(name, tc_id, args, f"user declined {name}")

        # --- Allowed: run and audit ---
        result = await handler(request)
        self.governor.log_execution(name, args, success=True)
        return result

    def _block(
        self, name: str, tc_id: str, args: dict[str, Any], reason: str
    ) -> ToolMessage:
        """Build a blocked ToolMessage and audit-log the denial.

        Args:
            name: Tool name.
            tc_id: Tool-call id.
            args: Tool-call args (for audit).
            reason: Human-readable block reason.

        Returns:
            A ``[BLOCKED]`` error :class:`ToolMessage`.
        """
        self.governor.log_execution(name, args, success=False)
        return ToolMessage(
            content=f"[BLOCKED] {reason}",
            tool_call_id=tc_id,
            name=name,
            status="error",
        )
