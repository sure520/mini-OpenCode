"""PRDBench evaluation CLI entry point.

Usage::

    python -m evaluation.prdbench.run_eval --phase verify
    python -m evaluation.prdbench.run_eval --phase full --results-dir ./results
    python -m evaluation.prdbench.run_eval --task-ids 1,2,5 --no-trajectory
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> None:
    """Run PRDBench evaluation from CLI."""
    parser = argparse.ArgumentParser(
        description="PRDBench Evaluation Runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--prdbench-root",
        type=str,
        default=None,
        help="Path to PRDBench/PRDBench/ directory (default: D:\\python\\code\\eval\\PRDBench\\PRDBench)",
    )
    parser.add_argument(
        "--phase",
        type=str,
        default="verify",
        choices=["verify", "full"],
        help="Evaluation phase: verify (3 tasks) or full (50 tasks)",
    )
    parser.add_argument(
        "--task-ids",
        type=str,
        default=None,
        help="Comma-separated list of task IDs (overrides --phase)",
    )
    parser.add_argument(
        "--results-dir",
        type=str,
        default="./evaluation_results/prdbench",
        help="Directory for saving results",
    )
    parser.add_argument(
        "--workspace-dir",
        type=str,
        default="./prdbench_workspaces",
        help="Directory for task workspaces",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=600,
        help="Agent timeout per task in seconds",
    )
    parser.add_argument(
        "--no-trajectory",
        action="store_true",
        help="Disable trajectory analysis",
    )
    parser.add_argument(
        "--proxy",
        type=str,
        default=None,
        help="HTTP proxy URL (e.g., http://127.0.0.1:7897)",
    )

    args = parser.parse_args()

    # Set proxy if specified
    if args.proxy:
        import os
        os.environ["HTTP_PROXY"] = args.proxy
        os.environ["HTTPS_PROXY"] = args.proxy

    # Import heavy dependencies after argument parsing
    import asyncio

    from evaluation.prdbench.dataset import load_prdbench, select_subset
    from evaluation.prdbench.runner import PRDBenchRunner
    from evaluation.prdbench.workspace import PRDWorkspace

    print(f"\n{'='*60}")
    print(f"  PRDBench Evaluation Runner")
    print(f"{'='*60}")

    # 1. Load dataset
    print(f"\n[1/4] Loading PRDBench dataset...")
    tasks = load_prdbench(args.prdbench_root)
    print(f"  Loaded {len(tasks)} tasks")

    # 2. Select subset
    task_ids = None
    if args.task_ids:
        task_ids = [int(x.strip()) for x in args.task_ids.split(",")]

    selected = select_subset(tasks, phase=args.phase, task_ids=task_ids)
    print(f"  Selected {len(selected)} tasks (phase={args.phase})")

    # 3. Setup workspace and runner
    print(f"\n[2/4] Setting up PRDBenchRunner...")
    workspace = PRDWorkspace(base_dir=args.workspace_dir)
    results_dir = Path(args.results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)

    # Create agent bridge (requires LangGraph agent)
    bridge = _create_agent_bridge()

    enable_trajectory = not args.no_trajectory
    runner = PRDBenchRunner(
        agent_bridge=bridge,
        workspace=workspace,
        results_dir=results_dir,
        agent_timeout=args.timeout,
        enable_trajectory=enable_trajectory,
    )
    print(f"  Trajectory analysis: {'ON' if enable_trajectory else 'OFF'}")
    print(f"  Workspace: {workspace.base_dir}")
    print(f"  Results: {results_dir}")

    # 4. Run evaluation
    print(f"\n[3/4] Running evaluation...")
    suite_result = asyncio.run(runner.run_subset(selected))

    # 5. Display results
    print(f"\n[4/4] Results Summary")
    print(f"{'='*60}")
    print(f"  Total:     {suite_result.total}")
    print(f"  Completed: {suite_result.completed}")
    print(f"  Failed:    {suite_result.failed}")
    print(f"  Avg Score: {suite_result.avg_score:.2%}")
    print(f"{'='*60}")

    # Per-task breakdown
    for r in suite_result.results:
        status = "ERR" if r.error else f"{r.score:.0%}"
        print(f"  Task {r.task_id:>2}: {status:>5}  ({r.total_score}/{r.max_possible})")

    # Save final results
    final_path = results_dir / "prdbench_results.json"
    import json

    with open(final_path, "w", encoding="utf-8") as f:
        json.dump(suite_result.to_dict(), f, ensure_ascii=False, indent=2)
    print(f"\nResults saved to: {final_path}")

    # Cleanup workspaces
    workspace.cleanup_all()


def _create_agent_bridge():
    """Create an AgentBridge with the project's coding agent.

    Returns:
        Configured AgentBridge instance.
    """
    try:
        from mini_opencode.agents.coding_agent import create_coding_agent
        from evaluation.agent_bridge import AgentBridge

        agent = create_coding_agent()
        return AgentBridge(agent_graph=agent)
    except (ImportError, Exception) as e:
        print(f"  WARNING: Could not import coding agent: {e}")
        print(f"  Falling back to mock bridge for testing...")
        from evaluation.agent_bridge import AgentBridge
        from unittest.mock import MagicMock

        mock_graph = MagicMock()
        return AgentBridge(agent_graph=mock_graph)


if __name__ == "__main__":
    main()
