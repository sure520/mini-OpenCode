#!/usr/bin/env python3
"""独立评测运行入口 — 不依赖 TUI / AgentController。

用法:
    python evaluation/scripts/run_eval.py code_generation
    python evaluation/scripts/run_eval.py humaneval_subset --concurrent 3
    python evaluation/scripts/run_eval.py bug_fix --resume
"""

import asyncio
import argparse
from pathlib import Path

from mini_opencode.agents.coding_agent import create_coding_agent
from evaluation.agent_bridge import AgentBridge
from evaluation.eval_runner import EvalRunner
from evaluation.judges.rule_judge import RuleJudge
from evaluation.judges.llm_judge import LLMJudge
from evaluation.judges.hybrid_judge import HybridJudge
from evaluation.report_generator import ReportGenerator


async def main() -> None:
    """Run evaluation dataset end-to-end."""
    parser = argparse.ArgumentParser(description="Run evaluation dataset")
    parser.add_argument("dataset", help="Dataset name (without .json)")
    parser.add_argument("--concurrent", type=int, default=1, help="Max concurrent evaluations")
    parser.add_argument("--resume", action="store_true", help="Resume from last checkpoint")
    parser.add_argument("--results-dir", type=str, default=None, help="Results output directory")
    args = parser.parse_args()

    datasets_dir = Path("evaluation/datasets")
    dataset_path = datasets_dir / f"{args.dataset}.json"

    if not dataset_path.exists():
        print(f"ERROR: Dataset not found: {dataset_path}")
        print(f"Available datasets: {[f.stem for f in datasets_dir.glob('*.json')]}")
        return

    # 组装评测链路
    agent = create_coding_agent()
    bridge = AgentBridge(agent)
    rule_judge = RuleJudge(project_dir=Path.cwd())
    llm_judge = LLMJudge()
    hybrid = HybridJudge(rule_judge, llm_judge)
    runner = EvalRunner(
        agent_bridge=bridge,
        hybrid_judge=hybrid,
        results_dir=args.results_dir,
        max_concurrent=args.concurrent,
    )

    print(f"Running dataset: {args.dataset} (concurrent={args.concurrent}, resume={args.resume})")
    result = await runner.run_dataset(dataset_path, resume=args.resume)

    # 生成并输出报告
    report = ReportGenerator.generate_eval_report(result)
    print(report)

    # 同时保存到文件
    results_dir = Path(args.results_dir) if args.results_dir else Path("eval_results")
    results_dir.mkdir(parents=True, exist_ok=True)
    report_file = results_dir / f"{args.dataset}_report.md"
    report_file.write_text(report, encoding="utf-8")
    print(f"\nReport saved to: {report_file}")


if __name__ == "__main__":
    asyncio.run(main())
