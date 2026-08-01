#!/usr/bin/env python3
"""Pillar-2 (Context) evaluation — real-trajectory compression + NIAH fidelity.

Two measurement modes over the staged compression pipeline (dedup → truncate →
summarize):

1. **Compression** (offline, deterministic summariser): each real SWE-smith
   trajectory is pushed through the pipeline; we report mean token savings and
   the overflow-prevention rate, stratified by token-size bucket, all with 95%
   CIs.
2. **NIAH fact retention** (LLM summariser + LLM QA): fact probes are injected at
   early/mid depth, the trajectory is compressed with a *real* summariser, then
   each probe question is answered from the compressed context. Retention is
   reported by injection depth.

The legacy synthetic mode is preserved behind ``--synthetic``.

Results → ``evaluation/evaluation_results/pillars/context_<ts>.json``.

Usage::

    python -m evaluation.scripts.eval_context --sample-size 30 --niah-samples 3
    python -m evaluation.scripts.eval_context --synthetic          # legacy
"""

from __future__ import annotations

import argparse
import asyncio
import re
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from evaluation.adapters.trajectory_loader import (
    LoadedTrajectory,
    inject_probes,
    load_trajectories,
)
from evaluation.metrics import (
    DEFAULT_MODEL,
    build_report,
    mean_metric,
    proportion_metric,
    write_report,
)
from evaluation.metrics.statistics import mean_ci
from mini_opencode.services.context_pipeline import ContextPipeline
from mini_opencode.services.context_pipeline.base import (
    PipelineContext,
    content_to_str,
    estimate_message_tokens,
)
from mini_opencode.services.context_pipeline.stages import (
    DedupStage,
    SummarizeStage,
    TruncateStage,
)
from mini_opencode.services.memory.compressor import ContextCompressor

_DEFAULT_CONTEXT_LENGTH = 16_000


async def _offline_summarize(_prompt: str) -> str:
    """Deterministic offline stand-in for an LLM summary of middle turns."""
    return (
        "Summary of earlier turns: the assistant explored the codebase, edited "
        "several files, and ran tools; key decisions and results are retained."
    )


def _build_pipeline(context_length: int, summarize_fn: Any) -> ContextPipeline:
    compressor = ContextCompressor(
        context_length=context_length,
        threshold_percent=0.50,
        protect_first_n=3,
        summary_target_ratio=0.20,
    )
    return ContextPipeline(
        [DedupStage(), TruncateStage(), SummarizeStage(compressor, summarize_fn=summarize_fn)]
    )


# --- Compression measurement (offline) ------------------------------------


async def _compress_one(
    messages: list[BaseMessage], context_length: int
) -> dict[str, Any]:
    pipeline = _build_pipeline(context_length, _offline_summarize)
    before = estimate_message_tokens(messages)
    ctx = await pipeline.run(PipelineContext(messages=list(messages), query="continue"))
    after = ctx.stats.get("total_tokens_after", estimate_message_tokens(ctx.messages))
    saved = ctx.stats.get(
        "total_saved_pct", (before - after) / before * 100 if before else 0.0
    )
    return {
        "tokens_before": before,
        "tokens_after": after,
        "saved_pct": saved,
        "compressed": ctx.compressed,
        "fits_window": after < context_length,
    }


async def _run_compression(
    trajectories: list[LoadedTrajectory], context_length: int
) -> dict[str, Any]:
    samples: list[dict[str, Any]] = []
    for t in trajectories:
        result = await _compress_one(t.messages, context_length)
        result["bucket"] = t.bucket
        result["instance_id"] = t.instance_id
        samples.append(result)

    fits = sum(1 for s in samples if s["fits_window"])
    saved_values = [s["saved_pct"] for s in samples if s["compressed"]]

    by_bucket: dict[str, Any] = {}
    for bucket in ("<30k", "30k-60k", ">60k"):
        grp = [s for s in samples if s["bucket"] == bucket]
        grp_saved = [s["saved_pct"] for s in grp if s["compressed"]]
        mean, lo, hi = mean_ci(grp_saved)
        by_bucket[bucket] = {
            "n": len(grp),
            "compressed": len(grp_saved),
            "saved_pct_mean": mean,
            "saved_pct_ci": [lo, hi],
        }

    return {
        "n": len(samples),
        "samples": samples,
        "saved_values": saved_values,
        "overflow_prevention": proportion_metric(fits, len(samples)),
        "by_bucket": by_bucket,
    }


def _answer_present(text: str, expected: str) -> bool:
    """Whether ``expected`` appears as a standalone token, unnegated.

    Uses word-boundary assertions so ``7`` does not match ``17`` and ``jwt`` does
    not match ``myjwt``, and rejects answers inside a negation window
    (``not/never/no/without/avoid …``) so ``NOT UTC`` is not counted as a hit.
    """
    expected = expected.strip().lower()
    pat = re.compile(rf"(?<![a-z0-9_]){re.escape(expected)}(?![a-z0-9_])")
    if not pat.search(text):
        return False
    negation = re.compile(r"\b(not|never|no|without|avoid|don'?t|didn'?t)\b[^.!?]{0,60}")
    return not any(pat.search(m.group(0)) for m in negation.finditer(text))


# --- NIAH fact retention (LLM) --------------------------------------------


def _messages_to_context(messages: list[BaseMessage]) -> str:
    lines: list[str] = []
    for m in messages:
        role = (
            "system" if isinstance(m, SystemMessage)
            else "user" if isinstance(m, HumanMessage)
            else "assistant" if isinstance(m, AIMessage)
            else "tool" if isinstance(m, ToolMessage)
            else "msg"
        )
        lines.append(f"[{role}] {content_to_str(m.content)}")
    return "\n".join(lines)


async def _run_niah(
    trajectories: list[LoadedTrajectory],
    context_length: int,
    model_name: str,
    concurrency: int,
) -> dict[str, Any]:
    from evaluation.metrics.model_factory import build_eval_model

    model = build_eval_model(model_name, temperature=0.0, max_tokens=256)

    async def _summarize(prompt: str) -> str:
        resp = await model.ainvoke(
            "Summarize the following agent conversation faithfully, preserving "
            "concrete facts (paths, decisions, parameter values):\n\n" + prompt
        )
        return str(getattr(resp, "content", "")) or "(summary unavailable)"

    sem = asyncio.Semaphore(concurrency)

    async def _qa(context: str, question: str, expected: str) -> bool:
        prompt = (
            "Answer the question using ONLY the conversation below. Reply with a "
            "short answer, or 'UNKNOWN' if the information is absent.\n\n"
            f"Conversation:\n{context}\n\nQuestion: {question}\nAnswer:"
        )
        async with sem:
            resp = await model.ainvoke(prompt)
        text = str(getattr(resp, "content", "")).strip().lower()
        return _answer_present(text, expected)

    depth_hits: dict[str, int] = {"early": 0, "mid": 0}
    depth_total: dict[str, int] = {"early": 0, "mid": 0}

    for t in trajectories:
        probed = inject_probes(t, n_probes=10)
        pipeline = _build_pipeline(context_length, _summarize)
        ctx = await pipeline.run(
            PipelineContext(messages=list(probed.messages), query="continue")
        )
        context_text = _messages_to_context(ctx.messages)
        checks = await asyncio.gather(
            *(_qa(context_text, p.question, p.answer) for p in probed.probes)
        )
        for probe, retained in zip(probed.probes, checks):
            depth_total[probe.depth] += 1
            depth_hits[probe.depth] += int(retained)

    early_n, mid_n = depth_total["early"], depth_total["mid"]
    overall_hits = depth_hits["early"] + depth_hits["mid"]
    overall_n = early_n + mid_n
    return {
        "n_trajectories": len(trajectories),
        "early": proportion_metric(depth_hits["early"], early_n),
        "mid": proportion_metric(depth_hits["mid"], mid_n),
        "overall": proportion_metric(overall_hits, overall_n),
    }


# --- Legacy synthetic mode -------------------------------------------------


def _make_synthetic(turns: int) -> list[BaseMessage]:
    messages: list[BaseMessage] = [SystemMessage(content="You are a coding agent. " * 20)]
    duplicate_output = "RESULT: build succeeded with 0 errors. " * 40
    for i in range(turns):
        messages.append(HumanMessage(content=f"Step {i}: please continue. " * 15))
        messages.append(
            AIMessage(
                content=f"Working on step {i}. " * 20,
                tool_calls=[{"name": "bash", "args": {"command": f"pytest test_{i}.py " * 30}, "id": f"tc{i}"}],
            )
        )
        content = duplicate_output if i % 3 == 0 else f"[run {i}] " + ("stack trace line detail; " * 120)
        messages.append(ToolMessage(content=content, tool_call_id=f"tc{i}", name="bash"))
    messages.append(HumanMessage(content="Now summarize the final answer."))
    messages.append(AIMessage(content="Final answer: done."))
    return messages


# --- Orchestration --------------------------------------------------------


async def run(
    sample_size: int,
    niah_samples: int,
    context_length: int,
    model_name: str,
    synthetic: bool,
    concurrency: int,
) -> dict[str, Any]:
    if synthetic:
        trajectories = [
            LoadedTrajectory(f"synthetic_{t}", _make_synthetic(t), 0, "<30k")
            for t in [40, 60, 80, 100][:sample_size or 4]
        ]
        niah_samples = 0
    else:
        trajectories = load_trajectories(limit=sample_size)

    comp = await _run_compression(trajectories, context_length)

    metrics: dict[str, dict[str, Any]] = {
        "compression_saved_pct": mean_metric(comp["saved_values"]),
        "overflow_prevention_rate": comp["overflow_prevention"],
    }
    stratified: dict[str, Any] = {"by_bucket": comp["by_bucket"]}

    fact_retention: dict[str, Any] = {}
    if niah_samples > 0:
        niah_trajs = trajectories[:niah_samples]
        niah = await _run_niah(niah_trajs, context_length, model_name, concurrency)
        metrics["fact_retention_early"] = niah["early"]
        metrics["fact_retention_mid"] = niah["mid"]
        metrics["fact_retention_overall"] = niah["overall"]
        fact_retention = {
            "early": niah["early"]["value"],
            "mid": niah["mid"]["value"],
            "overall": niah["overall"]["value"],
            "n_trajectories": niah["n_trajectories"],
        }
        stratified["fact_retention"] = fact_retention

    warnings_total = sum(len(t.conversion_warnings) for t in trajectories)
    return build_report(
        pillar="context",
        metrics=metrics,
        n_samples=len(trajectories),
        model=model_name if niah_samples > 0 else "none (offline compression)",
        stratified=stratified,
        extra={
            "mode": "synthetic" if synthetic else "real_trajectory",
            "context_length": context_length,
            "niah_samples": niah_samples,
            "conversion_warnings": warnings_total,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Context compression + NIAH evaluation")
    parser.add_argument("--sample-size", type=int, default=30, help="trajectories for compression")
    parser.add_argument("--niah-samples", type=int, default=3, help="trajectories for NIAH probing")
    parser.add_argument("--context-length", type=int, default=_DEFAULT_CONTEXT_LENGTH)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--synthetic", action="store_true", help="legacy synthetic dialogue mode")
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()

    report = asyncio.run(
        run(
            args.sample_size,
            args.niah_samples,
            args.context_length,
            args.model,
            args.synthetic,
            args.concurrency,
        )
    )
    out = write_report(report, prefix="context")

    print("=== Pillar-2 Context Evaluation ===")
    m = report["metrics"]
    csp = m["compression_saved_pct"]
    ovp = m["overflow_prevention_rate"]
    print(f"  compression_saved_pct  {csp['value']:.1f}% CI[{csp['ci_low']:.1f},{csp['ci_high']:.1f}] n={csp['n']}")
    print(f"  overflow_prevention    {ovp['value']:.3f} CI[{ovp['ci_low']:.3f},{ovp['ci_high']:.3f}] n={ovp['n']}")
    if "fact_retention" in report["stratified"]:
        fr = report["stratified"]["fact_retention"]
        print(f"  fact_retention  early={fr['early']:.3f} mid={fr['mid']:.3f} overall={fr['overall']:.3f}")
    print(f"  saturated: {report['saturated']}")
    print(f"Saved: {out}")


if __name__ == "__main__":
    main()
