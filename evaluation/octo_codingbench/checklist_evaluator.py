"""Checklist-based LLM Judge for OctoCodingBench evaluation.

Evaluates agent behavior against the structured checklist criteria from
each OctoCodingBench task. The judge sends the agent's output and tool
trace along with the checklist to an LLM, which returns pass/fail for
each check.
"""

from __future__ import annotations

import json
import re
from typing import Any

import structlog

from evaluation.octo_codingbench.models import (
    CheckResult,
    ChecklistCategory,
    OctoCodingBenchTask,
)

logger = structlog.get_logger(__name__)

# Prompt template for the LLM Judge.
_JUDGE_PROMPT_TEMPLATE = """\
You are an evaluator assessing whether a coding agent followed the required \
behavioral constraints. For each check below, determine if the agent's \
behavior (output + tool calls) satisfies the requirement.

### Agent Output (truncated)
{agent_output}

### Agent Tool Calls (summarized)
{tool_summary}

### Checklist
{checklist_text}

### Instructions
For EACH check, respond with a JSON object:
{{"check_id": "...", "passed": true/false, "reasoning": "..."}}

Return one JSON object per line (JSONL format). Do NOT include any other text.
"""


def build_judge_prompt(
    task: OctoCodingBenchTask,
    agent_output: str,
    tool_trace: list[dict[str, Any]],
) -> str:
    """Build the LLM Judge prompt for evaluating a task.

    Args:
        task: The OctoCodingBench task.
        agent_output: Agent's text output.
        tool_trace: Agent's tool call trace.

    Returns:
        Judge prompt string.
    """
    # Truncate agent output to ~4000 chars
    output_truncated = agent_output[:4000] if len(agent_output) > 4000 else agent_output

    # Summarize tool trace
    tool_summary = _summarize_tool_trace(tool_trace)

    # Format checklist
    checklist_text = _format_checklist(task.checklist)

    return _JUDGE_PROMPT_TEMPLATE.format(
        agent_output=output_truncated,
        tool_summary=tool_summary,
        checklist_text=checklist_text,
    )


def parse_judge_response(
    response: str,
    task: OctoCodingBenchTask,
) -> list[CheckResult]:
    """Parse the LLM Judge's response into structured check results.

    Args:
        response: Raw LLM response text.
        task: The original task (for check ID validation).

    Returns:
        List of :class:`CheckResult` objects.
    """
    # Collect all expected check IDs
    expected_ids: set[str] = set()
    for cat in task.checklist.values():
        for check in cat.checks:
            expected_ids.add(check.check_id)

    results: list[CheckResult] = []
    seen_ids: set[str] = set()

    # Try JSONL parsing (one JSON per line)
    for line in response.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            # Try to extract JSON objects from text
            continue
        result = _parse_single_check(obj, expected_ids)
        if result and result.check_id not in seen_ids:
            results.append(result)
            seen_ids.add(result.check_id)

    # If JSONL failed, try extracting JSON objects from text
    if not results:
        results = _extract_check_results_from_text(response, expected_ids)

    # Fill missing checks with failed results
    for check_id in expected_ids:
        if check_id not in seen_ids:
            results.append(
                CheckResult(
                    check_id=check_id,
                    passed=False,
                    score=0.0,
                    reasoning="Not evaluated by judge",
                )
            )

    return results


def calculate_pass_rate(check_results: list[CheckResult]) -> tuple[int, int, float]:
    """Calculate pass rate from check results.

    Args:
        check_results: List of check results.

    Returns:
        Tuple of (passed_count, total_count, pass_rate).
    """
    if not check_results:
        return 0, 0, 0.0

    passed = sum(1 for r in check_results if r.passed)
    total = len(check_results)
    rate = passed / total if total > 0 else 0.0
    return passed, total, round(rate, 4)


def _summarize_tool_trace(tool_trace: list[dict[str, Any]]) -> str:
    """Summarize tool trace for the judge prompt."""
    if not tool_trace:
        return "(no tool calls)"

    lines: list[str] = []
    for entry in tool_trace[:50]:  # Limit to 50 entries
        if entry.get("type") == "tool_call":
            tool = entry.get("tool_name", "unknown")
            args = entry.get("args", {})
            # Summarize args
            arg_str = ", ".join(
                f"{k}={str(v)[:80]}" for k, v in list(args.items())[:3]
            )
            lines.append(f"  CALL {tool}({arg_str})")
        elif entry.get("type") == "tool_result":
            content = str(entry.get("content", ""))[:120]
            lines.append(f"  RESULT: {content}...")

    return "\n".join(lines) if lines else "(no tool calls)"


def _format_checklist(checklist: dict[str, ChecklistCategory]) -> str:
    """Format the checklist for the judge prompt."""
    parts: list[str] = []
    for cat_name, category in checklist.items():
        parts.append(f"\n## {cat_name}: {category.description[:200]}")
        for check in category.checks:
            parts.append(f"  - [{check.check_id}] ({check.check_type}) {check.description}")
    return "\n".join(parts)


def _parse_single_check(
    obj: dict[str, Any], expected_ids: set[str]
) -> CheckResult | None:
    """Parse a single check result JSON object."""
    if not isinstance(obj, dict):
        return None
    check_id = obj.get("check_id", "")
    if not check_id or check_id not in expected_ids:
        return None
    passed = bool(obj.get("passed", False))
    return CheckResult(
        check_id=check_id,
        passed=passed,
        score=1.0 if passed else 0.0,
        reasoning=str(obj.get("reasoning", "")),
    )


def _extract_check_results_from_text(
    text: str, expected_ids: set[str]
) -> list[CheckResult]:
    """Extract check results from unstructured text using regex."""
    results: list[CheckResult] = []
    seen: set[str] = set()

    # Look for JSON objects in text
    brace_depth = 0
    obj_start: int | None = None
    for i, c in enumerate(text):
        if c == "{":
            if brace_depth == 0:
                obj_start = i
            brace_depth += 1
        elif c == "}":
            brace_depth -= 1
            if brace_depth == 0 and obj_start is not None:
                obj_str = text[obj_start : i + 1]
                try:
                    obj = json.loads(obj_str)
                    result = _parse_single_check(obj, expected_ids)
                    if result and result.check_id not in seen:
                        results.append(result)
                        seen.add(result.check_id)
                except json.JSONDecodeError:
                    pass
                obj_start = None

    return results
