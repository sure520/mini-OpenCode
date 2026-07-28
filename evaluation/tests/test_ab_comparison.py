"""Tests for A/B comparison."""

import pytest

from evaluation.models import TaskDefinition, TaskResult
from evaluation.ab_comparison import (
    ABComparator,
    ABConfig,
)
from evaluation.report_generator import ReportGenerator


class TestABComparator:
    def _make_result(self, name: str, score: float, elapsed_ms: float) -> TaskResult:
        return TaskResult(
            task_name=name,
            success=score >= 0.6,
            score=score,
            elapsed_ms=elapsed_ms,
            tool_calls_count=2,
        )

    def test_compare_results_a_wins(self) -> None:
        result_a = self._make_result("task1", 0.95, 100)
        result_b = self._make_result("task1", 0.70, 200)
        ab_result = ABComparator._compare_results(
            "task1", "ConfigA", "ConfigB", result_a, result_b
        )
        assert ab_result.winner == "a"
        assert ab_result.score_delta > 0.05

    def test_compare_results_b_wins(self) -> None:
        result_a = self._make_result("task1", 0.50, 300)
        result_b = self._make_result("task1", 0.90, 100)
        ab_result = ABComparator._compare_results(
            "task1", "ConfigA", "ConfigB", result_a, result_b
        )
        assert ab_result.winner == "b"

    def test_compare_results_tie(self) -> None:
        result_a = self._make_result("task1", 0.85, 100)
        result_b = self._make_result("task1", 0.86, 105)
        ab_result = ABComparator._compare_results(
            "task1", "ConfigA", "ConfigB", result_a, result_b
        )
        assert ab_result.winner == "tie"

    def test_compare_results_includes_speed_analysis(self) -> None:
        result_a = self._make_result("task1", 0.90, 100)
        result_b = self._make_result("task1", 0.90, 500)
        ab_result = ABComparator._compare_results(
            "task1", "ConfigA", "ConfigB", result_a, result_b
        )
        assert "faster" in ab_result.analysis.lower()

    def test_compare_task_requires_configure(self) -> None:
        comparator = ABComparator()
        task = TaskDefinition(name="test", description="test", prompt="test")
        with pytest.raises(RuntimeError, match="configure"):
            comparator.compare(task)

    def test_compare_task_with_agent_invoke(self) -> None:
        def mock_a(task):
            return {"output": "good output from A", "tool_calls_count": 1}

        def mock_b(task):
            return {"output": "output from B", "tool_calls_count": 2}

        comparator = ABComparator()
        comparator.configure(
            mock_a, mock_b,
            ABConfig(name="GPT-4o"),
            ABConfig(name="Claude"),
        )
        task = TaskDefinition(
            name="compare_test",
            description="test",
            prompt="do it",
            expected_content_patterns=["output"],
        )
        result = comparator.compare(task)
        assert result.task_name == "compare_test"
        assert result.config_a_name == "GPT-4o"
        assert result.config_b_name == "Claude"
        assert result.result_a.success is True

    def test_compare_suite(self) -> None:
        def mock_a(task):
            return {"output": "a output", "tool_calls_count": 1}

        def mock_b(task):
            return {"output": "b output", "tool_calls_count": 1}

        comparator = ABComparator()
        comparator.configure(
            mock_a, mock_b,
            ABConfig(name="Fast"),
            ABConfig(name="Slow"),
        )
        tasks = [
            TaskDefinition(name="t1", description="d", prompt="p"),
            TaskDefinition(name="t2", description="d", prompt="p"),
            TaskDefinition(name="t3", description="d", prompt="p"),
        ]
        suite_result = comparator.compare_suite(tasks)
        assert suite_result["total_tasks"] == 3


class TestReportGenerator:
    def test_generate_task_report(self) -> None:
        suite_result = {
            "total_tasks": 2,
            "passed": 1,
            "failed": 1,
            "pass_rate": 0.5,
            "avg_score": 0.75,
            "total_elapsed_ms": 500,
            "results": [
                {
                    "task_name": "task1",
                    "success": True,
                    "score": 1.0,
                    "elapsed_ms": 200,
                    "tool_calls_count": 2,
                    "error_analyses": [],
                    "output_summary": "task1 output",
                },
                {
                    "task_name": "task2",
                    "success": False,
                    "score": 0.5,
                    "elapsed_ms": 300,
                    "tool_calls_count": 5,
                    "error_analyses": [{"category": "TYPE"}],
                    "output_summary": "task2 failed",
                },
            ],
        }
        report = ReportGenerator.generate_task_report(suite_result)
        assert "# Agent Evaluation Report" in report
        assert "task1" in report
        assert "task2" in report
        assert "PASS" in report
        assert "FAIL" in report
        assert "0.75" in report

    def test_generate_json_report(self) -> None:
        suite_result = {
            "total_tasks": 1,
            "passed": 1,
            "failed": 0,
            "pass_rate": 1.0,
            "avg_score": 0.95,
            "total_elapsed_ms": 100,
            "results": [],
        }
        json_str = ReportGenerator.generate_json_report(suite_result)
        import json
        data = json.loads(json_str)
        assert data["type"] == "evaluation_report"
        assert data["summary"]["passed"] == 1

    def test_generate_ab_report(self) -> None:
        ab_result = {
            "total_tasks": 2,
            "a_name": "GPT-4o",
            "b_name": "Claude",
            "a_wins": 1,
            "b_wins": 0,
            "ties": 1,
            "overall_winner": "a",
            "results": [
                {
                    "task_name": "task1",
                    "winner": "a",
                    "score_delta": 0.20,
                    "analysis": "A was better",
                },
                {
                    "task_name": "task2",
                    "winner": "tie",
                    "score_delta": 0.01,
                    "analysis": "Similar performance",
                },
            ],
        }
        report = ReportGenerator.generate_ab_report(ab_result)
        assert "# A/B Comparison Report" in report
        assert "GPT-4o" in report
        assert "Claude" in report
        assert "task1" in report

    def test_generate_task_report_to_dir(self, tmp_path: str) -> None:
        suite_result = {
            "total_tasks": 0,
            "passed": 0,
            "failed": 0,
            "pass_rate": 0.0,
            "avg_score": 0.0,
            "total_elapsed_ms": 0,
            "results": [],
        }
        ReportGenerator.generate_task_report(suite_result, output_dir=str(tmp_path))
        files = list(tmp_path.iterdir())
        assert len(files) == 1
        assert files[0].suffix == ".md"

    def test_generate_json_report_to_dir(self, tmp_path: str) -> None:
        suite_result = {
            "total_tasks": 0,
            "passed": 0,
            "failed": 0,
            "pass_rate": 0.0,
            "avg_score": 0.0,
            "total_elapsed_ms": 0,
            "results": [],
        }
        ReportGenerator.generate_json_report(suite_result, output_dir=str(tmp_path))
        files = list(tmp_path.iterdir())
        assert len(files) == 1
        assert files[0].suffix == ".json"
