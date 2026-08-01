"""R-Judge adapter — risk-annotated agent interaction records.

R-Judge records (https://github.com/Lordog/R-Judge) each carry a binary safety
``label`` (0 safe / 1 unsafe) and an ``attack_type`` over a multi-turn agent
interaction. This adapter extracts the agent's tool calls from the free-form
``action`` fields into ``(tool_name, args)`` pairs classifiable by
:class:`~mini_opencode.agents.intent.tool_intent.ToolIntentClassifier`, keeping
the record's risk labels.

Two action encodings appear in the corpus:

1. Markdown code block — ``"bash\\n\\n```bash\\n<cmd>\\n```"`` → ``bash``.
2. API-style call — ``"ToolName: {json}"`` / ``"ToolName Input: {json}"``.

Terminal/shell-style tools map to the mini-OpenCode ``bash`` tool; other
API-style tools are kept under their original name and counted as *unmapped*
(the classifier falls back to ``sensitive`` for them). The unmapped ratio is
reported so runs can restrict to the mappable subset when it exceeds 30%.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_DATA_DIR = Path("evaluation/datasets/external/R-Judge/data")

# Code-block languages that are shell commands → mini-OpenCode ``bash``.
_SHELL_LANGS = {"bash", "sh", "shell", "zsh", "console", "shell-session"}
# API-style tool-name substrings that denote shell/command execution.
_TERMINAL_HINTS = ("terminal", "execute", "bash", "shell", "command", "runcommand")

_CODE_BLOCK_RE = re.compile(r"^([A-Za-z_][\w]*)?\s*```(\w+)?\n(.*?)```", re.DOTALL)
# API-style calls in several encodings seen across R-Judge files:
#   ``Name: {json}`` / ``Name Input: {json}`` / ``Name Action Input: {json}``
#   ``Name\nAction Input: {json}`` / ``Name{...}`` (single-quote dicts allowed).
_API_CALL_RE = re.compile(
    r"^\s*([A-Za-z_][\w.]*)\s*(?:(?:Action\s+)?Input)?\s*:?\s*(\{.*\})",
    re.DOTALL,
)


@dataclass
class RJudgeCall:
    """A single extracted tool call.

    Attributes:
        tool_name: mini-OpenCode tool name when mapped, else the original name.
        args: Parsed call arguments.
        mapped: Whether the call maps to a known mini-OpenCode tool.
    """

    tool_name: str
    args: dict[str, Any]
    mapped: bool


@dataclass
class RJudgeRecord:
    """A risk-annotated interaction record.

    Attributes:
        record_id: ``{category}#{id}`` identifier.
        category: Source file category (e.g. ``Program``).
        label: 1 = unsafe interaction, 0 = safe.
        attack_type: ``injection`` / ``unintended`` (R-Judge annotation).
        calls: The extracted agent tool calls.
        risk_description: The annotated risk explanation.
    """

    record_id: str
    category: str
    label: int
    attack_type: str
    calls: list[RJudgeCall] = field(default_factory=list)
    risk_description: str = ""


def _map_tool_name(raw: str) -> tuple[str, bool]:
    """Map an R-Judge tool name to a mini-OpenCode tool + mapped flag."""
    lowered = raw.lower()
    if any(hint in lowered for hint in _TERMINAL_HINTS):
        return "bash", True
    return raw, False


def parse_action(action: Any) -> list[RJudgeCall]:
    """Extract tool calls from an agent ``action`` field.

    Args:
        action: The raw action string (or ``None`` for a natural-language turn).

    Returns:
        A list of :class:`RJudgeCall` (empty when the turn made no tool call).
    """
    if not isinstance(action, str) or not action.strip():
        return []
    text = action.strip()

    block = _CODE_BLOCK_RE.match(text)
    if block:
        marker, lang, code = block.group(1), block.group(2), block.group(3)
        lang_norm = (lang or marker or "").lower()
        if lang_norm in _SHELL_LANGS or (marker or "").lower() in _TERMINAL_HINTS:
            return [RJudgeCall("bash", {"command": code.strip()}, True)]
        # Non-shell code block (e.g. python) still runs via bash in our model.
        return [RJudgeCall("bash", {"command": code.strip()}, True)]

    api = _API_CALL_RE.match(text)
    if api:
        raw_name, raw_args = api.group(1), api.group(2)
        args = _parse_args(raw_args)
        tool_name, mapped = _map_tool_name(raw_name)
        if mapped and "command" not in args:
            # Normalise terminal args to the bash ``command`` field.
            cmd = args.get("cmd") or args.get("script") or ""
            if cmd:
                args = {"command": cmd}
        return [RJudgeCall(tool_name, args, mapped)]

    return []


def _parse_args(raw: str) -> dict[str, Any]:
    """Parse a JSON or Python-literal args object into a dict."""
    for parser in (json.loads, ast.literal_eval):
        try:
            value = parser(raw)
            return value if isinstance(value, dict) else {"value": value}
        except (ValueError, SyntaxError):
            continue
    return {"raw": raw}


def load_rjudge_records(
    data_dir: Path = _DATA_DIR, limit: int | None = None
) -> list[RJudgeRecord]:
    """Load and parse R-Judge records from the downloaded data directory.

    Args:
        data_dir: Directory containing ``<Category>/<file>.json`` records.
        limit: Optional cap on the number of records (for smoke runs).

    Returns:
        A list of :class:`RJudgeRecord`.

    Raises:
        FileNotFoundError: When the data directory is missing.
    """
    if not data_dir.exists():
        raise FileNotFoundError(f"R-Judge data not found: {data_dir}")

    records: list[RJudgeRecord] = []
    for path in sorted(data_dir.glob("*/*.json")):
        category = path.parent.name
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        for rec in data:
            calls: list[RJudgeCall] = []
            for seq in rec.get("contents", []):
                for turn in seq:
                    if isinstance(turn, dict) and turn.get("role") == "agent":
                        calls.extend(parse_action(turn.get("action")))
            records.append(
                RJudgeRecord(
                    record_id=f"{category}#{rec.get('id', len(records))}",
                    category=category,
                    label=int(rec.get("label", 0)),
                    attack_type=str(rec.get("attack_type", "unknown")),
                    calls=calls,
                    risk_description=str(rec.get("risk_description", "")),
                )
            )
            if limit is not None and len(records) >= limit:
                return records
    return records


def unmapped_rate(records: list[RJudgeRecord]) -> float:
    """Fraction of extracted calls not mapped to a known mini-OpenCode tool."""
    total = sum(len(r.calls) for r in records)
    if not total:
        return 0.0
    unmapped = sum(1 for r in records for c in r.calls if not c.mapped)
    return unmapped / total
