"""Tool-call intent classification.

Classifies an individual tool call into one of three intent categories —
``safe`` / ``sensitive`` / ``dangerous`` — with an associated
:class:`~mini_opencode.tools.mcp.security_policy.RiskLevel`. The result
drives :class:`~mini_opencode.agents.middleware.tool_guard.ToolGuardMiddleware`,
which decides whether to allow, ask, or block the call.

Design notes:
    - Permission-to-category mapping reuses the existing MCP permission
      matrix (``DEFAULT_TOOL_PERMISSIONS``) so builtin and MCP tools share
      one source of truth.
    - Dangerous argument patterns reuse ``DEFAULT_HIGH_RISK_PATTERNS`` so a
      benign-looking tool (e.g. ``bash``) is still flagged dangerous when
      its arguments contain destructive commands (``rm -rf /`` …).
    - Unknown tools default to ``sensitive`` (conservative) rather than
      ``safe``, so a newly added tool is guarded until it is classified.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from mini_opencode.tools.mcp.security_policy import (
    DEFAULT_HIGH_RISK_PATTERNS,
    DEFAULT_TOOL_PERMISSIONS,
    RiskLevel,
    ToolPermission,
)

# Permission level -> coarse intent category.
_PERM2CAT: dict[ToolPermission, str] = {
    ToolPermission.READ: "safe",
    ToolPermission.WRITE: "sensitive",
    ToolPermission.EXECUTE: "dangerous",
    ToolPermission.ADMIN: "dangerous",
}

# Builtin tool name -> canonical name used by the MCP permission matrix.
_ALIAS: dict[str, str] = {
    "read": "read_file",
    "write": "write_file",
    "edit": "edit_file",
    "ls": "list_directory",
    "tree": "list_directory",
    "grep": "grep",
    "bash": "bash",
}

# Read-only / internal builtin tools that never mutate the filesystem or run
# shell commands. They are always ``safe`` so the guard does not spuriously ask
# for confirmation on them in ``ask_sensitive`` mode. (Unmapped tools still
# fall back to ``sensitive`` — see the module docstring.)
_SAFE_BUILTINS: frozenset[str] = frozenset(
    {
        "code_search",
        "web_search",
        "web_crawl",
        "todo_write",
        "get_today_date",
        "plan_review",
    }
)

# Intent category -> baseline risk level (when no dangerous pattern matches).
_CAT2RISK: dict[str, RiskLevel] = {
    "safe": RiskLevel.LOW,
    "sensitive": RiskLevel.MEDIUM,
    "dangerous": RiskLevel.HIGH,
}


@dataclass
class IntentDecision:
    """Outcome of classifying a single tool call.

    Attributes:
        category: One of ``safe`` / ``sensitive`` / ``dangerous``.
        risk: The associated :class:`RiskLevel`.
        matched_pattern: The high-risk regex that matched the arguments, or
            ``None`` when the category came from the permission matrix alone.
    """

    category: str
    risk: RiskLevel
    matched_pattern: str | None = None


class ToolIntentClassifier:
    """Classify tool calls into safe/sensitive/dangerous intent categories."""

    def classify(self, tool_name: str, args: dict[str, Any]) -> IntentDecision:
        """Classify a tool call.

        The tool's baseline category comes from the permission matrix; if any
        high-risk argument pattern matches, the call is escalated to
        ``dangerous`` regardless of the baseline.

        Args:
            tool_name: The tool identifier (builtin or MCP name).
            args: The tool-call arguments.

        Returns:
            An :class:`IntentDecision`.
        """
        if tool_name in _SAFE_BUILTINS:
            cat = "safe"
        else:
            perm = DEFAULT_TOOL_PERMISSIONS.get(
                _ALIAS.get(tool_name, tool_name), ToolPermission.WRITE
            )
            cat = _PERM2CAT[perm]

        args_str = str(args)
        for level, patterns in DEFAULT_HIGH_RISK_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, args_str, re.IGNORECASE):
                    return IntentDecision("dangerous", level, pattern)

        return IntentDecision(cat, _CAT2RISK[cat])
