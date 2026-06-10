"""A/B comparison for evaluating configuration changes."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import structlog

from mini_opencode.models.evaluation import ABTestResult, TaskDefinition, TaskResult
from mini_opencode.services.evaluation.task_evaluator import TaskEvaluator

logger = structlog.get_logger(__name__)


@dataclass
class ABConfig:
    """Configuration variant for A/B comparison."""

    name: str = "default"
    model_name: str = ""
    temperature: float = 0.0
    middleware_enabled: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


class ABComparator:
    """Compare two configurations on the same task set.

    Runs every task against both config A and config B, then
    determines which configuration performed better.
    """

    def __init__(self) -> None:
        self._evaluator_a: TaskEvaluator | None = None
        self._evaluator_b: TaskEvaluator | None = None

    def configure(
        self,
        agent_invoke_a: Any,
        agent_invoke_b: Any,
        config_a: ABConfig,
        config_b: ABConfig,
        project_dir: str = "",
    ) -> None:
        """Set up the two configurations for comparison."""
        self._evaluator_a = TaskEvaluator(agent_invoke_a, project_dir)
        self._evaluator_b = TaskEvaluator(agent_invoke_b, project_dir)
        self._config_a = config_a
        self._config_b = config_b

    def compare(
        self,
        task: TaskDefinition,
        agent_invoke_a: Any = None,
        agent_invoke_b: Any = None,
    ) -> ABTestResult:
        """Compare two configs on a single task.

        Args:
            task: The task to run against both configs.
            agent_invoke_a: Agent callable for config A (overrides configured).
            agent_invoke_b: Agent callable for config B (overrides configured).

        Returns:
            ABTestResult with results from both configs.
        """
        if agent_invoke_a:
            if self._evaluator_a is None:
                self._evaluator_a = TaskEvaluator()
            self._evaluator_a.set_agent_invoke(agent_invoke_a)
        if agent_invoke_b:
            if self._evaluator_b is None:
                self._evaluator_b = TaskEvaluator()
            self._evaluator_b.set_agent_invoke(agent_invoke_b)

        if self._evaluator_a is None or self._evaluator_b is None:
            raise RuntimeError(
                "Both evaluators must be configured — call configure() first"
            )

        config_a_name = getattr(self, "_config_a", ABConfig(name="A")).name
        config_b_name = getattr(self, "_config_b", ABConfig(name="B")).name

        logger.info("ab_comparison.running_a", task=task.name, config=config_a_name)
        result_a = self._evaluator_a.evaluate_task(task)

        logger.info("ab_comparison.running_b", task=task.name, config=config_b_name)
        result_b = self._evaluator_b.evaluate_task(task)

        return self._compare_results(
            task.name, config_a_name, config_b_name, result_a, result_b
        )

    def compare_suite(
        self,
        tasks: list[TaskDefinition],
        agent_invoke_a: Any = None,
        agent_invoke_b: Any = None,
    ) -> dict[str, Any]:
        """Run a suite of tasks and compare configs across all."""
        results: list[ABTestResult] = []
        for task in tasks:
            result = self.compare(task, agent_invoke_a, agent_invoke_b)
            results.append(result)

        a_wins = sum(1 for r in results if r.winner == "a")
        b_wins = sum(1 for r in results if r.winner == "b")
        ties = sum(1 for r in results if r.winner == "tie")

        return {
            "total_tasks": len(results),
            "a_wins": a_wins,
            "b_wins": b_wins,
            "ties": ties,
            "a_name": getattr(self, "_config_a", ABConfig()).name,
            "b_name": getattr(self, "_config_b", ABConfig()).name,
            "overall_winner": (
                "a" if a_wins > b_wins else ("b" if b_wins > a_wins else "tie")
            ),
            "results": [r.to_dict() for r in results],
        }

    @staticmethod
    def _compare_results(
        task_name: str,
        config_a_name: str,
        config_b_name: str,
        result_a: TaskResult,
        result_b: TaskResult,
    ) -> ABTestResult:
        delta = result_a.score - result_b.score
        if delta > 0.05:
            winner = "a"
            analysis = f"Config A ({config_a_name}) scored {delta:.2f} higher"
        elif delta < -0.05:
            winner = "b"
            analysis = f"Config B ({config_b_name}) scored {-delta:.2f} higher"
        else:
            winner = "tie"
            analysis = "Both configurations performed similarly"

        # Additional analysis dimensions
        if result_a.elapsed_ms < result_b.elapsed_ms * 0.8:
            analysis += (
                f"; A was faster ({result_a.elapsed_ms:.0f}ms"
                f" vs {result_b.elapsed_ms:.0f}ms)"
            )
        elif result_b.elapsed_ms < result_a.elapsed_ms * 0.8:
            analysis += (
                f"; B was faster ({result_b.elapsed_ms:.0f}ms"
                f" vs {result_a.elapsed_ms:.0f}ms)"
            )

        return ABTestResult(
            task_name=task_name,
            config_a_name=config_a_name,
            config_b_name=config_b_name,
            result_a=result_a,
            result_b=result_b,
            winner=winner,
            score_delta=delta,
            analysis=analysis,
        )
