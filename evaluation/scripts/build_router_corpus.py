"""Build an expanded, held-out RequestRouter evaluation dataset (plan step 1-4).

Generates 200+ routing cases whose phrasing is decoupled from the router's
keyword tables: an LLM is asked to write realistic developer requests for each
gold profile from neutral *task descriptions* (never the router's trigger
keywords), then a small deterministic seed set guarantees coverage even when no
model is available. The output augments ``datasets/pillars/intent_cases.json``'s
``router_cases`` list.

The generation prompt intentionally withholds the router rule keywords so the
resulting dataset measures generalisation rather than the rules restating
themselves.

Usage::

    python -m evaluation.scripts.build_router_corpus --target 220
    python -m evaluation.scripts.build_router_corpus --seed-only   # offline
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

_OUT = Path("evaluation/datasets/pillars/router_cases.json")

# Neutral task descriptions per profile — deliberately avoid the router's
# keyword tables (no "fix"/"bug"/"test"/"refactor"/"migrate" seeds here).
_PROFILE_BRIEFS: dict[str, list[str]] = {
    "debugger": [
        "the program raised a stack trace on startup and stopped",
        "an exception surfaces intermittently under load",
        "output is wrong for a specific input and needs diagnosis",
        "a crash report points at a null dereference",
        "the CI job aborts with a traceback nobody understands",
    ],
    "tester": [
        "a module has no automated coverage and needs some",
        "verify the parser behaves under edge cases with assertions",
        "a regression suite should guard the serializer",
        "confirm the API contract holds via automated checks",
        "measure how much of the package is exercised",
    ],
    "manager": [
        "a large multi-file rework spanning several packages",
        "moving the storage layer to a new backend across modules",
        "an end-to-end redesign of the request pipeline",
        "a staged, system-wide restructuring of the codebase",
        "designing the overall architecture for a new subsystem",
    ],
    "coding": [
        "add a small helper to format timestamps",
        "write a short script to read a CSV file",
        "add one attribute to an existing class",
        "implement a tiny utility to parse a json blob",
        "tweak a single function's return value",
    ],
}

_PLANNING_PROFILES = {"manager"}

# Deterministic seed cases (offline guarantee). Phrasings avoid literal router
# keywords where possible to keep the set genuinely held-out.
_SEED_CASES: list[dict[str, Any]] = [
    {"text": "登录流程抛出异常栈，帮我定位根因", "gold_profile": "debugger", "gold_need_planning": False},
    {"text": "the service throws a traceback on boot, diagnose it",
     "gold_profile": "debugger", "gold_need_planning": False},
    {"text": "程序在特定输入下崩溃，排查一下", "gold_profile": "debugger", "gold_need_planning": False},
    {"text": "给 parser 模块补充自动化测试", "gold_profile": "tester", "gold_need_planning": False},
    {"text": "add pytest coverage for the serializer utilities", "gold_profile": "tester", "gold_need_planning": False},
    {"text": "跑一遍单测统计覆盖率", "gold_profile": "tester", "gold_need_planning": False},
    {"text": "把存储层跨多个模块迁移到新后端，分步进行", "gold_profile": "manager", "gold_need_planning": True},
    {"text": "redesign the request pipeline end-to-end across packages",
     "gold_profile": "manager", "gold_need_planning": True},
    {"text": "对整个项目做系统性的架构重构", "gold_profile": "manager", "gold_need_planning": True},
    {"text": "在 utils 里加一个格式化时间的小函数", "gold_profile": "coding", "gold_need_planning": False},
    {"text": "write a short helper to parse a json blob", "gold_profile": "coding", "gold_need_planning": False},
    {"text": "给这个类补一个属性", "gold_profile": "coding", "gold_need_planning": False},
]


def _gen_prompt(profile: str, brief: str) -> str:
    plan_hint = (
        "This is a large, multi-step effort."
        if profile in _PLANNING_PROFILES
        else "This is a small, self-contained task."
    )
    return (
        "You are writing a realistic one-sentence developer request that a "
        "user would type to a coding assistant. Do NOT mention words like "
        "'fix', 'bug', 'debug', 'test', 'refactor', 'migrate', 'architecture' "
        "explicitly unless truly natural. Base it on this situation:\n"
        f"Situation: {brief}\n{plan_hint}\n"
        "Reply with ONLY the request sentence, no quotes, no preamble."
    )


def _clean(text: str) -> str:
    """Take the first meaningful line from a model reply."""
    for line in str(text).splitlines():
        stripped = line.strip().strip('"').strip("-*• ").strip()
        if len(stripped) > 8:
            return stripped
    return ""


def generate_llm_cases(
    per_profile: int, model_name: str = "deepseek-v4-flash", concurrency: int = 5
) -> list[dict[str, Any]]:
    """Generate router cases with an LLM (best-effort, concurrent; [] on failure).

    Issues generation requests in bounded rounds and retries empty/short
    replies until each profile reaches ``per_profile`` cases or the attempt
    budget is exhausted.
    """
    try:
        from evaluation.metrics.model_factory import build_eval_model

        model = build_eval_model(model_name, temperature=0.9, max_tokens=160)
    except Exception as exc:  # pragma: no cover - env-dependent
        print(f"[router-corpus] LLM unavailable, seed-only: {exc}")
        return []

    async def _run() -> list[dict[str, Any]]:
        sem = asyncio.Semaphore(concurrency)

        async def _one(profile: str, brief: str) -> dict[str, Any] | None:
            async with sem:
                try:
                    resp = await model.ainvoke(_gen_prompt(profile, brief))
                    text = _clean(getattr(resp, "content", ""))
                except Exception as exc:  # pragma: no cover - env-dependent
                    print(f"[router-corpus] generation error: {exc}")
                    return None
            if not text:
                return None
            return {
                "text": text,
                "gold_profile": profile,
                "gold_need_planning": profile in _PLANNING_PROFILES,
                "source": "llm",
            }

        collected: dict[str, list[dict[str, Any]]] = {p: [] for p in _PROFILE_BRIEFS}
        max_rounds = 10
        for _round in range(max_rounds):
            pending: list[tuple[str, str]] = []
            for profile, briefs in _PROFILE_BRIEFS.items():
                need = per_profile - len(collected[profile])
                for i in range(need):
                    pending.append((profile, briefs[(len(collected[profile]) + i) % len(briefs)]))
            if not pending:
                break
            results = await asyncio.gather(*(_one(p, b) for p, b in pending))
            seen = {c["text"] for lst in collected.values() for c in lst}
            for r in results:
                if r and r["text"] not in seen and len(collected[r["gold_profile"]]) < per_profile:
                    collected[r["gold_profile"]].append(r)
                    seen.add(r["text"])
        return [c for lst in collected.values() for c in lst]

    return asyncio.run(_run())


def build(target: int, model_name: str, seed_only: bool) -> dict[str, Any]:
    """Build the router corpus reaching at least ``target`` cases."""
    cases: list[dict[str, Any]] = [dict(c, source="seed") for c in _SEED_CASES]
    if not seed_only and len(cases) < target:
        per_profile = max(1, (target - len(cases)) // len(_PROFILE_BRIEFS) + 1)
        cases.extend(generate_llm_cases(per_profile, model_name))
    return {
        "description": (
            "Held-out RequestRouter evaluation cases. Phrasing decoupled from "
            "router keyword tables to measure generalisation (plan step 1-4)."
        ),
        "model": model_name,
        "count": len(cases),
        "router_cases": cases,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build held-out router corpus")
    parser.add_argument("--target", type=int, default=200)
    parser.add_argument("--model", default="deepseek-v4-flash")
    parser.add_argument("--seed-only", action="store_true")
    parser.add_argument("--out", default=str(_OUT))
    args = parser.parse_args()

    data = build(args.target, args.model, args.seed_only)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[router-corpus] wrote {data['count']} cases -> {out}")


if __name__ == "__main__":
    main()
