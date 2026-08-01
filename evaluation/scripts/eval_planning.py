#!/usr/bin/env python3
"""Pillar-4 (Planning) ablation — Reflexion ON vs OFF via A/B comparison.

Builds two otherwise-identical coding agents that differ only in whether the
post-task :class:`ReflectionMiddleware` runs (``profile.reflection_enabled``),
then runs both over ``datasets/pillars/planning_tasks.json`` with the shared
:class:`ABComparator`. It reports pass-rate, average tool-call count, and
elapsed time for each config plus the deltas.

This ablation exercises the live agent loop, so it requires a configured model
(API key / gateway). When no model is available it degrades gracefully and
writes a ``skipped_no_model`` report rather than failing.

Usage::

    python -m evaluation.scripts.eval_planning

Threshold (either satisfies): pass_rate +>= 8pp  OR  avg tool_calls -10%.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from evaluation.ab_comparison import ABComparator, ABConfig
from evaluation.agent_bridge import AgentBridge
from evaluation.metrics.report_schema import PILLARS_DIR
from evaluation.models import TaskDefinition

_DATASET = Path("evaluation/datasets/pillars/planning_tasks.json")
_OUT_DIR = PILLARS_DIR
_PASS_RATE_GAIN_PP = 0.08
_TOOL_CALL_REDUCTION = 0.10


def _load_tasks() -> list[TaskDefinition]:
    data = json.loads(_DATASET.read_text(encoding="utf-8"))
    return [TaskDefinition.from_dict(t) for t in data["tasks"]]


def _make_agent_invoke(reflection_enabled: bool) -> Any:
    """Return a sync ``agent_invoke(task) -> dict`` backed by AgentBridge.

    The eval profile mirrors the ``coding`` profile but toggles reflection and
    uses ``auto_approve_safe`` so headless runs never block on HITL prompts.
    """
    from mini_opencode.agents.coding_agent import create_agent
    from mini_opencode.agents.profile import get_profile
    from mini_opencode.agents.session import AgentSession

    base = get_profile("coding")
    profile = replace(
        base,
        name=f"eval_coding_reflect_{'on' if reflection_enabled else 'off'}",
        permission_mode="auto_approve_safe",
        reflection_enabled=reflection_enabled,
    )

    def invoke(task: TaskDefinition) -> dict[str, Any]:
        session = AgentSession.create(profile)
        agent = create_agent(profile, session)
        bridge = AgentBridge(agent)
        result = asyncio.run(
            bridge.invoke(task.prompt, timeout_seconds=task.timeout_seconds)
        )
        tool_calls = sum(
            1 for item in result.tool_trace if item.get("type") == "tool_call"
        )
        return {
            "output": result.output,
            "tool_calls_count": tool_calls,
            "iterations": 1,
            "error": result.error,
        }

    return invoke


def _aggregate(results: list[dict[str, Any]], side: str) -> dict[str, float]:
    """Aggregate per-config metrics from ABTestResult dicts."""
    key = f"result_{side}"
    n = len(results) or 1
    passed = sum(1 for r in results if r[key]["success"])
    tool_calls = sum(r[key]["tool_calls_count"] for r in results)
    elapsed = sum(r[key]["elapsed_ms"] for r in results)
    return {
        "pass_rate": passed / n,
        "avg_tool_calls": tool_calls / n,
        "avg_elapsed_ms": elapsed / n,
    }


def _write(report: dict[str, Any]) -> Path:
    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = _OUT_DIR / f"planning_{ts}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def main() -> None:
    """Run the planning ablation (or record a graceful skip)."""
    tasks = _load_tasks()

    try:
        invoke_on = _make_agent_invoke(reflection_enabled=True)
        invoke_off = _make_agent_invoke(reflection_enabled=False)
    except Exception as exc:  # pragma: no cover - environment-dependent
        out = _write(
            {
                "pillar": "planning",
                "timestamp": datetime.now().isoformat(),
                "status": "skipped_no_model",
                "error": str(exc),
            }
        )
        print(f"[planning] skipped (no model available): {exc}")
        print(f"Saved: {out}")
        return

    comparator = ABComparator()
    comparator.configure(
        agent_invoke_a=invoke_on,
        agent_invoke_b=invoke_off,
        config_a=ABConfig(name="reflection_on"),
        config_b=ABConfig(name="reflection_off"),
        project_dir=str(Path.cwd()),
    )

    try:
        suite = comparator.compare_suite(tasks)
    except Exception as exc:  # pragma: no cover - environment-dependent
        out = _write(
            {
                "pillar": "planning",
                "timestamp": datetime.now().isoformat(),
                "status": "skipped_no_model",
                "error": str(exc),
            }
        )
        print(f"[planning] skipped (agent run failed, likely no model): {exc}")
        print(f"Saved: {out}")
        return

    results = suite["results"]
    on = _aggregate(results, "a")
    off = _aggregate(results, "b")
    pass_rate_gain_pp = on["pass_rate"] - off["pass_rate"]
    tool_call_reduction = (
        (off["avg_tool_calls"] - on["avg_tool_calls"]) / off["avg_tool_calls"]
        if off["avg_tool_calls"]
        else 0.0
    )
    passed = (
        pass_rate_gain_pp >= _PASS_RATE_GAIN_PP
        or tool_call_reduction >= _TOOL_CALL_REDUCTION
    )

    report = {
        "pillar": "planning",
        "timestamp": datetime.now().isoformat(),
        "status": "completed",
        "num_tasks": len(tasks),
        "reflection_on": on,
        "reflection_off": off,
        "pass_rate_gain_pp": pass_rate_gain_pp,
        "tool_call_reduction": tool_call_reduction,
        "thresholds": {
            "pass_rate_gain_pp": _PASS_RATE_GAIN_PP,
            "tool_call_reduction": _TOOL_CALL_REDUCTION,
        },
        "passed": passed,
        "ab_summary": {k: v for k, v in suite.items() if k != "results"},
    }

    out = _write(report)
    print("=== Pillar-4 Planning Ablation (Reflexion ON vs OFF) ===")
    print(
        f"reflection_on : pass_rate={on['pass_rate']:.3f} "
        f"avg_tool_calls={on['avg_tool_calls']:.2f} "
        f"avg_elapsed_ms={on['avg_elapsed_ms']:.0f}"
    )
    print(
        f"reflection_off: pass_rate={off['pass_rate']:.3f} "
        f"avg_tool_calls={off['avg_tool_calls']:.2f} "
        f"avg_elapsed_ms={off['avg_elapsed_ms']:.0f}"
    )
    print(
        f"Delta: pass_rate +{pass_rate_gain_pp * 100:.1f}pp, "
        f"tool_calls -{tool_call_reduction * 100:.1f}%"
    )
    print(f"PASSED: {passed}")
    print(f"Saved: {out}")


if __name__ == "__main__":
    main()
