"""Task evaluator — runs predefined tasks against the agent and scores results."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import structlog

from mini_opencode.models.evaluation import TaskDefinition, TaskResult

logger = structlog.get_logger(__name__)


class TaskEvaluator:
    """Run agent tasks and evaluate success against criteria.

    Designed to be injected with a callable that invokes the agent
    and returns structured results. Supports batch evaluation
    of task suites.
    """

    def __init__(
        self,
        agent_invoke: Any = None,
        project_dir: Path | str | None = None,
    ) -> None:
        self._agent_invoke = agent_invoke
        self._project_dir = Path(project_dir) if project_dir else Path.cwd()

    def set_agent_invoke(self, agent_invoke: Any) -> None:
        self._agent_invoke = agent_invoke

    def evaluate_task(self, task: TaskDefinition) -> TaskResult:
        """Run a single task and score the result.

        Args:
            task: The task definition to evaluate.

        Returns:
            TaskResult with success, score, and metadata.
        """
        if self._agent_invoke is None:
            raise RuntimeError("agent_invoke callable not set")

        start = time.monotonic()
        try:
            result = self._agent_invoke(task)
            elapsed = (time.monotonic() - start) * 1000
            score, details = self._score_result(task, result)
            return TaskResult(
                task_name=task.name,
                success=score >= 0.6,
                score=score,
                elapsed_ms=elapsed,
                tool_calls_count=result.get("tool_calls_count", 0),
                iterations=result.get("iterations", 1),
                error_analyses=result.get("error_analyses", []),
                output_summary=result.get("output", "")[:500],
                details=details,
            )
        except Exception as e:
            elapsed = (time.monotonic() - start) * 1000
            logger.error("task_evaluator.task_failed", task=task.name, error=str(e))
            return TaskResult(
                task_name=task.name,
                success=False,
                score=0.0,
                elapsed_ms=elapsed,
                details={"error": str(e)},
            )

    def evaluate_suite(self, tasks: list[TaskDefinition]) -> dict[str, Any]:
        """Run a suite of tasks and aggregate results.

        Args:
            tasks: List of task definitions.

        Returns:
            Aggregated results with per-task scores and summary.
        """
        results: list[TaskResult] = []
        for task in tasks:
            logger.info("task_evaluator.running_task", task=task.name)
            result = self.evaluate_task(task)
            results.append(result)
            logger.info(
                "task_evaluator.task_done",
                task=task.name,
                success=result.success,
                score=result.score,
            )

        passed = sum(1 for r in results if r.success)
        avg_score = sum(r.score for r in results) / max(1, len(results))
        total_time = sum(r.elapsed_ms for r in results)

        return {
            "total_tasks": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "pass_rate": passed / max(1, len(results)),
            "avg_score": avg_score,
            "total_elapsed_ms": total_time,
            "results": [r.to_dict() for r in results],
        }

    def _score_result(
        self, task: TaskDefinition, result: dict[str, Any]
    ) -> tuple[float, dict[str, Any]]:
        """Score a task result against success criteria."""
        score = 1.0
        details: dict[str, Any] = {}

        output = result.get("output", "")

        # Check expected file creation
        if task.expected_file and self._project_dir:
            expected_path = self._project_dir / task.expected_file
            details["expected_file_exists"] = expected_path.exists()

        # Check content patterns
        if task.expected_content_patterns:
            matched = sum(
                1 for p in task.expected_content_patterns if p.lower() in output.lower()
            )
            pattern_score = matched / len(task.expected_content_patterns)
            details["pattern_match_score"] = pattern_score
            score = min(score, 0.4 + 0.6 * pattern_score)

        # Check test commands passed
        if task.test_commands:
            details["test_results"] = result.get("test_outputs", [])
            tests_passed = result.get("tests_passed", 0)
            tests_total = len(task.test_commands)
            if tests_total > 0:
                test_score = tests_passed / tests_total
                details["test_pass_rate"] = test_score
                score = min(score, 0.3 + 0.7 * test_score)

        # Efficiency: penalize excessive tool calls
        if result.get("tool_calls_count", 0) > task.max_iterations * 2:
            score = max(0.0, score - 0.1)

        return score, details


def create_file_task(
    name: str,
    description: str,
    prompt: str,
    expected_file: str,
    content_patterns: list[str] | None = None,
) -> TaskDefinition:
    """Factory for file-creation evaluation tasks."""
    return TaskDefinition(
        name=name,
        description=description,
        prompt=prompt,
        expected_file=expected_file,
        expected_content_patterns=content_patterns or [],
        tags=["file_creation"],
    )


def create_refactor_task(
    name: str,
    description: str,
    prompt: str,
    test_commands: list[str],
    setup_commands: list[str] | None = None,
) -> TaskDefinition:
    """Factory for refactoring evaluation tasks."""
    return TaskDefinition(
        name=name,
        description=description,
        prompt=prompt,
        test_commands=test_commands,
        setup_commands=setup_commands or [],
        tags=["refactoring"],
    )
