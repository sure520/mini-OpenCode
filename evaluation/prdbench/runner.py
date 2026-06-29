"""PRDBench runner — orchestrates end-to-end evaluation pipeline.

For each task:
1. Prepare isolated workspace (copy src/ + evaluation/)
2. Build development prompt with PRD content + test plan reference
3. Invoke coding agent via AgentBridge to implement the project
4. Run evaluation (Agent-as-Judge or programmatic)
5. Parse scores and aggregate results
6. Incrementally persist results to disk
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import structlog

from evaluation.agent_bridge import AgentBridge
from evaluation.prdbench.dataset import (
    load_prd_content,
    load_test_plan,
)
from evaluation.prdbench.evaluator import (
    build_eval_prompt,
    calculate_score,
    parse_score_report,
    parse_score_from_agent_output,
)
from evaluation.prdbench.models import (
    PRDBenchResult,
    PRDBenchSuiteResult,
    PRDBenchTask,
    PRDMetricResult,
)
from evaluation.prdbench.workspace import PRDWorkspace
from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

logger = structlog.get_logger(__name__)

DEFAULT_TIMEOUT = 600  # 10 minutes per task

# Development prompt template for the coding agent.
_DEV_PROMPT_TEMPLATE = """\
Please develop a complete Python project based on the PRD below.

### Project Location
The project workspace is at: {workspace_path}
Submit all code under: {workspace_path}/src/

### PRD (Product Requirements Document)
{prd_content}

### Test Plan Reference
Your implementation MUST pass all tests defined in the evaluation criteria.
The test plan is at: {workspace_path}/evaluation/detailed_test_plan.json
Read it carefully to ensure your interfaces match the expected behavior.

### Key Requirements
1. Implement ALL functional requirements from the PRD — do not omit any feature
2. Follow the test plan's expected CLI behavior, menu structure, and file paths
3. Create a README.md in src/ with project overview, setup, and startup commands
4. Create a requirements.txt if external dependencies are needed
5. Include unit tests under evaluation/tests/ if the PRD requires them
6. Do NOT modify files under evaluation/ — only implement code in src/
"""


class PRDBenchRunner:
    """Orchestrates PRDBench evaluation pipeline.

    Args:
        agent_bridge: The coding agent bridge (development phase).
        workspace: Workspace manager for isolated task execution.
        results_dir: Directory for persisting results.
        agent_timeout: Timeout in seconds per agent invocation.
        enable_trajectory: Whether to run trajectory analysis.
    """

    def __init__(
        self,
        agent_bridge: AgentBridge,
        workspace: PRDWorkspace,
        results_dir: Path | str | None = None,
        agent_timeout: int = DEFAULT_TIMEOUT,
        enable_trajectory: bool = True,
    ) -> None:
        self._bridge = agent_bridge
        self._workspace = workspace
        self._results_dir = Path(results_dir) if results_dir else None
        self._timeout = agent_timeout
        self._enable_trajectory = enable_trajectory
        self._trajectory_analyzer = TrajectoryAnalyzer() if enable_trajectory else None

    async def run_single(self, task: PRDBenchTask) -> PRDBenchResult:
        """Evaluate a single PRDBench task.

        Steps:
        1. Prepare workspace
        2. Send development prompt to agent
        3. Send evaluation prompt to agent (Agent-as-Judge)
        4. Parse evaluation report
        5. Calculate score
        6. Optional trajectory analysis

        Args:
            task: The PRDBench task to evaluate.

        Returns:
            :class:`PRDBenchResult` with scores and metadata.
        """
        logger.info("prdbench.run_single.start", task_id=task.task_id)
        result = PRDBenchResult(task_id=task.task_id)
        start = time.monotonic()

        try:
            # 1. Prepare workspace
            ws_path = self._workspace.prepare(
                task_id=task.task_id,
                source_dir=task.source_dir,
                evaluation_dir=task.evaluation_dir,
            )

            # 2. Development phase — agent implements the project
            prd_content = load_prd_content(task)
            dev_prompt = _DEV_PROMPT_TEMPLATE.format(
                workspace_path=str(ws_path),
                prd_content=prd_content,
            )

            dev_result = await self._bridge.invoke(
                prompt=dev_prompt,
                timeout_seconds=self._timeout,
            )
            result.agent_output = dev_result.output
            result.tool_trace = dev_result.tool_trace

            if dev_result.error:
                logger.warning(
                    "prdbench.dev_error",
                    task_id=task.task_id,
                    error=dev_result.error,
                )

            # 3. Evaluation phase — Agent-as-Judge
            eval_prompt = build_eval_prompt(ws_path)
            eval_result = await self._bridge.invoke(
                prompt=eval_prompt,
                timeout_seconds=self._timeout,
            )

            if eval_result.error:
                logger.warning(
                    "prdbench.eval_error",
                    task_id=task.task_id,
                    error=eval_result.error,
                )

            # 4. Parse evaluation report
            report_path = ws_path / "reports" / "round1.jsonl"
            metric_results = parse_score_report(report_path)

            # Fallback 1: Parse from agent eval output + tool_trace
            if not metric_results:
                # Combine eval output with bash tool results from tool_trace
                combined_output = eval_result.output or ""
                for entry in eval_result.tool_trace:
                    if entry.get("type") == "tool_result":
                        combined_output += "\n" + entry.get("content", "")

                if combined_output.strip():
                    logger.info(
                        "prdbench.fallback_parse_output",
                        task_id=task.task_id,
                    )
                    metric_results = parse_score_from_agent_output(combined_output)

            # Fallback 2: Also check if agent ran run_evaluation.py
            if not metric_results:
                eval_script_path = ws_path / "evaluation" / "tests" / "run_evaluation.py"
                if eval_script_path.exists():
                    logger.info(
                        "prdbench.fallback_run_eval_script",
                        task_id=task.task_id,
                    )
                    import subprocess as _subprocess
                    try:
                        proc = _subprocess.run(
                            ["python", str(eval_script_path)],
                            cwd=str(ws_path),
                            capture_output=True,
                            text=True,
                            timeout=120,
                        )
                        script_output = proc.stdout + proc.stderr
                        metric_results = parse_score_from_agent_output(script_output)
                    except Exception as e:
                        logger.warning(
                            "prdbench.eval_script_error",
                            task_id=task.task_id,
                            error=str(e),
                        )

            # Fallback 3: Programmatic pytest run if still no results
            if not metric_results:
                logger.info(
                    "prdbench.fallback_programmatic_eval",
                    task_id=task.task_id,
                )
                from evaluation.prdbench.evaluator import check_unit_tests

                passed, test_output = check_unit_tests(ws_path)
                if passed:
                    # All tests passed — create a synthetic result
                    from evaluation.prdbench.dataset import load_metrics
                    metrics = load_metrics(task)
                    metric_results = [
                        PRDMetricResult(
                            metric=m.metric,
                            score=2,
                            explanation="Programmatic: all pytest tests passed",
                        )
                        for m in metrics
                    ]
                elif test_output:
                    # Partially passed — count passing tests
                    from evaluation.prdbench.dataset import load_metrics
                    metrics = load_metrics(task)
                    # Try to count passed tests from pytest output
                    import re
                    passed_match = re.search(
                        r'(\d+) passed', test_output
                    )
                    total_match = re.search(
                        r'(\d+) (?:passed|failed|error)', test_output
                    )
                    if passed_match and total_match:
                        n_passed = int(passed_match.group(1))
                        n_total = max(int(total_match.group(1)), 1)
                        pass_ratio = n_passed / n_total
                        metric_results = [
                            PRDMetricResult(
                                metric=m.metric,
                                score=2 if pass_ratio > 0.8 else (1 if pass_ratio > 0.3 else 0),
                                explanation=f"Programmatic: {n_passed}/{n_total} tests passed",
                            )
                            for m in metrics
                        ]

            # 5. Calculate score
            total_score, metric_count, normalized = calculate_score(metric_results)
            result.metric_results = metric_results
            result.total_score = total_score
            result.metric_count = metric_count
            result.max_possible = metric_count * 2
            result.score = normalized

            # 6. Trajectory analysis (optional)
            if self._enable_trajectory and self._trajectory_analyzer:
                metrics = self._trajectory_analyzer.analyze(
                    tool_trace=dev_result.tool_trace,
                    agent_output=dev_result.output,
                    elapsed_ms=dev_result.elapsed_ms,
                )
                result.trajectory = metrics.to_dict()

        except Exception as e:
            logger.error(
                "prdbench.run_single.error",
                task_id=task.task_id,
                error=str(e),
            )
            result.error = str(e)

        result.elapsed_ms = (time.monotonic() - start) * 1000
        logger.info(
            "prdbench.run_single.done",
            task_id=task.task_id,
            score=result.score,
            elapsed_s=round(result.elapsed_ms / 1000, 1),
        )
        return result

    async def run_subset(
        self,
        tasks: list[PRDBenchTask],
        enable_trajectory: bool | None = None,
    ) -> PRDBenchSuiteResult:
        """Evaluate a subset of PRDBench tasks.

        Args:
            tasks: List of tasks to evaluate.
            enable_trajectory: Override trajectory analysis setting.

        Returns:
            :class:`PRDBenchSuiteResult` with aggregated results.
        """
        from datetime import datetime

        if enable_trajectory is not None:
            self._enable_trajectory = enable_trajectory
            if enable_trajectory and self._trajectory_analyzer is None:
                self._trajectory_analyzer = TrajectoryAnalyzer()

        results: list[PRDBenchResult] = []
        total = len(tasks)
        completed = 0
        failed = 0
        score_sum = 0.0

        for idx, task in enumerate(tasks, 1):
            logger.info(
                "prdbench.run_subset.progress",
                current=idx,
                total=total,
                task_id=task.task_id,
            )

            result = await self.run_single(task)
            results.append(result)

            if result.error:
                failed += 1
            else:
                completed += 1
                score_sum += result.score

            # Incremental persistence
            if self._results_dir:
                self._persist_results(results, total, completed, failed, score_sum)

        avg_score = score_sum / completed if completed > 0 else 0.0

        suite = PRDBenchSuiteResult(
            total=total,
            completed=completed,
            failed=failed,
            avg_score=round(avg_score, 4),
            results=results,
            timestamp=datetime.now().isoformat(),
        )

        logger.info(
            "prdbench.run_subset.done",
            total=total,
            completed=completed,
            failed=failed,
            avg_score=suite.avg_score,
        )
        return suite

    def _persist_results(
        self,
        results: list[PRDBenchResult],
        total: int,
        completed: int,
        failed: int,
        score_sum: float,
    ) -> None:
        """Incrementally save results to disk."""
        assert self._results_dir is not None
        self._results_dir.mkdir(parents=True, exist_ok=True)

        avg_score = score_sum / completed if completed > 0 else 0.0
        suite = PRDBenchSuiteResult(
            total=total,
            completed=completed,
            failed=failed,
            avg_score=round(avg_score, 4),
            results=results,
        )
        output_path = self._results_dir / "prdbench_results.json"
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(suite.to_dict(), f, ensure_ascii=False, indent=2)
