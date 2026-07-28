"""Tests for task evaluator."""

import json
import tempfile
from pathlib import Path

import pytest

from evaluation.models import TaskDefinition, TaskResult
from evaluation.task_evaluator import (
    TaskEvaluator,
    create_file_task,
    create_refactor_task,
)


class TestTaskEvaluator:
    def test_requires_agent_invoke(self) -> None:
        evaluator = TaskEvaluator()
        task = TaskDefinition(name="test", description="test", prompt="do something")
        with pytest.raises(RuntimeError, match="agent_invoke"):
            evaluator.evaluate_task(task)

    def test_evaluate_task_success(self) -> None:
        def mock_invoke(task: TaskDefinition) -> dict:
            return {
                "output": "created file with content",
                "tool_calls_count": 2,
                "iterations": 1,
                "error_analyses": [],
            }

        evaluator = TaskEvaluator(mock_invoke)
        task = TaskDefinition(
            name="test_task",
            description="A test task",
            prompt="create a file",
            expected_content_patterns=["file"],
        )
        result = evaluator.evaluate_task(task)
        assert result.task_name == "test_task"
        assert result.success is True
        assert result.score > 0.5
        assert result.tool_calls_count == 2

    def test_evaluate_task_failure(self) -> None:
        def mock_invoke(task: TaskDefinition) -> dict:
            raise RuntimeError("agent crashed")

        evaluator = TaskEvaluator(mock_invoke)
        task = TaskDefinition(name="crash_task", description="test", prompt="test")
        result = evaluator.evaluate_task(task)
        assert result.success is False
        assert result.score == 0.0

    def test_evaluate_suite(self) -> None:
        call_count = [0]

        def mock_invoke(task: TaskDefinition) -> dict:
            call_count[0] += 1
            return {
                "output": f"task {call_count[0]} done",
                "tool_calls_count": 1,
            }

        evaluator = TaskEvaluator(mock_invoke)
        tasks = [
            TaskDefinition(name="task1", description="t1", prompt="p1"),
            TaskDefinition(name="task2", description="t2", prompt="p2"),
            TaskDefinition(name="task3", description="t3", prompt="p3"),
        ]
        suite_result = evaluator.evaluate_suite(tasks)
        assert suite_result["total_tasks"] == 3
        assert suite_result["passed"] == 3
        assert suite_result["failed"] == 0

    def test_score_with_content_patterns(self) -> None:
        def mock_invoke(task: TaskDefinition) -> dict:
            return {"output": "import os\nimport json\nimport sys"}

        evaluator = TaskEvaluator(mock_invoke)
        task = TaskDefinition(
            name="import_test",
            description="test",
            prompt="write imports",
            expected_content_patterns=["import os", "import json"],
        )
        result = evaluator.evaluate_task(task)
        assert result.score >= 0.7  # 0.4 + 0.6 * (2/2) = 1.0

    def test_score_with_partial_patterns(self) -> None:
        def mock_invoke(task: TaskDefinition) -> dict:
            return {"output": "import os"}

        evaluator = TaskEvaluator(mock_invoke)
        task = TaskDefinition(
            name="partial_test",
            description="test",
            prompt="write imports",
            expected_content_patterns=["import os", "import json", "import sys"],
        )
        result = evaluator.evaluate_task(task)
        assert 0.4 <= result.score <= 0.6  # 0.4 + 0.6 * (1/3) ≈ 0.6

    def test_score_penalizes_excessive_tool_calls(self) -> None:
        def mock_invoke(task: TaskDefinition) -> dict:
            return {"output": "done", "tool_calls_count": 999}

        evaluator = TaskEvaluator(mock_invoke)
        task = TaskDefinition(name="chatty", description="test", prompt="test", max_iterations=5)
        result = evaluator.evaluate_task(task)
        assert result.score == 0.9  # Penalized by 0.1


class TestTaskFactories:
    def test_create_file_task(self) -> None:
        task = create_file_task(
            name="write_readme",
            description="Create a README",
            prompt="Create a README.md",
            expected_file="README.md",
            content_patterns=["# Title", "Installation"],
        )
        assert task.name == "write_readme"
        assert task.expected_file == "README.md"
        assert len(task.expected_content_patterns) == 2
        assert "file_creation" in task.tags

    def test_create_refactor_task(self) -> None:
        task = create_refactor_task(
            name="refactor_auth",
            description="Refactor auth module",
            prompt="Refactor the auth module",
            test_commands=["pytest tests/", "mypy src/"],
            setup_commands=["pip install -r requirements.txt"],
        )
        assert task.name == "refactor_auth"
        assert len(task.test_commands) == 2
        assert len(task.setup_commands) == 1
        assert "refactoring" in task.tags


class TestTaskDefinition:
    def test_to_dict_and_from_dict(self) -> None:
        task = TaskDefinition(
            name="roundtrip",
            description="Test serialization",
            prompt="do the thing",
            expected_file="out.txt",
            expected_content_patterns=["hello", "world"],
            test_commands=["pytest"],
            tags=["unit"],
        )
        d = task.to_dict()
        restored = TaskDefinition.from_dict(d)
        assert restored.name == task.name
        assert restored.prompt == task.prompt
        assert restored.expected_file == task.expected_file
        assert restored.expected_content_patterns == task.expected_content_patterns

    def test_from_dict_defaults(self) -> None:
        task = TaskDefinition.from_dict({"name": "minimal"})
        assert task.name == "minimal"
        assert task.description == ""
        assert task.prompt == ""
        assert task.max_iterations == 10
        assert task.tags == []


class TestTaskResult:
    def test_to_dict(self) -> None:
        result = TaskResult(
            task_name="test",
            success=True,
            score=0.95,
            elapsed_ms=150.0,
            tool_calls_count=3,
            iterations=1,
            output_summary="All tests passed",
        )
        d = result.to_dict()
        assert d["task_name"] == "test"
        assert d["success"] is True
        assert d["score"] == 0.95
