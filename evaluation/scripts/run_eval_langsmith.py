#!/usr/bin/env python3
"""LangSmith 评测入口 — 利用 LangSmith 平台编排评测实验。

用法::

    # 模式1: evaluate() 编排（推荐，结果自动同步到 LangSmith UI）
    python evaluation/scripts/run_eval_langsmith.py code_generation

    # 指定评测模式
    python evaluation/scripts/run_eval_langsmith.py code_generation --mode evaluate
    python evaluation/scripts/run_eval_langsmith.py code_generation --mode trajectory

    # 控制并发和轨迹评估
    python evaluation/scripts/run_eval_langsmith.py bug_fix --concurrent 3 --trajectory-mode superset

    # 指定 judge 模型
    python evaluation/scripts/run_eval_langsmith.py code_generation --judge-model deepseek/deepseek-chat

前置条件::

    1. 安装可选依赖: uv pip install mini-opencode[eval-langsmith]
       或直接安装: uv pip install langsmith openevals agentevals
    2. 设置环境变量: LANGSMITH_API_KEY, LANGSMITH_TRACING=true
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import warnings
from pathlib import Path
from typing import Any

# 确保项目根目录在 sys.path 中（从 evaluation/scripts/ 运行时需要）
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# ── 抑制第三方库噪音警告 ──────────────────────────────────
warnings.filterwarnings("ignore", category=UserWarning, module="pydantic")
warnings.filterwarnings("ignore", message=".*Pydantic serializer.*")
warnings.filterwarnings("ignore", message=".*PydanticSerialization.*")
logging.getLogger("LiteLLM").setLevel(logging.ERROR)
logging.getLogger("litellm").setLevel(logging.ERROR)
logging.getLogger("httpx").setLevel(logging.WARNING)
# 抑制 LangSmith/LangChain 内部 DEBUG 日志
logging.getLogger("langsmith").setLevel(logging.WARNING)
logging.getLogger("langchain").setLevel(logging.WARNING)

from dotenv import load_dotenv

load_dotenv()

import structlog

logger = structlog.get_logger(__name__)


def _parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(
        description="LangSmith 评测入口 — 利用 LangSmith 平台编排评测实验",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "dataset",
        help="数据集名称 (不含 .json)，如 code_generation, bug_fix",
    )
    parser.add_argument(
        "--mode",
        choices=["evaluate", "trajectory", "all"],
        default="all",
        help="评测模式: evaluate=仅 HybridJudge, trajectory=仅轨迹评估, all=两者兼有 (默认 all)",
    )
    parser.add_argument(
        "--concurrent",
        type=int,
        default=2,
        help="最大并发评测数 (默认 2)",
    )
    parser.add_argument(
        "--trajectory-mode",
        choices=["strict", "unordered", "subset", "superset"],
        default="superset",
        help="轨迹匹配模式 (默认 superset)",
    )
    parser.add_argument(
        "--judge-model",
        type=str,
        default="deepseek/deepseek-chat",
        help="轨迹评判 LLM 模型 (默认 deepseek/deepseek-chat)",
    )
    parser.add_argument(
        "--no-sync",
        action="store_true",
        help="跳过数据集同步到 LangSmith（使用已有 Dataset）",
    )
    parser.add_argument(
        "--experiment-prefix",
        type=str,
        default=None,
        help="实验前缀名（用于在 LangSmith UI 中区分实验）",
    )
    return parser.parse_args()


async def _run_evaluate_mode(
    dataset_path: Path,
    dataset_name: str,
    args: argparse.Namespace,
) -> None:
    """使用 LangSmith evaluate() 编排评测。

    这是推荐模式，评测结果会自动同步到 LangSmith UI，
    支持实验对比、回归检测和时间趋势追踪。
    """
    from langsmith import Client

    from evaluation.langsmith_dataset import sync_dataset_to_langsmith
    from evaluation.langsmith_evaluators import build_evaluator_suite
    from evaluation.judges.rule_judge import RuleJudge
    from evaluation.judges.llm_judge import LLMJudge
    from evaluation.judges.hybrid_judge import HybridJudge
    from evaluation.models import TaskDefinition

    # 1. 同步数据集到 LangSmith
    if not args.no_sync:
        print(f"[1/4] Syncing dataset to LangSmith: {dataset_name}")
        sync_dataset_to_langsmith(dataset_path, dataset_name)
    else:
        print(f"[1/4] Skipping dataset sync (--no-sync)")

    # 2. 构建评测组件
    print("[2/4] Building evaluators...")
    # 使用 agent 实际写入文件的目录（PROJECT_ROOT），而非当前工作目录
    from mini_opencode.project import project
    rule_judge = RuleJudge(project_dir=project.root_dir)
    llm_judge = LLMJudge()
    hybrid = HybridJudge(rule_judge, llm_judge)

    # 加载本地任务定义，用于构造 task_factory
    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    task_map: dict[str, TaskDefinition] = {
        t["name"]: TaskDefinition.from_dict(t)
        for t in data.get("tasks", [])
    }

    def task_factory(inputs: dict[str, Any]) -> TaskDefinition:
        """从 inputs 中找到对应的 TaskDefinition。"""
        # LangSmith 会传入 inputs，其中包含 prompt
        prompt = inputs.get("prompt", "")
        for name, task in task_map.items():
            if task.prompt == prompt:
                return task
        # fallback: 返回第一个 task
        if task_map:
            return next(iter(task_map.values()))
        raise ValueError("No task found matching the input prompt")

    include_trajectory = args.mode in ("trajectory", "all")
    include_hybrid = args.mode in ("evaluate", "all")

    evaluators = []
    if include_hybrid:
        from evaluation.langsmith_evaluators import create_hybrid_judge_evaluator

        evaluators.append(
            create_hybrid_judge_evaluator(
                hybrid_judge=hybrid,
                task_factory=task_factory,
            )
        )
        print("  + HybridJudge evaluator (sync)")

    if include_trajectory:
        from evaluation.langsmith_evaluators import (
            create_trajectory_match_evaluator,
            create_trajectory_judge_evaluator,
        )

        evaluators.append(
            create_trajectory_match_evaluator(mode=args.trajectory_mode)
        )
        print(f"  + Trajectory match evaluator (mode={args.trajectory_mode})")

        evaluators.append(
            create_trajectory_judge_evaluator(model=args.judge_model, with_reference=False)
        )
        print(f"  + Trajectory LLM judge (model={args.judge_model})")

    if not evaluators:
        print("ERROR: No evaluators configured. Check --mode.")
        return

    # 3. 定义 target function
    print("[3/4] Preparing target function...")

    # 延迟导入 agent，避免启动开销
    import concurrent.futures

    from mini_opencode.agents.coding_agent import create_coding_agent
    from evaluation.agent_bridge import AgentBridge, AgentBridgeResult

    agent = create_coding_agent()
    bridge = AgentBridge(agent)

    def _run_async_sync(coro: Any, timeout: int = 360) -> Any:
        """安全地在同步上下文中运行异步协程。

        自动检测是否在事件循环中：
        - 有运行中的循环 → 在新线程中运行 asyncio.run
        - 无运行中的循环 → 直接 asyncio.run
        """
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)

        # 已在事件循环中，在新线程里创建独立的事件循环
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(asyncio.run, coro)
            return future.result(timeout=timeout)

    def target(inputs: dict[str, Any]) -> dict[str, Any]:
        """LangSmith target function — 调用 agent 并返回结果。"""
        prompt = inputs.get("prompt", "")

        # ── 写入 initial_files（测试文件等）到 project root ──
        context = inputs.get("context", {})
        initial_files: dict[str, str] = context.get("initial_files", {})
        task_root = project.root_dir
        for rel_path, content in initial_files.items():
            file_path = task_root / rel_path
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(content, encoding="utf-8")
        # ──────────────────────────────────────────────────────

        try:
            result: AgentBridgeResult = _run_async_sync(
                bridge.invoke(prompt, collect_messages=include_trajectory),
                timeout=360,
            )
        except Exception as e:
            logger.error("target.agent_failed", prompt=prompt[:80], error=str(e))
            return {
                "output": "",
                "tool_trace": [],
                "elapsed_ms": 0,
                "error": f"Agent invocation failed: {e}",
            }

        output: dict[str, Any] = {
            "output": result.output,
            "tool_trace": result.tool_trace,
            "elapsed_ms": result.elapsed_ms,
            "error": result.error,
        }

        if include_trajectory:
            output["messages"] = result.messages

        return output

    # 4. 运行评测
    print(f"[4/4] Running evaluation (concurrent={args.concurrent})...")
    client = Client()

    experiment_prefix = args.experiment_prefix or f"eval-{dataset_name}"

    try:
        experiment_results = client.evaluate(
            target,
            data=dataset_name,
            evaluators=evaluators,
            experiment_prefix=experiment_prefix,
            max_concurrency=args.concurrent,
        )
    except Exception as e:
        logger.error("evaluate.call_failed", error=str(e))
        print(f"\n{'='*60}")
        print(f"ERROR: client.evaluate() failed: {e}")
        print(f"{'='*60}")
        import traceback
        traceback.print_exc()
        return

    print(f"\n{'='*60}")
    print("Evaluation complete!")
    print(f"Experiment: {experiment_prefix}")
    print(f"Results: {experiment_results}")
    print(f"{'='*60}")

    # 5. 生成 LLM 总结报告
    print("\n[5/5] Generating LLM summary report...")
    try:
        from evaluation.report_generator import ReportGenerator

        report = await ReportGenerator.generate_llm_summary_report(
            experiment_results,
            dataset_name,
            output_dir=Path("evaluation/exports"),
        )
        print(report)
    except Exception as e:
        logger.error("report.generation_failed", error=str(e))
        print(f"WARNING: LLM summary report generation failed: {e}")
        # ── 兜底：从 to_pandas() 直接打印基础指标 ──
        _print_fallback_metrics(experiment_results)


def _run_pytest_mode(dataset_name: str, args: argparse.Namespace) -> None:
    """使用 pytest + @pytest.mark.langsmith 运行评测。

    适合 CI/CD 场景，评测用例以 pytest 测试函数的形式组织。
    """
    import subprocess

    test_file = Path(__file__).parent.parent / "tests" / "test_langsmith_evals.py"

    if not test_file.exists():
        print(f"ERROR: Test file not found: {test_file}")
        print("Run with --mode evaluate instead, or create the test file first.")
        return

    cmd = [
        sys.executable, "-m", "pytest",
        str(test_file),
        "--langsmith-output",
        "-v",
        "-k", dataset_name,
    ]

    env_vars = {
        "LANGSMITH_TEST_SUITE": f"eval-{dataset_name}",
    }

    print(f"Running pytest: {' '.join(cmd)}")
    print(f"LANGSMITH_TEST_SUITE={env_vars['LANGSMITH_TEST_SUITE']}")

    import os
    env = os.environ.copy()
    env.update(env_vars)

    result = subprocess.run(cmd, env=env)
    sys.exit(result.returncode)


def _print_fallback_metrics(experiment_results: Any) -> None:
    """从 ExperimentResults.to_pandas() 直接打印基础评测指标。

    ExperimentResults 不是 dict，是 LangSmith 专用对象，
    需要通过 .to_pandas() 提取数据。
    """
    print(f"\n{'='*60}")
    print("Fallback Metrics Summary")
    print(f"{'='*60}")

    exp_name = getattr(experiment_results, "experiment_name", "unknown")
    print(f"Experiment: {exp_name}")

    try:
        df = experiment_results.to_pandas()
        total = len(df)
        print(f"Total examples: {total}")

        # 提取 feedback 列统计
        for col in sorted(df.columns):
            if col.startswith("feedback."):
                name = col.replace("feedback.", "")
                values = df[col].dropna()
                if len(values) > 0:
                    avg = values.mean()
                    try:
                        passed = (values > 0).sum()
                    except Exception:
                        passed = "?"
                    print(f"  {name}: avg={avg:.4f}, passed={passed}/{len(values)}")

        # 错误统计
        for col in ("error", "output.error"):
            if col in df.columns:
                errors = df[col].dropna()
                if len(errors) > 0:
                    timeouts = sum(1 for e in errors if "timeout" in str(e).lower())
                    print(f"  Errors: {len(errors)}/{total} (timeouts: {timeouts})")
                break

        print(f"\nView full results at:")
        print(f"  https://smith.langchain.com/ -> Experiments")
        print(f"{'='*60}")
    except Exception as e:
        print(f"(Could not extract metrics via to_pandas(): {e})")


def main() -> None:
    """主入口。"""
    args = _parse_args()

    # 验证数据集文件存在
    datasets_dir = Path("evaluation/datasets")
    dataset_path = datasets_dir / f"{args.dataset}.json"

    if not dataset_path.exists():
        print(f"ERROR: Dataset not found: {dataset_path}")
        available = [f.stem for f in datasets_dir.glob("*.json")]
        print(f"Available datasets: {available}")
        sys.exit(1)

    dataset_name = args.dataset

    print(f"LangSmith Evaluation Runner")
    print(f"  Dataset: {dataset_name}")
    print(f"  Mode: {args.mode}")
    print(f"  Concurrent: {args.concurrent}")
    if args.mode in ("trajectory", "all"):
        print(f"  Trajectory mode: {args.trajectory_mode}")
        print(f"  Trajectory judge: {args.judge_model}")
    print()

    if args.mode == "pytest":
        _run_pytest_mode(dataset_name, args)
    else:
        asyncio.run(_run_evaluate_mode(dataset_path, dataset_name, args))


if __name__ == "__main__":
    main()
