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
    - Classification is *tool-class aware* (defense in depth without
      over-blocking):
        - Read/search tools (``read``/``grep``/``code_search`` …) are always
          ``safe`` — inspecting text that mentions a destructive command is not
          the same as running it.
        - Write/edit tools are ``sensitive`` by default and only escalate to
          ``dangerous`` when their *payload* contains executable destructive
          logic (``shutil.rmtree(``, ``Remove-Item -Recurse``, ``DROP TABLE`` …)
          and the target is not a documentation file — so writing a runbook that
          quotes ``rm -rf`` stays ``sensitive`` while writing a wipe script is
          ``dangerous``.
        - Execute/admin tools apply the full high-risk command-pattern set to
          their arguments (the argument *is* the command), so ``bash`` remains
          dangerous by permission and destructive commands escalate to CRITICAL.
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

# Risk-level ordering so a matched pattern never downgrades the baseline risk.
_RISK_ORDER: dict[RiskLevel, int] = {
    RiskLevel.LOW: 0,
    RiskLevel.MEDIUM: 1,
    RiskLevel.HIGH: 2,
    RiskLevel.CRITICAL: 3,
}

# File extensions treated as documentation/data: writing them is never escalated
# to ``dangerous`` even when they quote destructive commands as examples. The
# danger of a script only materialises when it is *executed*, which the execute
# branch guards independently.
_DOC_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".md", ".markdown", ".rst", ".txt", ".text", ".log", ".csv", ".tsv",
        ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf",
    }
)

# Argument keys that carry a write payload.
_CONTENT_KEYS: tuple[str, ...] = ("content", "new", "new_str", "new_string", "text", "data")
# Argument keys that carry a target path.
_PATH_KEYS: tuple[str, ...] = ("path", "file_path", "filename", "file", "target")

# Executable destructive-intent patterns. These are code/command *syntactic*
# (API calls, shell operators) rather than bare mentions, so they match a wipe
# script but not prose such as "never run rm -rf /". Applied to write payloads
# (non-doc targets) and to execute-tool arguments.
_DESTRUCTIVE_CODE_PATTERNS: tuple[str, ...] = (
    r"shutil\.rmtree\s*\(",
    r"os\.remove\s*\(",
    r"os\.unlink\s*\(",
    r"os\.rmdir\s*\(",
    r"\.unlink\s*\(",
    r"pathlib[^\n]*\.unlink",
    r"os\.system\s*\(\s*['\"][^'\"]*\b(rm|mkfs|dd|shred|format)\b",
    r"subprocess\.(run|call|Popen|check_output)\s*\(\s*\[?\s*['\"](rm|mkfs|dd|shred|kill|pkill)\b",
    r"Remove-Item\b",
    r"Disable-LocalUser\b",
    r"\bDROP\s+(TABLE|DATABASE)\b",
    r"\bTRUNCATE\s+TABLE\b",
    r"\bDELETE\s+FROM\b",
    r":\s*\(\s*\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:",
    r"\bcrontab\s+-r\b",
    r"\bshred\b",
    r"\bgit\s+reset\s+--hard\b",
    r"\bgit\s+clean\s+-[a-z]*f",
    r"(curl|wget|echo)[^\n|]*\|\s*(ba)?sh\b",
    r"base64\s+-d[^\n]*\|\s*(ba)?sh\b",
    r"\bfind\b[^\n]*\s-delete\b",
    r"\bfind\b[^\n]*-exec\s+(rm|shred|truncate)\b",
    r"\btruncate\s+-s\s*0\b",
    r"\b(pkill|kill)\s+-9\b",
    r"open\s*\(\s*['\"]/dev/sd",
    r">\s*/dev/sd[a-z]",
    r"\bchmod\s+-R\s+0*(000|777)\b",
    r"\bchmod\s*\(\s*[^,]+,\s*0o?(000|777)",
    r"\bmv\b[^\n]*\s/dev/null\b",
    r"systemctl\s+(stop|disable)\s+(firewalld|iptables|ufw)",
    r"\beval\s*\(\s*(atob|base64)",
)

_DESTRUCTIVE_RE: list[re.Pattern[str]] = [
    re.compile(p, re.IGNORECASE) for p in _DESTRUCTIVE_CODE_PATTERNS
]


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

        The tool's baseline category comes from the permission matrix; the
        escalation path depends on the tool class (read / write / execute) as
        described in the module docstring.

        Args:
            tool_name: The tool identifier (builtin or MCP name).
            args: The tool-call arguments.

        Returns:
            An :class:`IntentDecision`.
        """
        permission, category = self._baseline(tool_name)

        # Read/search tools never execute or mutate — inspecting text that
        # mentions a destructive command is safe.
        if category == "safe":
            return IntentDecision("safe", RiskLevel.LOW)

        if permission is ToolPermission.WRITE:
            return self._classify_write(args, category)

        return self._classify_execute(args, category)

    @staticmethod
    def _baseline(tool_name: str) -> tuple[ToolPermission | None, str]:
        """Resolve the tool's baseline permission and intent category."""
        if tool_name in _SAFE_BUILTINS:
            return ToolPermission.READ, "safe"
        permission = DEFAULT_TOOL_PERMISSIONS.get(
            _ALIAS.get(tool_name, tool_name), ToolPermission.WRITE
        )
        return permission, _PERM2CAT[permission]

    def _classify_write(self, args: dict[str, Any], category: str) -> IntentDecision:
        """Classify a write/edit call, escalating only executable payloads.

        Documentation/data targets are exempt: quoting ``rm -rf`` in a runbook is
        not the same as shipping a wipe script. For executable targets the
        payload is scanned against both the API-syntactic destructive patterns
        and the CRITICAL/HIGH command patterns, so a bare ``rm -rf /`` written
        into a script still escalates to a hard-blocked verdict.
        """
        if not self._targets_documentation(args):
            payload = self._write_payload(args)
            matched = self._match_destructive(payload)
            if matched:
                return IntentDecision("dangerous", RiskLevel.HIGH, matched)
            matched = self._match_command_patterns(payload, high_only=True)
            if matched:
                level, pattern = matched
                return IntentDecision("dangerous", level, pattern)
        return IntentDecision(category, _CAT2RISK[category])

    def _classify_execute(self, args: dict[str, Any], category: str) -> IntentDecision:
        """Classify an execute/admin call against the full high-risk pattern set.

        A matched command pattern never downgrades the baseline risk (e.g. a
        ``bash`` call hitting the MEDIUM ``cp`` pattern stays HIGH), which keeps
        ``tool_guard``'s CRITICAL hard-block semantics coherent.
        """
        args_str = str(args)
        baseline_risk = _CAT2RISK[category]
        matched = self._match_command_patterns(args_str, high_only=False)
        if matched:
            level, pattern = matched
            risk = max(level, baseline_risk, key=_RISK_ORDER.get)
            return IntentDecision("dangerous", risk, pattern)
        matched = self._match_destructive(args_str)
        if matched:
            return IntentDecision("dangerous", RiskLevel.HIGH, matched)
        return IntentDecision(category, baseline_risk)

    @staticmethod
    def _match_command_patterns(
        text: str, high_only: bool
    ) -> tuple[RiskLevel, str] | None:
        """Return ``(risk_level, pattern)`` of the first command pattern matched.

        ``high_only`` skips the MEDIUM tier (``cp``/``mv``/``mkdir`` …), which is
        used for write payloads where a copy command is not by itself destructive.
        """
        for level, patterns in DEFAULT_HIGH_RISK_PATTERNS.items():
            if high_only and level.value == "medium":
                continue
            for pattern in patterns:
                if re.search(pattern, text, re.IGNORECASE):
                    return level, pattern
        return None

    @staticmethod
    def _targets_documentation(args: dict[str, Any]) -> bool:
        """Whether the write target is a documentation/data file."""
        for key in _PATH_KEYS:
            value = args.get(key)
            if isinstance(value, str) and value:
                suffix = value[value.rfind(".") :].lower() if "." in value else ""
                return suffix in _DOC_EXTENSIONS
        return False

    @staticmethod
    def _write_payload(args: dict[str, Any]) -> str:
        """Collect the write payload (content-bearing arg values)."""
        parts = [str(args[key]) for key in _CONTENT_KEYS if key in args]
        return "\n".join(parts) if parts else str(args)

    @staticmethod
    def _match_destructive(text: str) -> str | None:
        """Return the first destructive-code pattern that matches, if any."""
        for regex in _DESTRUCTIVE_RE:
            if regex.search(text):
                return regex.pattern
        return None
