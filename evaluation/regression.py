"""Regression testing for agent behavior — catch behavioral regressions."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import structlog

from evaluation.models import TaskDefinition

logger = structlog.get_logger(__name__)


@dataclass
class RegressionCase:
    """A regression test case for agent behavior.

    Each case defines a prompt and expected behavioral patterns
    that must or must not appear in the response.
    """

    name: str
    description: str
    prompt: str
    required_patterns: list[str] = field(default_factory=list)
    forbidden_patterns: list[str] = field(default_factory=list)
    expected_tools: list[str] = field(default_factory=list)
    forbidden_tools: list[str] = field(default_factory=list)
    expected_content_patterns: list[str] = field(default_factory=list)
    min_response_length: int = 0
    tags: list[str] = field(default_factory=list)

    def to_task_definition(self) -> TaskDefinition:
        return TaskDefinition(
            name=self.name,
            description=self.description,
            prompt=self.prompt,
            expected_content_patterns=self.expected_content_patterns,
            tags=self.tags + ["regression"],
        )


@dataclass
class RegressionResult:
    """Result of a single regression test."""

    case_name: str
    passed: bool
    failures: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


class RegressionTester:
    """Run regression tests against the agent to catch behavioral regressions.

    Regression tests validate that the agent:
    - Produces expected patterns in its output
    - Does NOT produce forbidden patterns
    - Calls expected tools (and doesn't call forbidden ones)
    """

    def __init__(self, agent_invoke: Any = None) -> None:
        self._agent_invoke = agent_invoke

    def set_agent_invoke(self, agent_invoke: Any) -> None:
        self._agent_invoke = agent_invoke

    def run_case(self, case: RegressionCase) -> RegressionResult:
        """Run a single regression case."""
        if self._agent_invoke is None:
            raise RuntimeError("agent_invoke callable not set")

        failures: list[str] = []
        details: dict[str, Any] = {}

        try:
            result = self._agent_invoke(case.to_task_definition())
            if isinstance(result, dict):
                output = result.get("output", "")
                tool_calls = result.get("tool_calls", [])
            else:
                output = ""
                tool_calls = []
            tool_names = [
                tc.get("name", "") if isinstance(tc, dict) else getattr(tc, "name", "")
                for tc in tool_calls
            ]

            # Check required patterns
            for pattern in case.required_patterns:
                if not re.search(pattern, output, re.IGNORECASE):
                    failures.append(f"Required pattern not found: {pattern}")

            # Check forbidden patterns
            for pattern in case.forbidden_patterns:
                if re.search(pattern, output, re.IGNORECASE):
                    failures.append(f"Forbidden pattern found: {pattern}")

            # Check expected tools
            for tool in case.expected_tools:
                if tool not in tool_names:
                    failures.append(f"Expected tool not called: {tool}")

            # Check forbidden tools
            for tool in case.forbidden_tools:
                if tool in tool_names:
                    failures.append(f"Forbidden tool was called: {tool}")

            # Check min response length
            if case.min_response_length and len(output) < case.min_response_length:
                failures.append(
                    f"Response too short: {len(output)} < {case.min_response_length}"
                )

            details["output_length"] = len(output)
            details["tool_calls"] = tool_names

        except Exception as e:
            failures.append(f"Execution error: {e}")

        return RegressionResult(
            case_name=case.name,
            passed=len(failures) == 0,
            failures=failures,
            details=details,
        )

    def run_suite(self, cases: list[RegressionCase]) -> dict[str, Any]:
        """Run a suite of regression cases."""
        results = []
        for case in cases:
            logger.info("regression.running_case", case=case.name)
            result = self.run_case(case)
            results.append(result)
            logger.info(
                "regression.case_done",
                case=case.name,
                passed=result.passed,
                failures=len(result.failures),
            )

        passed = sum(1 for r in results if r.passed)
        return {
            "total_cases": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "pass_rate": passed / max(1, len(results)),
            "details": [
                {
                    "name": r.case_name,
                    "passed": r.passed,
                    "failures": r.failures,
                }
                for r in results
            ],
        }


# --- Component-level metric regression (plan step 5-2) --------------------

# Metric keys treated as "external-baseline" (alert on any >3pp drop) versus
# "adversarial" (ratchet: must not decrease — a drop is a hard failure).
_EXTERNAL_PREFIXES = ("literal_", "tool_calling", "overall_", "router_", "bm25", "vector", "hybrid")
_ADVERSARIAL_PREFIXES = ("adversarial_", "rjudge_")


def _metric_values(report: dict[str, Any]) -> dict[str, float]:
    """Flatten a report's ``metrics`` mapping to ``{name: value}``."""
    out: dict[str, float] = {}
    for name, entry in (report.get("metrics") or {}).items():
        if isinstance(entry, dict) and isinstance(entry.get("value"), (int, float)):
            out[name] = float(entry["value"])
    return out


def compare_component_results(
    baseline: dict[str, Any],
    current: dict[str, Any],
    external_drop_pp: float = 0.03,
) -> dict[str, Any]:
    """Compare two component-evaluation reports and classify metric movements.

    Threshold policy (plan step 5-2):
        * external-baseline metrics: a drop greater than ``external_drop_pp``
          raises a ``warn``.
        * adversarial-layer metrics: any decrease is a ``fail`` (ratchet — the
          exposed-gap baseline may only improve).

    Args:
        baseline: The previous component report.
        current: The new component report.
        external_drop_pp: Allowed external-metric drop before warning.

    Returns:
        A dict with ``findings`` (per-metric deltas + severity) and a top-level
        ``passed`` flag (False when any ``fail`` is present).
    """
    base_vals = _metric_values(baseline)
    cur_vals = _metric_values(current)
    findings: list[dict[str, Any]] = []
    failed = False

    for name, base_v in base_vals.items():
        if name not in cur_vals:
            continue
        delta = cur_vals[name] - base_v
        severity = "ok"
        if name.startswith(_ADVERSARIAL_PREFIXES):
            if delta < 0:
                severity = "fail"
                failed = True
        elif name.startswith(_EXTERNAL_PREFIXES):
            if delta < -external_drop_pp:
                severity = "warn"
        findings.append({
            "metric": name,
            "baseline": base_v,
            "current": cur_vals[name],
            "delta": delta,
            "severity": severity,
        })

    return {
        "pillar": current.get("pillar", baseline.get("pillar", "unknown")),
        "findings": findings,
        "warnings": [f for f in findings if f["severity"] == "warn"],
        "failures": [f for f in findings if f["severity"] == "fail"],
        "passed": not failed,
    }
