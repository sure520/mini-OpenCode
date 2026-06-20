"""Eval runner — orchestrates end-to-end evaluation pipeline.

职责:
1. 加载评测数据集 (JSON)
2. 通过 AgentBridge 调用 agent
3. 准备环境 (临时目录 + 初始文件)
4. HybridJudge 评分
5. 增量持久化结果（防止中断丢失）
6. 支持并发控制
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from datetime import datetime
from pathlib import Path

import structlog

from evaluation.models import (
    EvalResult,
    EvalSuiteResult,
    TaskDefinition,
)
from evaluation.agent_bridge import AgentBridge
from evaluation.judges.hybrid_judge import (
    HybridJudge,
)

logger = structlog.get_logger(__name__)


class EvalRunner:
    """端到端评测运行器。

    串联 AgentBridge + HybridJudge，驱动数据集评测全流程。
    """

    def __init__(
        self,
        agent_bridge: AgentBridge,
        hybrid_judge: HybridJudge,
        results_dir: Path | str | None = None,
        max_concurrent: int = 1,
    ) -> None:
        """初始化评测运行器。

        Args:
            agent_bridge: Agent 桥接层实例
            hybrid_judge: 混合评判器实例
            results_dir: 评测结果持久化目录
            max_concurrent: 最大并发评测数
        """
        self._bridge = agent_bridge
        self._judge = hybrid_judge
        self._results_dir = Path(results_dir) if results_dir else Path("eval_results")
        self._max_concurrent = max_concurrent

    # ==================== Dataset Loading ====================

    @staticmethod
    def load_dataset(dataset_path: str | Path) -> list[TaskDefinition]:
        """从 JSON 文件加载评测数据集。

        Args:
            dataset_path: JSON 数据集文件路径

        Returns:
            TaskDefinition 列表

        Raises:
            FileNotFoundError: 数据集文件不存在
            json.JSONDecodeError: JSON 格式错误
        """
        path = Path(dataset_path)
        if not path.exists():
            raise FileNotFoundError(f"Dataset not found: {path}")

        data = json.loads(path.read_text(encoding="utf-8"))
        tasks_data = data.get("tasks", [])

        tasks = [TaskDefinition.from_dict(t) for t in tasks_data]
        logger.info(
            "eval.dataset_loaded",
            dataset=data.get("dataset_name", path.stem),
            task_count=len(tasks),
        )
        return tasks

    # ==================== Run Methods ====================

    async def run_dataset(
        self,
        dataset_path: str | Path,
        resume: bool = False,
    ) -> EvalSuiteResult:
        """运行一个数据集的全部评测。

        Args:
            dataset_path: 数据集 JSON 文件路径
            resume: 是否从上次中断处继续

        Returns:
            EvalSuiteResult 包含全部 EvalResult + 汇总统计
        """
        dataset_path = Path(dataset_path)
        tasks = self.load_dataset(dataset_path)

        # Resume: 加载已有结果
        results: list[EvalResult] = []
        if resume:
            results = self._load_existing_results(dataset_path)

        completed_ids = {r.task_name for r in results}
        pending = [t for t in tasks if t.name not in completed_ids]

        logger.info(
            "eval.run_dataset_start",
            dataset=dataset_path.stem,
            total=len(tasks),
            pending=len(pending),
            completed=len(completed_ids),
        )

        semaphore = asyncio.Semaphore(self._max_concurrent)

        async def run_one(task: TaskDefinition) -> EvalResult:
            async with semaphore:
                return await self.run_single(task)

        coros = [run_one(t) for t in pending]
        for coro in asyncio.as_completed(coros):
            result = await coro
            results.append(result)
            self._persist_incremental(dataset_path, results)
            logger.info(
                "eval.task_completed",
                task=result.task_name,
                score=round(result.composite_score, 3),
                elapsed_ms=round(result.elapsed_ms, 0),
            )

        return self._aggregate(results, dataset_name=dataset_path.stem)

    async def run_single(self, task: TaskDefinition) -> EvalResult:
        """运行单个评测任务。

        流程:
        1. 创建临时目录，写入 context.initial_files
        2. AgentBridge.invoke(task.prompt, timeout=task.timeout_seconds)
        3. HybridJudge.judge(task, output, tool_trace)
        4. 组装 EvalResult
        5. 清理临时目录

        Args:
            task: 评测任务定义

        Returns:
            EvalResult 包含完整评测结果
        """
        with tempfile.TemporaryDirectory(prefix="eval_") as tmpdir:
            project_dir = Path(tmpdir)

            # 写入初始文件
            for rel_path, content in task.context.get("initial_files", {}).items():
                file_path = project_dir / rel_path
                file_path.parent.mkdir(parents=True, exist_ok=True)
                file_path.write_text(content, encoding="utf-8")

            # 执行 setup_commands（在临时目录中）
            for cmd in task.setup_commands:
                try:
                    proc = await asyncio.create_subprocess_shell(
                        cmd,
                        cwd=tmpdir,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                    await asyncio.wait_for(proc.communicate(), timeout=30)
                except (asyncio.TimeoutError, Exception) as e:
                    logger.warning(
                        "eval.setup_command_failed",
                        task=task.name,
                        cmd=cmd,
                        error=str(e),
                    )

            # 调用 agent
            bridge_result = await self._bridge.invoke(
                prompt=task.prompt,
                timeout_seconds=task.timeout_seconds,
            )

            if bridge_result.error:
                logger.warning(
                    "eval.agent_error",
                    task=task.name,
                    error=bridge_result.error,
                )

            # 混合评判
            judge_result = await self._judge.judge(
                task=task,
                agent_output=bridge_result.output,
                tool_trace=bridge_result.tool_trace,
            )

            return EvalResult(
                task_name=task.name,
                category=task.category,
                llm_scores=judge_result.llm_scores,
                rule_results={r.name: r.passed for r in judge_result.rule_results},
                composite_score=judge_result.composite_score,
                llm_reasoning=judge_result.llm_reasoning,
                elapsed_ms=bridge_result.elapsed_ms,
                tool_trace=bridge_result.tool_trace,
                judge_token_count=judge_result.judge_token_count,
                judge_cost_usd=judge_result.judge_cost_usd,
            )

    # ==================== Persistence ====================

    def _persist_incremental(
        self, dataset_path: Path, results: list[EvalResult]
    ) -> None:
        """增量持久化: 每次写入完整结果集（覆盖写）。"""
        self._results_dir.mkdir(parents=True, exist_ok=True)
        date_str = datetime.now().strftime("%Y%m%d")
        out_path = self._results_dir / f"{dataset_path.stem}_{date_str}.json"
        data = [r.to_dict() for r in results]
        try:
            out_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as e:
            logger.error("eval.persist_failed", error=str(e))

    def _load_existing_results(self, dataset_path: Path) -> list[EvalResult]:
        """加载已有的增量结果（用于 resume）。"""
        date_str = datetime.now().strftime("%Y%m%d")
        out_path = self._results_dir / f"{dataset_path.stem}_{date_str}.json"
        if not out_path.exists():
            return []

        try:
            data = json.loads(out_path.read_text(encoding="utf-8"))
            return [EvalResult.from_dict(d) for d in data]
        except Exception as e:
            logger.warning("eval.load_existing_failed", error=str(e))
            return []

    # ==================== Aggregation ====================

    @staticmethod
    def _aggregate(
        results: list[EvalResult], dataset_name: str
    ) -> EvalSuiteResult:
        """汇总统计。"""
        if not results:
            return EvalSuiteResult(
                dataset_name=dataset_name,
                total_tasks=0,
                passed=0,
                failed=0,
                pass_rate=0.0,
                avg_composite_score=0.0,
                avg_elapsed_ms=0.0,
                total_judge_tokens=0,
                total_judge_cost_usd=0.0,
                results=[],
                timestamp=datetime.now(),
            )

        passed = sum(1 for r in results if r.composite_score >= 0.6)
        total = len(results)

        return EvalSuiteResult(
            dataset_name=dataset_name,
            total_tasks=total,
            passed=passed,
            failed=total - passed,
            pass_rate=passed / total,
            avg_composite_score=sum(r.composite_score for r in results) / total,
            avg_elapsed_ms=sum(r.elapsed_ms for r in results) / total,
            total_judge_tokens=sum(r.judge_token_count for r in results),
            total_judge_cost_usd=sum(r.judge_cost_usd for r in results),
            results=results,
            timestamp=datetime.now(),
        )
