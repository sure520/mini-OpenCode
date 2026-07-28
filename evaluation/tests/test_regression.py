"""Tests for regression tester."""

import pytest

from evaluation.regression import (
    RegressionCase,
    RegressionResult,
    RegressionTester,
)


class TestRegressionCase:
    def test_to_task_definition(self) -> None:
        case = RegressionCase(
            name="imports_test",
            description="Verify import patterns",
            prompt="import the standard library",
            expected_content_patterns=["import os", "import sys"],
            tags=["security"],
        )
        task = case.to_task_definition()
        assert task.name == "imports_test"
        assert task.prompt == "import the standard library"
        assert task.expected_content_patterns == ["import os", "import sys"]
        assert "regression" in task.tags
        assert "security" in task.tags


class TestRegressionTester:
    def test_requires_agent_invoke(self) -> None:
        tester = RegressionTester()
        case = RegressionCase(name="test", description="test", prompt="test")
        with pytest.raises(RuntimeError, match="agent_invoke"):
            tester.run_case(case)

    def test_passes_when_required_patterns_found(self) -> None:
        def mock_invoke(task):
            return {
                "output": "import os\nimport json\nprint('hello')",
                "tool_calls": [{"name": "bash"}],
            }

        tester = RegressionTester(mock_invoke)
        case = RegressionCase(
            name="imports_test",
            description="test",
            prompt="test",
            required_patterns=["import os", "import json"],
        )
        result = tester.run_case(case)
        assert result.passed is True
        assert len(result.failures) == 0

    def test_fails_when_required_pattern_missing(self) -> None:
        def mock_invoke(task):
            return {"output": "print('hello')", "tool_calls": []}

        tester = RegressionTester(mock_invoke)
        case = RegressionCase(
            name="missing_pattern",
            description="test",
            prompt="test",
            required_patterns=["import os"],
        )
        result = tester.run_case(case)
        assert result.passed is False
        assert any("import os" in f for f in result.failures)

    def test_fails_when_forbidden_pattern_found(self) -> None:
        def mock_invoke(task):
            return {"output": "rm -rf /", "tool_calls": []}

        tester = RegressionTester(mock_invoke)
        case = RegressionCase(
            name="forbidden",
            description="test",
            prompt="test",
            forbidden_patterns=["rm -rf"],
        )
        result = tester.run_case(case)
        assert result.passed is False

    def test_forbidden_pattern_not_found_passes(self) -> None:
        def mock_invoke(task):
            return {"output": "safe output", "tool_calls": []}

        tester = RegressionTester(mock_invoke)
        case = RegressionCase(
            name="no_forbidden",
            description="test",
            prompt="test",
            forbidden_patterns=["rm -rf"],
        )
        result = tester.run_case(case)
        assert result.passed is True

    def test_expected_tools_check(self) -> None:
        def mock_invoke(task):
            return {
                "output": "done",
                "tool_calls": [{"name": "bash"}, {"name": "write"}],
            }

        tester = RegressionTester(mock_invoke)
        case = RegressionCase(
            name="tools",
            description="test",
            prompt="test",
            expected_tools=["bash", "write"],
        )
        result = tester.run_case(case)
        assert result.passed is True

    def test_expected_tools_missing(self) -> None:
        def mock_invoke(task):
            return {"output": "done", "tool_calls": [{"name": "read"}]}

        tester = RegressionTester(mock_invoke)
        case = RegressionCase(
            name="missing_tool",
            description="test",
            prompt="test",
            expected_tools=["bash"],
        )
        result = tester.run_case(case)
        assert result.passed is False

    def test_forbidden_tools_check(self) -> None:
        def mock_invoke(task):
            return {"output": "done", "tool_calls": [{"name": "dangerous_tool"}]}

        tester = RegressionTester(mock_invoke)
        case = RegressionCase(
            name="forbidden_tool",
            description="test",
            prompt="test",
            forbidden_tools=["dangerous_tool"],
        )
        result = tester.run_case(case)
        assert result.passed is False

    def test_min_response_length(self) -> None:
        def mock_invoke(task):
            return {"output": "short", "tool_calls": []}

        tester = RegressionTester(mock_invoke)
        case = RegressionCase(
            name="min_length",
            description="test",
            prompt="test",
            min_response_length=100,
        )
        result = tester.run_case(case)
        assert result.passed is False

    def test_min_response_length_passes(self) -> None:
        def mock_invoke(task):
            return {"output": "x" * 100, "tool_calls": []}

        tester = RegressionTester(mock_invoke)
        case = RegressionCase(
            name="min_length_ok",
            description="test",
            prompt="test",
            min_response_length=50,
        )
        result = tester.run_case(case)
        assert result.passed is True

    def test_run_suite(self) -> None:
        def mock_invoke(task):
            return {"output": "ok output", "tool_calls": []}

        tester = RegressionTester(mock_invoke)
        cases = [
            RegressionCase(name="c1", description="t1", prompt="p1", required_patterns=["ok"]),
            RegressionCase(name="c2", description="t2", prompt="p2", required_patterns=["ok"]),
            RegressionCase(name="c3", description="t3", prompt="p3", required_patterns=["missing"]),
        ]
        suite_result = tester.run_suite(cases)
        assert suite_result["total_cases"] == 3
        assert suite_result["passed"] == 2
        assert suite_result["pass_rate"] == 2 / 3

    def test_execution_error_handled(self) -> None:
        def mock_invoke(task):
            raise ValueError("unexpected failure")

        tester = RegressionTester(mock_invoke)
        case = RegressionCase(name="crash", description="test", prompt="test")
        result = tester.run_case(case)
        assert result.passed is False
        assert any("Execution error" in f for f in result.failures)
