"""Tests for EvalRunner and AgentBridge."""

import asyncio
import json
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from evaluation.models import (
    EvalResult,
    RubricItem,
    RuleCheck,
    TaskDefinition,
)
from evaluation.agent_bridge import (
    AgentBridge,
    AgentBridgeResult,
)
from evaluation.eval_runner import EvalRunner
from evaluation.judges.hybrid_judge import (
    HybridJudge,
    HybridJudgeResult,
)
from evaluation.judges.base_judge import RuleCheckResult


# ==================== EvalRunner.load_dataset Tests ====================


class TestEvalRunnerLoadDataset:
    """Tests for dataset loading."""

    def test_load_valid_dataset(self, tmp_path: Path):
        """Load a well-formed JSON dataset."""
        dataset = {
            "dataset_name": "test",
            "tasks": [
                {
                    "name": "t1",
                    "description": "task 1",
                    "prompt": "do something",
                    "category": "code_gen",
                    "difficulty": "easy",
                    "rubric": [
                        {"name": "quality", "description": "Quality", "weight": 1.0}
                    ],
                    "rule_checks": [
                        {"name": "syntax", "check_type": "syntax_valid", "critical": True}
                    ],
                }
            ],
        }
        ds_path = tmp_path / "test.json"
        ds_path.write_text(json.dumps(dataset), encoding="utf-8")

        tasks = EvalRunner.load_dataset(ds_path)
        assert len(tasks) == 1
        assert tasks[0].name == "t1"
        assert tasks[0].category == "code_gen"
        assert len(tasks[0].rubric) == 1
        assert len(tasks[0].rule_checks) == 1

    def test_load_nonexistent_raises(self):
        with pytest.raises(FileNotFoundError):
            EvalRunner.load_dataset("/nonexistent/path.json")

    def test_load_real_datasets(self):
        """Verify actual dataset files load correctly."""
        datasets_dir = Path("evaluation/datasets")
        if not datasets_dir.exists():
            pytest.skip("eval_datasets not found")
        for ds_file in datasets_dir.glob("*.json"):
            meta = json.loads(ds_file.read_text(encoding="utf-8"))
            # 参考轨迹数据集（如 swe_smith_trajs）不含评测任务，跳过
            if isinstance(meta, dict) and meta.get("format") == "reference":
                continue
            tasks = EvalRunner.load_dataset(ds_file)
            assert len(tasks) > 0, f"Dataset {ds_file.name} has no tasks"
            for task in tasks:
                assert task.name, f"Task missing name in {ds_file.name}"
                assert task.prompt, f"Task '{task.name}' missing prompt"


# ==================== EvalRunner.run_single Tests ====================


class TestEvalRunnerRunSingle:
    """Tests for single task evaluation (with mocked bridge and judge)."""

    @pytest.fixture
    def runner(self, tmp_path: Path):
        mock_bridge = AsyncMock(spec=AgentBridge)
        mock_bridge.invoke.return_value = AgentBridgeResult(
            output="def foo():\n    return 42\n",
            tool_trace=[{"type": "tool_call", "tool_name": "write", "args": {}}],
            elapsed_ms=1500.0,
            timed_out=False,
        )

        mock_judge = AsyncMock(spec=HybridJudge)
        mock_judge.judge.return_value = HybridJudgeResult(
            rule_results=[RuleCheckResult(name="syntax", passed=True, detail="OK")],
            llm_scores={"quality": 4.0},
            llm_reasoning="Good",
            composite_score=0.85,
            judge_token_count=50,
        )

        return EvalRunner(
            agent_bridge=mock_bridge,
            hybrid_judge=mock_judge,
            results_dir=tmp_path / "results",
        )

    @pytest.mark.asyncio
    async def test_run_single_basic(self, runner: EvalRunner):
        """run_single produces a valid EvalResult."""
        task = TaskDefinition(
            name="test_001",
            description="Basic test",
            prompt="Create a function",
            category="code_gen",
            timeout_seconds=60,
        )

        result = await runner.run_single(task)
        assert isinstance(result, EvalResult)
        assert result.task_name == "test_001"
        assert result.composite_score == 0.85
        assert result.elapsed_ms == 1500.0

    @pytest.mark.asyncio
    async def test_run_single_with_initial_files(self, runner: EvalRunner):
        """Initial files from context are written to temp directory."""
        task = TaskDefinition(
            name="fix_001",
            description="Fix bug",
            prompt="Fix the bug",
            category="bug_fix",
            context={"initial_files": {"bug.py": "x = 1\n"}},
            timeout_seconds=60,
        )

        result = await runner.run_single(task)
        assert result.task_name == "fix_001"


# ==================== EvalRunner Aggregation Tests ====================


class TestEvalRunnerAggregation:
    """Tests for result aggregation."""

    def test_aggregate_basic(self):
        results = [
            EvalResult(
                task_name="t1", category="code_gen",
                llm_scores={"q": 4.0}, rule_results={"r": True},
                composite_score=0.9, llm_reasoning="", elapsed_ms=1000.0,
                tool_trace=[], judge_token_count=10,
            ),
            EvalResult(
                task_name="t2", category="code_gen",
                llm_scores={"q": 2.0}, rule_results={"r": False},
                composite_score=0.3, llm_reasoning="", elapsed_ms=2000.0,
                tool_trace=[], judge_token_count=20,
            ),
        ]

        suite = EvalRunner._aggregate(results, "test_ds")
        assert suite.total_tasks == 2
        assert suite.passed == 1  # t1 passes (>= 0.6)
        assert suite.failed == 1
        assert abs(suite.pass_rate - 0.5) < 0.01
        assert abs(suite.avg_composite_score - 0.6) < 0.01
        assert suite.total_judge_tokens == 30

    def test_aggregate_empty(self):
        suite = EvalRunner._aggregate([], "empty")
        assert suite.total_tasks == 0
        assert suite.pass_rate == 0.0


# ==================== AgentBridge Tests ====================


class TestAgentBridgeProcessUpdate:
    """Tests for AgentBridge._process_update static method."""

    def test_process_ai_message(self):
        from langchain_core.messages import AIMessage, ToolMessage

        output_parts: list[str] = []
        tool_trace: list[dict] = []

        chunk = {
            "agent": {
                "messages": [
                    AIMessage(content="Here is the code", tool_calls=[
                        {"name": "write_file", "args": {"path": "foo.py"}, "id": "tc1"}
                    ]),
                ]
            }
        }

        AgentBridge._process_update(chunk, output_parts, tool_trace)
        assert "Here is the code" in output_parts
        assert len(tool_trace) == 1
        assert tool_trace[0]["tool_name"] == "write_file"

    def test_process_tool_message(self):
        from langchain_core.messages import ToolMessage

        output_parts: list[str] = []
        tool_trace: list[dict] = []

        chunk = {
            "tools": {
                "messages": [
                    ToolMessage(content="File written successfully", tool_call_id="tc1"),
                ]
            }
        }

        AgentBridge._process_update(chunk, output_parts, tool_trace)
        assert len(tool_trace) == 1
        assert tool_trace[0]["type"] == "tool_result"
        assert tool_trace[0]["tool_call_id"] == "tc1"

    def test_process_non_dict_ignored(self):
        output_parts: list[str] = []
        tool_trace: list[dict] = []
        AgentBridge._process_update("not a dict", output_parts, tool_trace)
        assert output_parts == []
        assert tool_trace == []


# ==================== Persistence Tests ====================


class TestEvalRunnerPersistence:
    """Tests for incremental persistence."""

    @pytest.mark.asyncio
    async def test_persist_incremental(self, tmp_path: Path):
        results_dir = tmp_path / "eval_results"
        runner = EvalRunner(
            agent_bridge=AsyncMock(),
            hybrid_judge=AsyncMock(),
            results_dir=results_dir,
        )

        results = [
            EvalResult(
                task_name="t1", category="test",
                llm_scores={}, rule_results={},
                composite_score=0.8, llm_reasoning="",
                elapsed_ms=100.0, tool_trace=[],
            ),
        ]

        ds_path = tmp_path / "test_ds.json"
        runner._persist_incremental(ds_path, results)

        date_str = datetime.now().strftime("%Y%m%d")
        out_file = results_dir / f"test_ds_{date_str}.json"
        assert out_file.exists()

        data = json.loads(out_file.read_text(encoding="utf-8"))
        assert len(data) == 1
        assert data[0]["task_name"] == "t1"
