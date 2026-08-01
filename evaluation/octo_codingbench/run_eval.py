"""OctoCodingBench evaluation CLI entry point.

Usage::

    python -m evaluation.octo_codingbench.run_eval --phase verify
    python -m evaluation.octo_codingbench.run_eval --phase full --judge
    python -m evaluation.octo_codingbench.run_eval --count 5 --no-docker
"""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    """Run OctoCodingBench evaluation from CLI."""
    parser = argparse.ArgumentParser(
        description="OctoCodingBench Evaluation Runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--jsonl-path",
        type=str,
        default=None,
        help="Path to OctoCodingBench.jsonl",
    )
    parser.add_argument(
        "--phase",
        type=str,
        default="verify",
        choices=["verify", "full"],
        help="Evaluation phase",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=None,
        help="Number of tasks to evaluate (overrides --phase)",
    )
    parser.add_argument(
        "--instance-ids",
        type=str,
        default=None,
        help="Comma-separated instance IDs to evaluate",
    )
    parser.add_argument(
        "--results-dir",
        type=str,
        default="./evaluation/evaluation_results/octo_codingbench",
        help="Directory for saving results",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=300,
        help="Agent timeout per task in seconds",
    )
    parser.add_argument(
        "--no-docker",
        action="store_true",
        help="Skip Docker container setup (for local testing)",
    )
    parser.add_argument(
        "--no-trajectory",
        action="store_true",
        help="Disable trajectory analysis",
    )
    parser.add_argument(
        "--judge",
        action="store_true",
        help="Enable LLM Judge for checklist evaluation",
    )
    parser.add_argument(
        "--network-mode",
        type=str,
        default="bridge",
        help="Docker network mode (bridge, host, none)",
    )
    parser.add_argument(
        "--proxy",
        type=str,
        default=None,
        help="HTTP proxy URL (e.g., http://127.0.0.1:7897)",
    )
    parser.add_argument(
        "--workspace-dir",
        type=str,
        default=None,
        help="Local workspace root for --no-docker mode (workspaces extracted from Docker images)",
    )

    args = parser.parse_args()

    # Set proxy if specified
    if args.proxy:
        import os

        os.environ["HTTP_PROXY"] = args.proxy
        os.environ["HTTPS_PROXY"] = args.proxy

    import asyncio

    from evaluation.octo_codingbench.dataset import (
        load_octo_codingbench,
        select_subset,
    )
    from evaluation.octo_codingbench.docker_manager import DockerManager
    from evaluation.octo_codingbench.runner import OctoCodingBenchRunner

    print(f"\n{'='*60}")
    print("  OctoCodingBench Evaluation Runner")
    print(f"{'='*60}")

    # 1. Load dataset
    print("\n[1/4] Loading OctoCodingBench dataset...")
    tasks = load_octo_codingbench(args.jsonl_path)
    print(f"  Loaded {len(tasks)} tasks")

    # 2. Select subset
    instance_ids = None
    if args.instance_ids:
        instance_ids = [x.strip() for x in args.instance_ids.split(",")]

    selected = select_subset(
        tasks, phase=args.phase, instance_ids=instance_ids, count=args.count
    )
    print(f"  Selected {len(selected)} tasks")

    # Show unique Docker images needed
    from evaluation.octo_codingbench.dataset import get_unique_images

    images = get_unique_images(selected)
    if images:
        print(f"  Docker images needed: {len(images)}")
        for img in images[:5]:
            print(f"    - {img}")

    # 3. Setup runner
    print("\n[2/4] Setting up OctoCodingBenchRunner...")
    results_dir = Path(args.results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)

    bridge = _create_agent_bridge()
    judge_bridge = _create_judge_bridge() if args.judge else None

    docker_manager = None
    if not args.no_docker:
        docker_manager = DockerManager(network_mode=args.network_mode)

    enable_trajectory = not args.no_trajectory
    runner = OctoCodingBenchRunner(
        agent_bridge=bridge,
        judge_bridge=judge_bridge,
        docker_manager=docker_manager,
        results_dir=results_dir,
        agent_timeout=args.timeout,
        enable_trajectory=enable_trajectory,
        use_docker=not args.no_docker,
        local_workspace_root=args.workspace_dir,
    )
    print(f"  Docker: {'ON' if not args.no_docker else 'OFF'}")
    print(f"  LLM Judge: {'ON' if judge_bridge else 'OFF'}")
    print(f"  Trajectory: {'ON' if enable_trajectory else 'OFF'}")
    print(f"  Results: {results_dir}")

    # 4. Run evaluation
    print("\n[3/4] Running evaluation...")
    suite_result = asyncio.run(runner.run_subset(selected))

    # 5. Display results
    print("\n[4/4] Results Summary")
    print(f"{'='*60}")
    print(f"  Total:        {suite_result.total}")
    print(f"  Completed:    {suite_result.completed}")
    print(f"  Failed:       {suite_result.failed}")
    print(f"  Avg Pass Rate: {suite_result.avg_pass_rate:.2%}")
    print(f"{'='*60}")

    for r in suite_result.results:
        status = "ERR" if r.error else f"{r.pass_rate:.0%}"
        print(
            f"  {r.instance_id[:40]:<40} {status:>5}  "
            f"({r.passed_checks}/{r.total_checks})"
        )

    # Save final results
    import json

    final_path = results_dir / "octo_codingbench_results.json"
    with open(final_path, "w", encoding="utf-8") as f:
        json.dump(suite_result.to_dict(), f, ensure_ascii=False, indent=2)
    print(f"\nResults saved to: {final_path}")

    # Cleanup Docker
    if docker_manager:
        asyncio.run(docker_manager.stop_all())


def _create_agent_bridge():
    """Create AgentBridge with the project's coding agent."""
    try:
        from mini_opencode.agents.coding_agent import create_coding_agent
        from evaluation.agent_bridge import AgentBridge

        agent = create_coding_agent()
        return AgentBridge(agent_graph=agent)
    except (ImportError, Exception) as e:
        print(f"  WARNING: Could not create agent bridge: {e}")
        print("  Falling back to mock bridge...")
        from evaluation.agent_bridge import AgentBridge
        from unittest.mock import MagicMock

        return AgentBridge(agent_graph=MagicMock())


def _create_judge_bridge():
    """Create AgentBridge for the LLM Judge."""
    try:
        from mini_opencode.agents.coding_agent import create_coding_agent
        from evaluation.agent_bridge import AgentBridge

        agent = create_coding_agent()
        return AgentBridge(agent_graph=agent)
    except (ImportError, Exception):
        print("  WARNING: Could not create judge bridge")
        return None


if __name__ == "__main__":
    main()
