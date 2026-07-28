"""Tests for evaluation domain models — serialization and backward compatibility."""

import pytest

from evaluation.models import (
    EvalResult,
    EvalSuiteResult,
    RubricItem,
    RuleCheck,
    TaskDefinition,
)
from datetime import datetime


class TestRubricItem:
    """RubricItem serialization tests."""

    def test_to_dict(self):
        item = RubricItem(name="correctness", description="Code is correct", weight=0.4, scale=5)
        d = item.to_dict()
        assert d["name"] == "correctness"
        assert d["weight"] == 0.4
        assert d["scale"] == 5

    def test_from_dict(self):
        data = {"name": "readability", "description": "Code is readable", "weight": 0.2, "scale": 5}
        item = RubricItem.from_dict(data)
        assert item.name == "readability"
        assert item.weight == 0.2

    def test_from_dict_default_scale(self):
        data = {"name": "test", "description": "test", "weight": 0.5}
        item = RubricItem.from_dict(data)
        assert item.scale == 5

    def test_roundtrip(self):
        original = RubricItem(name="efficiency", description="Fast", weight=0.3, scale=10)
        restored = RubricItem.from_dict(original.to_dict())
        assert restored.name == original.name
        assert restored.weight == original.weight
        assert restored.scale == original.scale


class TestRuleCheck:
    """RuleCheck serialization tests."""

    def test_to_dict(self):
        rc = RuleCheck(name="syntax", check_type="syntax_valid", params={"path": "foo.py"}, critical=True)
        d = rc.to_dict()
        assert d["name"] == "syntax"
        assert d["check_type"] == "syntax_valid"
        assert d["critical"] is True

    def test_from_dict(self):
        data = {"name": "file", "check_type": "file_exists", "params": {"path": "bar.py"}}
        rc = RuleCheck.from_dict(data)
        assert rc.name == "file"
        assert rc.critical is False  # default

    def test_roundtrip(self):
        original = RuleCheck(name="test", check_type="test_pass", params={"command": "pytest"}, critical=True)
        restored = RuleCheck.from_dict(original.to_dict())
        assert restored.name == original.name
        assert restored.critical == original.critical
        assert restored.params == original.params


class TestEvalResult:
    """EvalResult serialization tests."""

    def test_to_dict(self):
        result = EvalResult(
            task_name="test_001",
            category="code_gen",
            llm_scores={"correctness": 4.0, "readability": 3.5},
            rule_results={"syntax": True, "file_exists": True},
            composite_score=0.85,
            llm_reasoning="Good output",
            elapsed_ms=1500.0,
            tool_trace=[{"type": "tool_call", "tool_name": "bash"}],
        )
        d = result.to_dict()
        assert d["task_name"] == "test_001"
        assert d["composite_score"] == 0.85
        assert d["llm_scores"]["correctness"] == 4.0

    def test_from_dict(self):
        data = {
            "task_name": "fix_001",
            "category": "bug_fix",
            "llm_scores": {"accuracy": 5.0},
            "rule_results": {"syntax": True},
            "composite_score": 0.9,
            "llm_reasoning": "Perfect",
            "elapsed_ms": 2000.0,
            "tool_trace": [],
            "judge_token_count": 100,
            "judge_cost_usd": 0.01,
        }
        result = EvalResult.from_dict(data)
        assert result.task_name == "fix_001"
        assert result.judge_token_count == 100

    def test_from_dict_ignores_extra_fields(self):
        data = {
            "task_name": "test",
            "category": "qa",
            "llm_scores": {},
            "rule_results": {},
            "composite_score": 0.5,
            "llm_reasoning": "",
            "elapsed_ms": 100.0,
            "tool_trace": [],
            "extra_field": "should be ignored",
        }
        result = EvalResult.from_dict(data)
        assert result.task_name == "test"


class TestEvalSuiteResult:
    """EvalSuiteResult tests."""

    def test_to_dict(self):
        result = EvalResult(
            task_name="t1", category="code_gen",
            llm_scores={"a": 4.0}, rule_results={"r1": True},
            composite_score=0.8, llm_reasoning="ok",
            elapsed_ms=100.0, tool_trace=[],
        )
        suite = EvalSuiteResult(
            dataset_name="test_ds",
            total_tasks=1, passed=1, failed=0,
            pass_rate=1.0, avg_composite_score=0.8,
            avg_elapsed_ms=100.0,
            total_judge_tokens=50, total_judge_cost_usd=0.005,
            results=[result], timestamp=datetime(2026, 1, 1),
        )
        d = suite.to_dict()
        assert d["dataset_name"] == "test_ds"
        assert d["total_tasks"] == 1
        assert len(d["results"]) == 1


class TestTaskDefinitionExtended:
    """TaskDefinition extended fields and backward compatibility."""

    def test_extended_fields(self):
        task = TaskDefinition(
            name="gen_001",
            description="test task",
            prompt="Create a function",
            category="code_gen",
            difficulty="easy",
            rubric=[RubricItem(name="correctness", description="ok", weight=1.0)],
            rule_checks=[RuleCheck(name="syntax", check_type="syntax_valid", critical=True)],
        )
        assert task.category == "code_gen"
        assert len(task.rubric) == 1
        assert len(task.rule_checks) == 1

    def test_backward_compatibility_defaults(self):
        """Old data without rubric/rule_checks should work with defaults."""
        data = {"name": "old_task", "description": "old"}
        task = TaskDefinition.from_dict(data)
        assert task.category == ""
        assert task.difficulty == "medium"
        assert task.rubric == []
        assert task.rule_checks == []
        assert task.context == {}
        assert task.reference is None

    def test_roundtrip_with_extended_fields(self):
        original = TaskDefinition(
            name="test",
            description="desc",
            category="bug_fix",
            difficulty="hard",
            context={"initial_files": {"foo.py": "print(1)"}},
            reference="def foo(): pass",
            rubric=[RubricItem(name="a", description="b", weight=0.5)],
            rule_checks=[RuleCheck(name="c", check_type="contains", params={"pattern": "x"})],
        )
        restored = TaskDefinition.from_dict(original.to_dict())
        assert restored.category == "bug_fix"
        assert restored.difficulty == "hard"
        assert len(restored.rubric) == 1
        assert len(restored.rule_checks) == 1
        assert restored.context == original.context
