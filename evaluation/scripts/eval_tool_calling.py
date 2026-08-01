#!/usr/bin/env python3
"""Pillar-1b (Tool Calling) evaluation — BFCL AST-level function calling.

Binds each BFCL case's candidate functions to a tool-capable LLM (single-turn,
no full agent loop to control cost), then AST-checks the produced ``tool_calls``
against BFCL gold answers (function name + required params + value equivalence).

Covers the four core single-turn scenarios:

    - ``simple``       : single function, single call
    - ``multiple``     : choose the right function from several
    - ``parallel``     : multiple calls in one turn
    - ``irrelevance``  : no suitable function -> must NOT call (false-call metric)

All metrics carry a Wilson 95% CI and a saturation flag (plan §0 discipline).
Results are written to ``evaluation/evaluation_results/pillars/tool_calling_<ts>.json``.

Usage::

    python -m evaluation.scripts.eval_tool_calling                    # smoke (20/scenario)
    python -m evaluation.scripts.eval_tool_calling --sample-size 100  # larger
    python -m evaluation.scripts.eval_tool_calling --full             # all cases
"""

from __future__ import annotations

import argparse
import asyncio
from typing import Any

from evaluation.adapters.bfcl_adapter import (
    BFCLCase,
    check_tool_calls,
    function_to_schema,
    load_bfcl_cases,
)
from evaluation.metrics import (
    DEFAULT_MODEL,
    build_report,
    filter_split,
    proportion_metric,
    write_report,
)

_SCENARIOS = ("simple", "multiple", "parallel", "irrelevance")
_THRESHOLDS = {"overall_accuracy": 0.70, "irrelevance_detection": 0.60}


def _extract_tool_calls(message: Any) -> list[dict[str, Any]]:
    """Pull ``{name, args}`` dicts from an AIMessage's tool_calls."""
    calls = getattr(message, "tool_calls", None) or []
    out: list[dict[str, Any]] = []
    for tc in calls:
        if isinstance(tc, dict):
            out.append({"name": tc.get("name", ""), "args": tc.get("args", {}) or {}})
    return out


async def _eval_case(model: Any, case: BFCLCase, sem: asyncio.Semaphore) -> dict[str, Any]:
    """Bind the case functions, invoke once, and AST-check the result."""
    tools = [function_to_schema(f)[0] for f in case.functions]
    async with sem:
        try:
            bound = model.bind_tools(tools)
            resp = await bound.ainvoke(case.question)
            calls = _extract_tool_calls(resp)
            check = check_tool_calls(calls, case)
            check["error"] = None
        except Exception as exc:  # pragma: no cover - env-dependent
            check = {"correct": False, "made_call": False, "reason": "error", "error": str(exc)}
    check["scenario"] = case.scenario
    check["case_id"] = case.case_id
    return check


def _sample(cases: list[BFCLCase], size: int | None) -> list[BFCLCase]:
    return cases if size is None else cases[:size]


async def _run(
    sample_size: int | None, model_name: str, concurrency: int, split: str = "all"
) -> dict[str, Any]:
    from evaluation.metrics.model_factory import build_eval_model

    model = build_eval_model(model_name, temperature=0.0, max_tokens=1024)
    sem = asyncio.Semaphore(concurrency)

    per_scenario: dict[str, list[dict[str, Any]]] = {}
    degraded_total = 0
    functions_total = 0
    for scenario in _SCENARIOS:
        scenario_cases = filter_split(load_bfcl_cases(scenario), lambda c: c.case_id, split)
        cases = _sample(scenario_cases, sample_size)
        for c in cases:
            functions_total += len(c.functions)
            degraded_total += len(c.degraded_params)
        results = await asyncio.gather(*(_eval_case(model, c, sem) for c in cases))
        per_scenario[scenario] = list(results)

    # --- Aggregate ---
    metrics: dict[str, dict[str, Any]] = {}
    stratified: dict[str, Any] = {}
    all_correct = 0
    all_n = 0
    for scenario, results in per_scenario.items():
        n = len(results)
        correct = sum(1 for r in results if r["correct"])
        all_correct += correct
        all_n += n
        key = "irrelevance_detection" if scenario == "irrelevance" else f"{scenario}_accuracy"
        metrics[key] = proportion_metric(correct, n)
        stratified[scenario] = {
            "n": n,
            "correct": correct,
            "accuracy": correct / n if n else 0.0,
            "ci_low": metrics[key]["ci_low"],
            "ci_high": metrics[key]["ci_high"],
        }

    metrics["overall_accuracy"] = proportion_metric(all_correct, all_n)

    # False-call rate on irrelevance (spurious calls when none expected).
    irr = per_scenario["irrelevance"]
    false_calls = sum(1 for r in irr if r["made_call"])
    metrics["false_call_rate"] = proportion_metric(false_calls, len(irr))

    passed = (
        metrics["overall_accuracy"]["value"] >= _THRESHOLDS["overall_accuracy"]
        and metrics["irrelevance_detection"]["value"] >= _THRESHOLDS["irrelevance_detection"]
    )
    degraded_rate = degraded_total / functions_total if functions_total else 0.0

    return build_report(
        pillar="tool_calling",
        metrics=metrics,
        n_samples=all_n,
        model=model_name,
        thresholds=_THRESHOLDS,
        stratified=stratified,
        passed=passed,
        extra={
            "benchmark": "BFCL_v3",
            "degraded_param_rate": degraded_rate,
            "sample_size_per_scenario": sample_size,
            "split": split,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="BFCL tool-calling evaluation")
    parser.add_argument("--sample-size", type=int, default=20, help="cases per scenario (smoke=20)")
    parser.add_argument("--full", action="store_true", help="use all cases per scenario")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--split", choices=["dev", "holdout", "all"], default="all")
    args = parser.parse_args()

    size = None if args.full else args.sample_size
    report = asyncio.run(_run(size, args.model, args.concurrency, args.split))
    out = write_report(report, prefix="tool_calling")

    print("=== Pillar-1b Tool Calling (BFCL) ===")
    for name, m in report["metrics"].items():
        print(f"  {name:<22} {m['value']:.3f}  CI[{m['ci_low']:.3f},{m['ci_high']:.3f}]  n={m['n']}")
    print(f"  degraded_param_rate    {report['degraded_param_rate']:.3f}")
    print(f"PASSED: {report['passed']}  saturated: {report['saturated']}")
    print(f"Saved: {out}")


if __name__ == "__main__":
    main()
