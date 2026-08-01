#!/usr/bin/env python3
"""SWE-bench Verified evaluation entry script.

Usage:
    # Verify phase (5 instances, quick pipeline check)
    python -m evaluation.swe_bench.run_eval --phase verify

    # Full phase (25 instances, complete subset)
    python -m evaluation.swe_bench.run_eval --phase full

    # Resume from last checkpoint
    python -m evaluation.swe_bench.run_eval --phase full --resume

    # With trajectory analysis (default ON) + HybridJudge
    python -m evaluation.swe_bench.run_eval --phase verify --judge

    # Export results to JSON
    python -m evaluation.swe_bench.run_eval --phase verify --export-json results.json

    # Export to LangSmith
    python -m evaluation.swe_bench.run_eval --phase verify --langsmith

    # Disable trajectory analysis
    python -m evaluation.swe_bench.run_eval --phase verify --no-trajectory

    # Custom timeout (e.g. 10 min per instance)
    python -m evaluation.swe_bench.run_eval --phase verify --timeout 600
"""

from __future__ import annotations

import argparse
import asyncio
from typing import TYPE_CHECKING

from evaluation.agent_bridge import AgentBridge
from evaluation.swe_bench.dataset import load_swe_bench, select_subset
from evaluation.swe_bench.environment import RepoEnvironment
from evaluation.swe_bench.evaluator import TestEvaluator
from evaluation.swe_bench.runner import SWEBenchRunner, DEFAULT_TIMEOUT
from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

if TYPE_CHECKING:
    from evaluation.judges.hybrid_judge import HybridJudge


async def main() -> None:
    """Run SWE-bench evaluation."""
    parser = argparse.ArgumentParser(
        description="Run SWE-bench Verified evaluation"
    )
    parser.add_argument(
        "--phase",
        choices=["verify", "full"],
        default="verify",
        help="Evaluation phase: 'verify' (5 instances) or 'full' (25 instances)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from last checkpoint (skip completed instances)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"Agent timeout per instance in seconds (default: {DEFAULT_TIMEOUT})",
    )
    parser.add_argument(
        "--results-dir",
        type=str,
        default=None,
        help="Results output directory (default: swe_bench_results)",
    )
    parser.add_argument(
        "--parquet",
        type=str,
        default=None,
        help="Custom path to SWE-bench parquet file",
    )
    parser.add_argument(
        "--no-trajectory",
        action="store_true",
        help="Disable trajectory analysis (enabled by default)",
    )
    parser.add_argument(
        "--judge",
        action="store_true",
        help="Enable HybridJudge (LLM-as-Judge + RuleJudge) semantic scoring",
    )
    parser.add_argument(
        "--langsmith",
        action="store_true",
        help="Export results to LangSmith after evaluation",
    )
    parser.add_argument(
        "--export-json",
        type=str,
        default=None,
        help="Export results to a JSON file after evaluation",
    )
    args = parser.parse_args()

    # 1. Load dataset and select subset.
    print("[1/4] Loading SWE-bench Verified dataset...")
    instances = load_swe_bench(args.parquet)
    print(f"  Loaded {len(instances)} instances")

    subset = select_subset(instances, phase=args.phase)
    print(f"  Selected {len(subset)} instances for phase='{args.phase}'")
    for inst in subset:
        print(f"    {inst.instance_id} | {inst.repo} | {inst.difficulty}")

    # 2. Create agent bridge.
    print("\n[2/4] Creating agent bridge...")
    from mini_opencode.agents.coding_agent import create_coding_agent

    agent = create_coding_agent()
    bridge = AgentBridge(agent)
    print(f"  Agent bridge created (timeout={args.timeout}s per instance)")

    # 3. Create environment, evaluator, runner, and optional components.
    print("\n[3/4] Setting up SWEBenchRunner...")
    env_manager = RepoEnvironment()
    test_evaluator = TestEvaluator()

    # Trajectory analyzer (enabled by default).
    enable_trajectory = not args.no_trajectory
    trajectory_analyzer = TrajectoryAnalyzer() if enable_trajectory else None
    print(f"  Trajectory analysis: {'ON' if enable_trajectory else 'OFF'}")

    # HybridJudge (optional).
    hybrid_judge = None
    if args.judge:
        hybrid_judge = _create_hybrid_judge()
        print("  HybridJudge: ON")
    else:
        print("  HybridJudge: OFF (use --judge to enable)")

    runner = SWEBenchRunner(
        agent_bridge=bridge,
        env_manager=env_manager,
        test_evaluator=test_evaluator,
        results_dir=args.results_dir,
        agent_timeout=args.timeout,
        trajectory_analyzer=trajectory_analyzer,
        hybrid_judge=hybrid_judge,
    )
    print(f"  Results dir: {runner._results_dir}")

    # 4. Run evaluation.
    print(f"\n[4/4] Running evaluation (phase={args.phase}, resume={args.resume})...")
    result = await runner.run_subset(
        subset,
        phase=args.phase,
        resume=args.resume,
        enable_trajectory=enable_trajectory,
        enable_judge=args.judge,
    )

    # Print summary.
    print("\n" + "=" * 60)
    print("SWE-bench Verified Evaluation Results")
    print("=" * 60)
    print(f"  Phase:          {args.phase}")
    print(f"  Total:          {result.total}")
    print(f"  Resolved:       {result.resolved}")
    print(f"  Unresolved:     {result.unresolved}")
    print(f"  Resolve Rate:   {result.resolve_rate:.1%}")
    print(f"  Timestamp:      {result.timestamp}")
    print()

    # Per-instance details.
    for r in result.results:
        status = "RESOLVED" if r.resolved else "UNRESOLVED"
        if r.error:
            status = f"ERROR ({r.error[:50]})"
        f2p_pass = sum(1 for t in r.fail_to_pass_results if t.passed)
        f2p_total = len(r.fail_to_pass_results)
        p2p_pass = sum(1 for t in r.pass_to_pass_results if t.passed)
        p2p_total = len(r.pass_to_pass_results)

        # Trajectory summary.
        traj_info = ""
        if r.trajectory:
            traj_info = (
                f" | tools: {r.trajectory.get('tool_calls_count', 0)}"
                f"  explore: {r.trajectory.get('exploration_ratio', 0):.0%}"
                f"  modify: {r.trajectory.get('modification_ratio', 0):.0%}"
            )

        # Judge summary.
        judge_info = ""
        if r.judge_scores:
            avg_score = sum(r.judge_scores.values()) / max(len(r.judge_scores), 1)
            judge_info = f" | judge: {avg_score:.2f}"

        print(
            f"  {r.instance_id:40s} | {status:12s} | "
            f"F2P: {f2p_pass}/{f2p_total}  P2P: {p2p_pass}/{p2p_total}  | "
            f"{r.elapsed_ms/1000:.1f}s"
            f"{traj_info}"
            f"{judge_info}"
        )

    print("\n" + "=" * 60)

    # Trajectory summary table.
    traj_results = [r for r in result.results if r.trajectory]
    if traj_results:
        print("\nTrajectory Analysis Summary:")
        print("-" * 60)
        avg_tools = sum(r.trajectory.get("tool_calls_count", 0) for r in traj_results) / len(traj_results)
        avg_explore = sum(r.trajectory.get("exploration_ratio", 0) for r in traj_results) / len(traj_results)
        avg_modify = sum(r.trajectory.get("modification_ratio", 0) for r in traj_results) / len(traj_results)
        avg_lines_added = sum(r.trajectory.get("lines_added", 0) for r in traj_results) / len(traj_results)
        avg_lines_removed = sum(r.trajectory.get("lines_removed", 0) for r in traj_results) / len(traj_results)
        print(f"  Avg tool calls:    {avg_tools:.1f}")
        print(f"  Avg explore ratio:  {avg_explore:.1%}")
        print(f"  Avg modify ratio:   {avg_modify:.1%}")
        print(f"  Avg lines changed:  +{avg_lines_added:.1f} / -{avg_lines_removed:.1f}")
        print("-" * 60)

    # Judge summary table.
    judge_results = [r for r in result.results if r.judge_scores]
    if judge_results:
        print("\nHybridJudge Summary:")
        print("-" * 60)
        for r in judge_results:
            avg = sum(r.judge_scores.values()) / max(len(r.judge_scores), 1)
            print(f"  {r.instance_id:40s} | composite: {avg:.3f}")
        print("-" * 60)

    results_file = runner._results_dir / f"swe_bench_{args.phase}.json"
    print(f"\nResults saved to: {results_file}")

    # Export to JSON if requested.
    if args.export_json:
        from evaluation.swe_bench.langsmith_adapter import results_to_json
        results_to_json(result.results, args.export_json)
        print(f"Exported to JSON: {args.export_json}")

    # Export to LangSmith if requested.
    if args.langsmith:
        from evaluation.swe_bench.langsmith_adapter import export_results_to_langsmith
        export_results_to_langsmith(
            result.results,
            project_name=f"SWE-bench-{args.phase}",
        )
        print(f"Exported to LangSmith project: SWE-bench-{args.phase}")


def _create_hybrid_judge() -> "HybridJudge":
    """Create a default HybridJudge instance.

    Returns:
        A configured HybridJudge with default RuleJudge + LLMJudge.
    """
    from evaluation.judges.rule_judge import RuleJudge
    from evaluation.judges.llm_judge import LLMJudge
    from evaluation.judges.hybrid_judge import HybridJudge

    rule_judge = RuleJudge()
    llm_judge = LLMJudge()
    return HybridJudge(
        rule_judge=rule_judge,
        llm_judge=llm_judge,
        rule_weight=0.4,
        llm_weight=0.6,
    )


if __name__ == "__main__":
    asyncio.run(main())
