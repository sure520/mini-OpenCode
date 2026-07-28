"""Tests for evaluation judges — RuleJudge, LLMJudge (mock), HybridJudge."""

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from evaluation.models import RubricItem, RuleCheck, TaskDefinition
from evaluation.judges.base_judge import RuleCheckResult
from evaluation.judges.hybrid_judge import (
    HybridJudge,
    HybridJudgeResult,
)
from evaluation.judges.llm_judge import (
    LLMJudge,
    LLMJudgeResult,
    _extract_json_from_text,
)
from evaluation.judges.rule_judge import RuleJudge


# ==================== RuleJudge Tests ====================


class TestRuleJudge:
    """Tests for deterministic rule-based judge."""

    @pytest.fixture
    def rule_judge(self, tmp_path: Path):
        """Create a RuleJudge with a temp project directory."""
        return RuleJudge(project_dir=tmp_path)

    @pytest.mark.asyncio
    async def test_file_exists_pass(self, rule_judge: RuleJudge, tmp_path: Path):
        (tmp_path / "hello.py").write_text("print('hi')")
        rule = RuleCheck(name="check", check_type="file_exists", params={"path": "hello.py"})
        result = await rule_judge.check(rule, "")
        assert result.passed is True

    @pytest.mark.asyncio
    async def test_file_exists_fail(self, rule_judge: RuleJudge):
        rule = RuleCheck(name="check", check_type="file_exists", params={"path": "nope.py"})
        result = await rule_judge.check(rule, "")
        assert result.passed is False

    @pytest.mark.asyncio
    async def test_file_exists_missing_param(self, rule_judge: RuleJudge):
        rule = RuleCheck(name="check", check_type="file_exists", params={})
        result = await rule_judge.check(rule, "")
        assert result.passed is False
        assert "Missing" in result.detail

    @pytest.mark.asyncio
    async def test_syntax_valid_python(self, rule_judge: RuleJudge, tmp_path: Path):
        (tmp_path / "good.py").write_text("def foo(x: int) -> int:\n    return x + 1\n")
        rule = RuleCheck(name="syntax", check_type="syntax_valid", params={"path": "good.py"})
        result = await rule_judge.check(rule, "")
        assert result.passed is True

    @pytest.mark.asyncio
    async def test_syntax_invalid_python(self, rule_judge: RuleJudge, tmp_path: Path):
        (tmp_path / "bad.py").write_text("def foo(\n    return x +\n")
        rule = RuleCheck(name="syntax", check_type="syntax_valid", params={"path": "bad.py"})
        result = await rule_judge.check(rule, "")
        assert result.passed is False
        assert "syntax error" in result.detail.lower()

    @pytest.mark.asyncio
    async def test_syntax_valid_json(self, rule_judge: RuleJudge, tmp_path: Path):
        (tmp_path / "data.json").write_text('{"key": "value"}')
        rule = RuleCheck(name="syntax", check_type="syntax_valid", params={"path": "data.json", "language": "json"})
        result = await rule_judge.check(rule, "")
        assert result.passed is True

    @pytest.mark.asyncio
    async def test_syntax_valid_no_file(self, rule_judge: RuleJudge):
        """Test syntax check on agent_output when no path specified."""
        rule = RuleCheck(name="syntax", check_type="syntax_valid", params={})
        result = await rule_judge.check(rule, "def foo():\n    return 42\n")
        assert result.passed is True

    @pytest.mark.asyncio
    async def test_contains_pass(self, rule_judge: RuleJudge):
        rule = RuleCheck(name="check", check_type="contains", params={"pattern": "asyncio"})
        result = await rule_judge.check(rule, "import asyncio\nasync def main(): pass")
        assert result.passed is True

    @pytest.mark.asyncio
    async def test_contains_fail(self, rule_judge: RuleJudge):
        rule = RuleCheck(name="check", check_type="contains", params={"pattern": "asyncio"})
        result = await rule_judge.check(rule, "import threading\ndef main(): pass")
        assert result.passed is False

    @pytest.mark.asyncio
    async def test_not_contains_pass(self, rule_judge: RuleJudge):
        rule = RuleCheck(name="check", check_type="not_contains", params={"pattern": "SyntaxError"})
        result = await rule_judge.check(rule, "Everything is fine")
        assert result.passed is True

    @pytest.mark.asyncio
    async def test_not_contains_fail(self, rule_judge: RuleJudge):
        rule = RuleCheck(name="check", check_type="not_contains", params={"pattern": "SyntaxError"})
        result = await rule_judge.check(rule, "Got SyntaxError on line 5")
        assert result.passed is False

    @pytest.mark.asyncio
    async def test_test_pass_local_fallback_pass(self, rule_judge: RuleJudge, tmp_path: Path):
        """test_pass without sandbox falls back to local subprocess execution."""
        (tmp_path / "test_ok.py").write_text("print('all good')\n")
        rule = RuleCheck(
            name="test",
            check_type="test_pass",
            params={"command": "python test_ok.py"},
        )
        result = await rule_judge.check(rule, "")
        assert result.passed is True
        assert "exit_code=0" in result.detail

    @pytest.mark.asyncio
    async def test_test_pass_local_fallback_fail(self, rule_judge: RuleJudge, tmp_path: Path):
        """test_pass local fallback reports failure on non-zero exit code."""
        (tmp_path / "test_fail.py").write_text("import sys; sys.exit(1)\n")
        rule = RuleCheck(
            name="test",
            check_type="test_pass",
            params={"command": "python test_fail.py"},
        )
        result = await rule_judge.check(rule, "")
        assert result.passed is False
        assert "exit_code=1" in result.detail

    @pytest.mark.asyncio
    async def test_test_pass_missing_command(self, rule_judge: RuleJudge):
        """test_pass returns failure when command param is missing."""
        rule = RuleCheck(name="test", check_type="test_pass", params={})
        result = await rule_judge.check(rule, "")
        assert result.passed is False
        assert "Missing 'command'" in result.detail

    @pytest.mark.asyncio
    async def test_import_valid_pass(self, rule_judge: RuleJudge, tmp_path: Path):
        (tmp_path / "mod.py").write_text("import os\nimport json\nfrom pathlib import Path\n")
        rule = RuleCheck(name="imports", check_type="import_valid", params={"path": "mod.py", "modules": ["os", "json"]})
        result = await rule_judge.check(rule, "")
        assert result.passed is True

    @pytest.mark.asyncio
    async def test_import_valid_missing_module(self, rule_judge: RuleJudge, tmp_path: Path):
        (tmp_path / "mod.py").write_text("import os\n")
        rule = RuleCheck(name="imports", check_type="import_valid", params={"path": "mod.py", "modules": ["os", "numpy"]})
        result = await rule_judge.check(rule, "")
        assert result.passed is False
        assert "numpy" in result.detail

    @pytest.mark.asyncio
    async def test_unknown_check_type(self, rule_judge: RuleJudge):
        rule = RuleCheck(name="bad", check_type="nonexistent", params={})
        result = await rule_judge.check(rule, "")
        assert result.passed is False
        assert "Unknown" in result.detail

    @pytest.mark.asyncio
    async def test_check_all(self, rule_judge: RuleJudge, tmp_path: Path):
        (tmp_path / "ok.py").write_text("x = 1\n")
        rules = [
            RuleCheck(name="file", check_type="file_exists", params={"path": "ok.py"}),
            RuleCheck(name="syntax", check_type="syntax_valid", params={"path": "ok.py"}),
        ]
        results = await rule_judge.check_all(rules, "")
        assert len(results) == 2
        assert all(r.passed for r in results)


# ==================== LLMJudge Tests ====================


class TestLLMJudge:
    """Tests for LLM-as-Judge (using mocked LLM responses)."""

    @pytest.mark.asyncio
    async def test_judge_parses_json(self):
        """Test that LLMJudge correctly parses a valid JSON response."""
        mock_model = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = json.dumps({
            "scores": {
                "correctness": {"score": 4, "reason": "Mostly correct"},
                "readability": {"score": 3, "reason": "Could be better"},
            },
            "overall_reasoning": "Good effort overall.",
        })
        mock_response.usage_metadata = {"total_tokens": 100}
        mock_model.ainvoke.return_value = mock_response

        judge = LLMJudge(judge_model=mock_model)
        task = TaskDefinition(
            name="test",
            description="Test task",
            prompt="Do something",
            rubric=[
                RubricItem(name="correctness", description="Correct", weight=0.5),
                RubricItem(name="readability", description="Readable", weight=0.5),
            ],
        )

        result = await judge.judge(task, "def foo(): return 42", [])
        assert result.scores["correctness"] == 4.0
        assert result.scores["readability"] == 3.0
        assert result.reasoning == "Good effort overall."
        assert result.token_count == 100

    @pytest.mark.asyncio
    async def test_judge_no_rubric_skips(self):
        """No rubric → returns empty scores."""
        judge = LLMJudge(judge_model=AsyncMock())
        task = TaskDefinition(name="test", description="test", prompt="test")
        result = await judge.judge(task, "output", [])
        assert result.scores == {}

    @pytest.mark.asyncio
    async def test_judge_malformed_json_fallback(self):
        """Malformed JSON → all dimensions get 0 score."""
        mock_model = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "This is not valid JSON at all"
        mock_response.usage_metadata = {}
        mock_model.ainvoke.return_value = mock_response

        judge = LLMJudge(judge_model=mock_model)
        task = TaskDefinition(
            name="test",
            description="test",
            prompt="test",
            rubric=[RubricItem(name="quality", description="Quality", weight=1.0)],
        )
        result = await judge.judge(task, "output", [])
        assert result.scores["quality"] == 0.0

    @pytest.mark.asyncio
    async def test_judge_clamps_score(self):
        """Score exceeding scale should be clamped."""
        mock_model = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = json.dumps({
            "scores": {"quality": {"score": 99, "reason": "too high"}},
            "overall_reasoning": "",
        })
        mock_response.usage_metadata = {}
        mock_model.ainvoke.return_value = mock_response

        judge = LLMJudge(judge_model=mock_model)
        task = TaskDefinition(
            name="test",
            description="test",
            prompt="test",
            rubric=[RubricItem(name="quality", description="Quality", weight=1.0, scale=5)],
        )
        result = await judge.judge(task, "output", [])
        assert result.scores["quality"] == 5.0  # clamped to scale


class TestExtractJsonFromText:
    """Test JSON extraction helper."""

    def test_bare_json(self):
        assert _extract_json_from_text('{"a": 1}') == '{"a": 1}'

    def test_json_in_code_block(self):
        text = 'Here:\n```json\n{"a": 1}\n```\nDone.'
        assert _extract_json_from_text(text) == '{"a": 1}'

    def test_json_in_text(self):
        text = 'Some preamble {"key": "val"} trailing text'
        result = _extract_json_from_text(text)
        assert result is not None
        assert "key" in result

    def test_no_json(self):
        assert _extract_json_from_text("no json here") is None


# ==================== HybridJudge Tests ====================


class TestHybridJudge:
    """Tests for hybrid judge combining rule + LLM."""

    @pytest.fixture
    def judges(self, tmp_path: Path):
        rule_judge = RuleJudge(project_dir=tmp_path)
        mock_llm_judge = AsyncMock(spec=LLMJudge)
        return rule_judge, mock_llm_judge, tmp_path

    @pytest.mark.asyncio
    async def test_critical_rule_zeroes_score(self, judges):
        """Critical rule failure → composite_score = 0."""
        rule_judge, mock_llm_judge, tmp_path = judges
        mock_llm_judge.judge.return_value = LLMJudgeResult(
            scores={"quality": 5.0},
            reasoning="Perfect",
            token_count=50,
        )

        hybrid = HybridJudge(rule_judge, mock_llm_judge)
        task = TaskDefinition(
            name="test",
            description="test",
            prompt="test",
            rubric=[RubricItem(name="quality", description="Quality", weight=1.0)],
            rule_checks=[
                RuleCheck(name="syntax", check_type="syntax_valid", params={"path": "missing.py"}, critical=True),
            ],
        )

        result = await hybrid.judge(task, "", [])
        assert result.composite_score == 0.0
        assert result.critical_failed is True

    @pytest.mark.asyncio
    async def test_weighted_scoring(self, judges):
        """Normal case: weighted combination of rule + LLM."""
        rule_judge, mock_llm_judge, tmp_path = judges
        # Create a valid file for the rule check
        (tmp_path / "ok.py").write_text("x = 1\n")

        mock_llm_judge.judge.return_value = LLMJudgeResult(
            scores={"quality": 4.0},
            reasoning="Good",
            token_count=30,
        )

        hybrid = HybridJudge(rule_judge, mock_llm_judge, rule_weight=0.4, llm_weight=0.6)
        task = TaskDefinition(
            name="test",
            description="test",
            prompt="test",
            rubric=[RubricItem(name="quality", description="Quality", weight=1.0, scale=5)],
            rule_checks=[
                RuleCheck(name="file", check_type="file_exists", params={"path": "ok.py"}),
            ],
        )

        result = await hybrid.judge(task, "", [])
        # rule_score = 1.0 (file exists), llm_score = 4.0/5 = 0.8
        expected = 0.4 * 1.0 + 0.6 * 0.8  # = 0.88
        assert abs(result.composite_score - expected) < 0.01

    @pytest.mark.asyncio
    async def test_rules_only(self, judges):
        """Task with rules but no rubric → composite = rule_score."""
        rule_judge, mock_llm_judge, tmp_path = judges
        (tmp_path / "ok.py").write_text("x = 1\n")

        mock_llm_judge.judge.return_value = LLMJudgeResult(
            scores={}, reasoning="No rubric", token_count=0,
        )

        hybrid = HybridJudge(rule_judge, mock_llm_judge)
        task = TaskDefinition(
            name="test",
            description="test",
            prompt="test",
            rule_checks=[
                RuleCheck(name="file", check_type="file_exists", params={"path": "ok.py"}),
            ],
        )

        result = await hybrid.judge(task, "", [])
        assert result.composite_score == 1.0  # All rules pass

    @pytest.mark.asyncio
    async def test_rubric_only(self, judges):
        """Task with rubric but no rules → composite = llm_score."""
        rule_judge, mock_llm_judge, _ = judges
        mock_llm_judge.judge.return_value = LLMJudgeResult(
            scores={"quality": 3.0}, reasoning="OK", token_count=20,
        )

        hybrid = HybridJudge(rule_judge, mock_llm_judge)
        task = TaskDefinition(
            name="test",
            description="test",
            prompt="test",
            rubric=[RubricItem(name="quality", description="Quality", weight=1.0, scale=5)],
        )

        result = await hybrid.judge(task, "output", [])
        assert abs(result.composite_score - 0.6) < 0.01  # 3/5 = 0.6

    @pytest.mark.asyncio
    async def test_no_rules_no_rubric(self, judges):
        """Neither rules nor rubric → composite = 1.0."""
        rule_judge, mock_llm_judge, _ = judges
        mock_llm_judge.judge.return_value = LLMJudgeResult(
            scores={}, reasoning="", token_count=0,
        )

        hybrid = HybridJudge(rule_judge, mock_llm_judge)
        task = TaskDefinition(name="test", description="test", prompt="test")

        result = await hybrid.judge(task, "", [])
        assert result.composite_score == 1.0
