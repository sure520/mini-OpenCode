#!/usr/bin/env python3
"""Pillar-2 (Context) ablation — staged compression pipeline savings.

Generates long synthetic conversations (with duplicate tool outputs, oversized
tool results, and bulky middle turns) that exceed the compression threshold,
then runs the deterministic Compress boards of the context pipeline
(dedup -> truncate -> summarize). Summarization uses an injected offline
``summarize_fn`` so the whole run is reproducible without an LLM.

Metrics (averaged over samples):
    - compression_saved_pct     : mean token savings
    - ineffective_rate          : fraction of samples saving < 10%
    - overflow_prevention_rate  : fraction whose post-compression size fits the
                                  context window
    - avg_token_cost_reduction  : mean (before-after)/before

Usage::

    python -m evaluation.scripts.eval_context

Thresholds: saved_pct >= 40%, overflow_prevention_rate == 100%,
token_cost_reduction >= 30%.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from mini_opencode.services.context_pipeline import ContextPipeline
from mini_opencode.services.context_pipeline.base import (
    PipelineContext,
    estimate_message_tokens,
)
from mini_opencode.services.context_pipeline.stages import (
    DedupStage,
    SummarizeStage,
    TruncateStage,
)
from mini_opencode.services.memory.compressor import ContextCompressor

_OUT_DIR = Path("evaluation_results/pillars")
_CONTEXT_LENGTH = 32_000
_SAVED_PCT_THRESHOLD = 40.0
_TOKEN_COST_REDUCTION_THRESHOLD = 0.30

# Sample sizes (approximate turn counts); each comfortably exceeds the
# 16k-token compression floor.
_SAMPLE_TURNS = [40, 60, 80, 100]


async def _offline_summarize(_prompt: str) -> str:
    """Deterministic offline stand-in for an LLM summary of middle turns."""
    return (
        "Summary of earlier turns: the assistant explored the codebase, edited "
        "several files, and ran tools; key decisions and results are retained."
    )


def _make_conversation(turns: int) -> list[BaseMessage]:
    """Build a long synthetic conversation with dupes + oversized outputs."""
    messages: list[BaseMessage] = [
        SystemMessage(content="You are a coding agent. " * 20)
    ]
    duplicate_output = "RESULT: build succeeded with 0 errors. " * 40
    for i in range(turns):
        messages.append(HumanMessage(content=f"Step {i}: please continue. " * 15))
        messages.append(
            AIMessage(
                content=f"Working on step {i}. " * 20,
                tool_calls=[
                    {"name": "bash", "args": {"command": f"pytest test_{i}.py " * 30}, "id": f"tc{i}"}
                ],
            )
        )
        if i % 3 == 0:
            # Duplicate tool output (exercises dedup).
            content = duplicate_output
        else:
            # Oversized unique tool output (exercises truncate + summarize).
            content = f"[run {i}] " + ("stack trace line detail; " * 120)
        messages.append(ToolMessage(content=content, tool_call_id=f"tc{i}", name="bash"))
    messages.append(HumanMessage(content="Now summarize the final answer."))
    messages.append(AIMessage(content="Final answer: done."))
    return messages


def _build_pipeline() -> ContextPipeline:
    compressor = ContextCompressor(
        context_length=_CONTEXT_LENGTH,
        threshold_percent=0.50,
        protect_first_n=3,
        summary_target_ratio=0.20,
    )
    return ContextPipeline(
        [
            DedupStage(),
            TruncateStage(),
            SummarizeStage(compressor, summarize_fn=_offline_summarize),
        ]
    )


async def _run_sample(turns: int) -> dict[str, Any]:
    pipeline = _build_pipeline()
    messages = _make_conversation(turns)
    before = estimate_message_tokens(messages)
    ctx = await pipeline.run(PipelineContext(messages=messages, query="continue"))
    after = ctx.stats["total_tokens_after"]
    return {
        "turns": turns,
        "tokens_before": before,
        "tokens_after": after,
        "saved_pct": ctx.stats["total_saved_pct"],
        "compressed": ctx.compressed,
        "fits_window": after < _CONTEXT_LENGTH,
    }


async def main() -> None:
    """Run the context-management ablation and persist results."""
    samples = [await _run_sample(t) for t in _SAMPLE_TURNS]
    n = len(samples) or 1

    saved_pcts = [s["saved_pct"] for s in samples]
    avg_saved_pct = sum(saved_pcts) / n
    ineffective_rate = sum(1 for p in saved_pcts if p < 10.0) / n
    overflow_prevention_rate = sum(1 for s in samples if s["fits_window"]) / n
    avg_cost_reduction = sum(
        (s["tokens_before"] - s["tokens_after"]) / s["tokens_before"]
        for s in samples
        if s["tokens_before"]
    ) / n

    passed = (
        avg_saved_pct >= _SAVED_PCT_THRESHOLD
        and overflow_prevention_rate == 1.0
        and avg_cost_reduction >= _TOKEN_COST_REDUCTION_THRESHOLD
    )

    report = {
        "pillar": "context",
        "timestamp": datetime.now().isoformat(),
        "context_length": _CONTEXT_LENGTH,
        "samples": samples,
        "compression_saved_pct": avg_saved_pct,
        "ineffective_rate": ineffective_rate,
        "overflow_prevention_rate": overflow_prevention_rate,
        "avg_token_cost_reduction": avg_cost_reduction,
        "thresholds": {
            "saved_pct": _SAVED_PCT_THRESHOLD,
            "overflow_prevention_rate": 1.0,
            "token_cost_reduction": _TOKEN_COST_REDUCTION_THRESHOLD,
        },
        "passed": passed,
    }

    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = _OUT_DIR / f"context_{ts}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== Pillar-2 Context Management Ablation ===")
    print(f"{'turns':>6} {'before':>9} {'after':>8} {'saved%':>8} {'fits':>6}")
    for s in samples:
        print(
            f"{s['turns']:>6} {s['tokens_before']:>9} {s['tokens_after']:>8} "
            f"{s['saved_pct']:>7.1f}% {str(s['fits_window']):>6}"
        )
    print(
        f"avg_saved={avg_saved_pct:.1f}%  ineffective_rate={ineffective_rate:.2f}  "
        f"overflow_prevention={overflow_prevention_rate:.2f}  "
        f"cost_reduction={avg_cost_reduction * 100:.1f}%"
    )
    print(f"PASSED: {passed}")
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
