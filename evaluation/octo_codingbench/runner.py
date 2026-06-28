"""OctoCodingBench runner — orchestrates end-to-end evaluation pipeline.

For each task:
1. Pull Docker image (if needed) and start container
2. Build agent prompt with user query + workspace context
3. Invoke coding agent via AgentBridge
4. Evaluate behavior with LLM Judge against checklist
5. Parse check results and calculate pass rate
6. Cleanup container
7. Incrementally persist results
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import structlog

from evaluation.agent_bridge import AgentBridge
from evaluation.octo_codingbench.checklist_evaluator import (
    build_judge_prompt,
    calculate_pass_rate,
    parse_judge_response,
)
from evaluation.octo_codingbench.docker_manager import DockerManager
from evaluation.octo_codingbench.models import (
    OctoCodingBenchResult,
    OctoCodingBenchSuiteResult,
    OctoCodingBenchTask,
)
from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

logger = structlog.get_logger(__name__)

DEFAULT_TIMEOUT = 300  # 5 minutes per task

# Agent prompt template.
_AGENT_PROMPT_TEMPLATE = """\
{system_prompt}

### Task
{user_query}

### Workspace
The project is located at: {workspace_path}
You have access to all files in the workspace. Read relevant files before \
making changes, and use appropriate tools for file operations.
"""


class OctoCodingBenchRunner:
    """Orchestrates OctoCodingBench evaluation pipeline.

    Args:
        agent_bridge: The coding agent bridge.
        judge_bridge: The LLM judge bridge (for checklist evaluation).
        docker_manager: Docker container manager.
        results_dir: Directory for persisting results.
        agent_timeout: Timeout per agent invocation in seconds.
        enable_trajectory: Whether to run trajectory analysis.
    """

    def __init__(
        self,
        agent_bridge: AgentBridge,
        judge_bridge: AgentBridge | None = None,
        docker_manager: DockerManager | None = None,
        results_dir: Path | str | None = None,
        agent_timeout: int = DEFAULT_TIMEOUT,
        enable_trajectory: bool = True,
        use_docker: bool = True,
    ) -> None:
        self._bridge = agent_bridge
        self._judge_bridge = judge_bridge
        self._docker = docker_manager if not use_docker else (docker_manager or DockerManager())
        self._results_dir = Path(results_dir) if results_dir else None
        self._timeout = agent_timeout
        self._enable_trajectory = enable_trajectory
        self._trajectory_analyzer = TrajectoryAnalyzer() if enable_trajectory else None

    async def run_single(self, task: OctoCodingBenchTask) -> OctoCodingBenchResult:
        """Evaluate a single OctoCodingBench task.

        Steps:
        1. Start Docker container
        2. Send prompt to coding agent
        3. Evaluate with LLM Judge
        4. Calculate pass rate
        5. Optional trajectory analysis
        6. Cleanup

        Args:
            task: The task to evaluate.

        Returns:
            :class:`OctoCodingBenchResult` with scores and metadata.
        """
        logger.info("octo.run_single.start", instance_id=task.instance_id)
        result = OctoCodingBenchResult(instance_id=task.instance_id)
        start = time.monotonic()

        try:
            # 1. Prepare Docker container (optional)
            if task.image and self._docker:
                pulled = await self._docker.pull_image(task.image)
                if pulled:
                    container = await self._docker.start_container(
                        instance_id=task.instance_id,
                        image=task.image,
                        workspace_path=task.workspace_abs_path,
                    )
                    if not container:
                        logger.warning(
                            "octo.container_failed",
                            instance_id=task.instance_id,
                        )
                else:
                    logger.warning(
                        "octo.image_pull_failed",
                        instance_id=task.instance_id,
                        image=task.image,
                    )

            # 2. Build agent prompt and invoke
            user_query = "\n".join(task.user_query) if task.user_query else ""
            prompt = _AGENT_PROMPT_TEMPLATE.format(
                system_prompt=task.system_prompt or "",
                user_query=user_query,
                workspace_path=task.workspace_abs_path or "/workspace",
            )

            agent_result = await self._bridge.invoke(
                prompt=prompt,
                timeout_seconds=self._timeout,
            )
            result.agent_output = agent_result.output
            result.tool_trace = agent_result.tool_trace

            # 3. Evaluate with LLM Judge
            if self._judge_bridge:
                judge_prompt = build_judge_prompt(
                    task=task,
                    agent_output=agent_result.output,
                    tool_trace=agent_result.tool_trace,
                )
                judge_result = await self._judge_bridge.invoke(
                    prompt=judge_prompt,
                    timeout_seconds=120,
                )
                check_results = parse_judge_response(
                    response=judge_result.output,
                    task=task,
                )
            else:
                # No judge bridge — mark all checks as not evaluated
                check_results = []
                for cat in task.checklist.values():
                    for check in cat.checks:
                        from evaluation.octo_codingbench.models import CheckResult

                        check_results.append(
                            CheckResult(
                                check_id=check.check_id,
                                passed=False,
                                score=0.0,
                                reasoning="No judge bridge configured",
                            )
                        )

            # 4. Calculate pass rate
            passed, total, rate = calculate_pass_rate(check_results)
            result.check_results = check_results
            result.passed_checks = passed
            result.total_checks = total
            result.pass_rate = rate

            # 5. Trajectory analysis (optional)
            if self._enable_trajectory and self._trajectory_analyzer:
                metrics = self._trajectory_analyzer.analyze(
                    tool_trace=agent_result.tool_trace,
                    agent_output=agent_result.output,
                    elapsed_ms=agent_result.elapsed_ms,
                )
                result.trajectory = metrics.to_dict()

            # 6. Cleanup
            if task.image and self._docker:
                await self._docker.stop_container(task.instance_id)

        except Exception as e:
            logger.error(
                "octo.run_single.error",
                instance_id=task.instance_id,
                error=str(e),
            )
            result.error = str(e)

        result.elapsed_ms = (time.monotonic() - start) * 1000
        logger.info(
            "octo.run_single.done",
            instance_id=task.instance_id,
            pass_rate=result.pass_rate,
            checks=f"{result.passed_checks}/{result.total_checks}",
            elapsed_s=round(result.elapsed_ms / 1000, 1),
        )
        return result

    async def run_subset(
        self,
        tasks: list[OctoCodingBenchTask],
        enable_trajectory: bool | None = None,
    ) -> OctoCodingBenchSuiteResult:
        """Evaluate a subset of tasks.

        Args:
            tasks: List of tasks to evaluate.
            enable_trajectory: Override trajectory setting.

        Returns:
            :class:`OctoCodingBenchSuiteResult` with aggregated results.
        """
        from datetime import datetime

        if enable_trajectory is not None:
            self._enable_trajectory = enable_trajectory
            if enable_trajectory and self._trajectory_analyzer is None:
                self._trajectory_analyzer = TrajectoryAnalyzer()

        results: list[OctoCodingBenchResult] = []
        total = len(tasks)
        completed = 0
        failed = 0
        rate_sum = 0.0

        for idx, task in enumerate(tasks, 1):
            logger.info(
                "octo.run_subset.progress",
                current=idx,
                total=total,
                instance_id=task.instance_id,
            )

            r = await self.run_single(task)
            results.append(r)

            if r.error:
                failed += 1
            else:
                completed += 1
                rate_sum += r.pass_rate

            # Incremental persistence
            if self._results_dir:
                self._persist_results(results, total, completed, failed, rate_sum)

        avg_rate = rate_sum / completed if completed > 0 else 0.0

        suite = OctoCodingBenchSuiteResult(
            total=total,
            completed=completed,
            failed=failed,
            avg_pass_rate=round(avg_rate, 4),
            results=results,
            timestamp=datetime.now().isoformat(),
        )

        logger.info(
            "octo.run_subset.done",
            total=total,
            completed=completed,
            failed=failed,
            avg_pass_rate=suite.avg_pass_rate,
        )
        return suite

    def _persist_results(
        self,
        results: list[OctoCodingBenchResult],
        total: int,
        completed: int,
        failed: int,
        rate_sum: float,
    ) -> None:
        """Incrementally save results."""
        assert self._results_dir is not None
        self._results_dir.mkdir(parents=True, exist_ok=True)

        avg_rate = rate_sum / completed if completed > 0 else 0.0
        suite = OctoCodingBenchSuiteResult(
            total=total,
            completed=completed,
            failed=failed,
            avg_pass_rate=round(avg_rate, 4),
            results=results,
        )
        output_path = self._results_dir / "octo_codingbench_results.json"
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(suite.to_dict(), f, ensure_ascii=False, indent=2)
