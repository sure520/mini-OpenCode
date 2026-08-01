#!/usr/bin/env python3
"""Pillar-2 end-to-end ablation — context compression ON vs OFF (plan step 3-4).

Runs the same coding/QA tasks through two otherwise-identical agents that differ
only in whether the staged compression pipeline triggers (``threshold_percent``
0.50 ON vs an unreachable 100.0 OFF), then reports the pass-rate delta and the
token-cost reduction. It reuses :class:`ABComparator` for orchestration and
:class:`AgentBridge` for in-process invocation (not the ADR-006 RemoteGraph path).

Concurrency & isolation (plan §9.2): tasks run sequentially (concurrency 1, ≤2),
and every invocation gets its own ``thread_id`` + temporary ``project_dir`` so
checkpoints never collide. ``permission_mode=auto_approve_safe`` avoids HITL
blocking on headless runs.

Results → ``evaluation/evaluation_results/pillars/context_e2e_<ts>.json``.

Usage::

    python -m evaluation.scripts.eval_context_e2e --sample-size 2   # smoke
    python -m evaluation.scripts.eval_context_e2e --sample-size 15  # fuller
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import uuid4

from evaluation.ab_comparison import ABComparator, ABConfig
from evaluation.agent_bridge import AgentBridge
from evaluation.metrics import DEFAULT_MODEL, build_report, proportion_metric, write_report
from evaluation.models import TaskDefinition

_DATASET = Path("evaluation/datasets/pillars/context_e2e_tasks.json")

# Per-config token ledger keyed by task name (populated by the invoke closures).
_TOKEN_LEDGER: dict[str, dict[str, int]] = {"compression_on": {}, "compression_off": {}}


def _load_tasks(limit: int | None) -> list[TaskDefinition]:
    data = json.loads(_DATASET.read_text(encoding="utf-8"))
    tasks = [TaskDefinition.from_dict(t) for t in data["tasks"]]
    return tasks if limit is None else tasks[:limit]


def _make_agent_invoke(compression_enabled: bool, config_name: str, model_name: str) -> Any:
    """Return a sync ``invoke(task) -> dict`` backed by AgentBridge.

    The profile mirrors ``coding`` but forces ``auto_approve_safe`` and toggles
    compression by setting the pipeline trigger threshold (0.50 ON / 100.0 OFF).
    """
    from mini_opencode.agents.coding_agent import create_agent
    from mini_opencode.agents.profile import get_profile
    from mini_opencode.agents.session import AgentSession
    from mini_opencode.services.context_pipeline.base import estimate_message_tokens

    base = get_profile("coding")
    threshold = 0.50 if compression_enabled else 100.0
    profile = replace(
        base,
        name=f"eval_ctx_{'on' if compression_enabled else 'off'}",
        permission_mode="auto_approve_safe",
        context=replace(base.context, threshold_percent=threshold),
    )

    def invoke(task: TaskDefinition) -> dict[str, Any]:
        from mini_opencode.project import project

        tmp_dir = tempfile.mkdtemp(prefix=f"e2e_{config_name}_")
        old_root = project.root_dir
        try:
            project.set_root_dir(tmp_dir)
            session = AgentSession.create(profile)
            agent = create_agent(profile, session)
            bridge = AgentBridge(
                agent,
                config={
                    "recursion_limit": 80,
                    "configurable": {"thread_id": uuid4().hex},
                },
            )
            result = asyncio.run(
                bridge.invoke(
                    task.prompt,
                    timeout_seconds=task.timeout_seconds,
                    collect_messages=True,
                )
            )
            tokens = estimate_message_tokens(result.messages)
            _TOKEN_LEDGER[config_name][task.name] = tokens
            tool_calls = sum(
                1 for item in result.tool_trace if item.get("type") == "tool_call"
            )
            return {
                "output": result.output,
                "tool_calls_count": tool_calls,
                "iterations": 1,
                "error": result.error,
            }
        finally:
            project.set_root_dir(old_root)
            shutil.rmtree(tmp_dir, ignore_errors=True)

    return invoke


def _aggregate(results: list[dict[str, Any]], side: str) -> dict[str, Any]:
    key = f"result_{side}"
    n = len(results) or 1
    passed = sum(1 for r in results if r[key]["success"])
    return {"passed": passed, "n": len(results), "pass_rate": passed / n}


def _write_skip(reason: str, model_name: str) -> Path:
    report = build_report(
        pillar="context_e2e",
        metrics={"pass_rate_on": proportion_metric(0, 0)},
        n_samples=0,
        model=model_name,
        passed=False,
        extra={"status": "skipped_no_model", "error": reason},
    )
    return write_report(report, prefix="context_e2e")


def run(sample_size: int, model_name: str) -> dict[str, Any]:
    tasks = _load_tasks(sample_size)

    try:
        invoke_on = _make_agent_invoke(True, "compression_on", model_name)
        invoke_off = _make_agent_invoke(False, "compression_off", model_name)
        comparator = ABComparator()
        comparator.configure(
            agent_invoke_a=invoke_on,
            agent_invoke_b=invoke_off,
            config_a=ABConfig(name="compression_on"),
            config_b=ABConfig(name="compression_off"),
            project_dir=str(Path.cwd()),
        )
        suite = comparator.compare_suite(tasks)
    except Exception as exc:  # pragma: no cover - environment-dependent
        out = _write_skip(str(exc), model_name)
        print(f"[context_e2e] skipped (no model / run failed): {exc}")
        print(f"Saved: {out}")
        return {"status": "skipped_no_model"}

    results = suite["results"]
    on = _aggregate(results, "a")
    off = _aggregate(results, "b")

    on_tokens = sum(_TOKEN_LEDGER["compression_on"].values())
    off_tokens = sum(_TOKEN_LEDGER["compression_off"].values())
    token_cost_reduction = (off_tokens - on_tokens) / off_tokens if off_tokens else 0.0
    pass_rate_delta = on["pass_rate"] - off["pass_rate"]

    report = build_report(
        pillar="context_e2e",
        metrics={
            "pass_rate_on": proportion_metric(on["passed"], on["n"]),
            "pass_rate_off": proportion_metric(off["passed"], off["n"]),
        },
        n_samples=len(tasks),
        model=model_name,
        extra={
            "status": "completed",
            "pass_rate_delta": pass_rate_delta,
            "token_cost_on": on_tokens,
            "token_cost_off": off_tokens,
            "token_cost_reduction": token_cost_reduction,
            "per_task_tokens": {
                "compression_on": _TOKEN_LEDGER["compression_on"],
                "compression_off": _TOKEN_LEDGER["compression_off"],
            },
            "ab_summary": {k: v for k, v in suite.items() if k != "results"},
        },
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Context compression ON/OFF ablation")
    parser.add_argument("--sample-size", type=int, default=2, help="number of tasks (smoke=2)")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    args = parser.parse_args()

    report = run(args.sample_size, args.model)
    if report.get("status") == "skipped_no_model":
        return

    out = write_report(report, prefix="context_e2e")
    print("=== Pillar-2 End-to-End Compression Ablation ===")
    m = report["metrics"]
    print(f"  pass_rate_on   {m['pass_rate_on']['value']:.3f} (n={m['pass_rate_on']['n']})")
    print(f"  pass_rate_off  {m['pass_rate_off']['value']:.3f} (n={m['pass_rate_off']['n']})")
    print(f"  pass_rate_delta        {report['pass_rate_delta']:+.3f}")
    print(f"  token_cost_on/off      {report['token_cost_on']} / {report['token_cost_off']}")
    print(f"  token_cost_reduction   {report['token_cost_reduction'] * 100:.1f}%")
    print(f"Saved: {out}")


if __name__ == "__main__":
    main()
