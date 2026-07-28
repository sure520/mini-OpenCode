"""Tests for PRDBench and OctoCodingBench evaluation modules.

Covers: data models, dataset loading, workspace management, evaluator
parsing, checklist evaluation, Docker manager config, and runner integration.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# =====================================================================
# PRDBench Tests
# =====================================================================


class TestPRDBenchModels:
    """Tests for PRDBench data models."""

    def test_prd_metric_creation(self):
        from evaluation.prdbench.models import PRDMetric

        m = PRDMetric(
            metric="2.1.1 Dish Creation",
            description="Check dish creation works",
            expected_output="2 points: success",
        )
        assert m.metric == "2.1.1 Dish Creation"
        assert "2 points" in m.expected_output

    def test_prdbench_result_to_dict(self):
        from evaluation.prdbench.models import PRDBenchResult, PRDMetricResult

        r = PRDBenchResult(
            task_id=1,
            score=0.75,
            total_score=15,
            metric_count=10,
            max_possible=20,
            metric_results=[
                PRDMetricResult(metric="test", score=2, explanation="ok"),
            ],
        )
        d = r.to_dict()
        assert d["task_id"] == 1
        assert d["score"] == 0.75
        assert len(d["metric_results"]) == 1

    def test_prdbench_result_from_dict_roundtrip(self):
        from evaluation.prdbench.models import PRDBenchResult, PRDMetricResult

        original = PRDBenchResult(
            task_id=5,
            score=0.5,
            total_score=10,
            metric_count=10,
            max_possible=20,
            metric_results=[
                PRDMetricResult(metric="m1", score=1, explanation="partial"),
                PRDMetricResult(metric="m2", score=2, explanation="full"),
            ],
            elapsed_ms=12345.0,
        )
        d = original.to_dict()
        restored = PRDBenchResult.from_dict(d)
        assert restored.task_id == 5
        assert restored.score == 0.5
        assert len(restored.metric_results) == 2

    def test_suite_result_aggregation(self):
        from evaluation.prdbench.models import (
            PRDBenchResult,
            PRDBenchSuiteResult,
        )

        suite = PRDBenchSuiteResult(
            total=3,
            completed=2,
            failed=1,
            avg_score=0.65,
            results=[
                PRDBenchResult(task_id=1, score=0.7),
                PRDBenchResult(task_id=2, score=0.6),
                PRDBenchResult(task_id=3, error="timeout"),
            ],
        )
        d = suite.to_dict()
        assert d["total"] == 3
        assert d["completed"] == 2
        assert len(d["results"]) == 3
        assert "timestamp" in d


class TestPRDBenchDataset:
    """Tests for PRDBench dataset loading."""

    def test_load_prdbench_from_real_path(self):
        from evaluation.prdbench.dataset import DEFAULT_PRDBENCH_ROOT, load_prdbench

        if not DEFAULT_PRDBENCH_ROOT.exists():
            pytest.skip("PRDBench dataset not available")
        tasks = load_prdbench()
        assert len(tasks) == 50
        assert tasks[0].task_id == 1

    def test_select_subset_verify(self):
        from evaluation.prdbench.dataset import select_subset
        from evaluation.prdbench.models import PRDBenchTask

        tasks = [
            PRDBenchTask(task_id=i, prd_path="", test_plan_path="",
                         metric_path="", source_dir="", evaluation_dir="")
            for i in range(1, 51)
        ]
        subset = select_subset(tasks, phase="verify")
        assert len(subset) == 3  # VERIFY_TASK_IDS = [1, 2, 5]
        ids = {t.task_id for t in subset}
        assert ids == {1, 2, 5}

    def test_select_subset_by_task_ids(self):
        from evaluation.prdbench.dataset import select_subset
        from evaluation.prdbench.models import PRDBenchTask

        tasks = [
            PRDBenchTask(task_id=i, prd_path="", test_plan_path="",
                         metric_path="", source_dir="", evaluation_dir="")
            for i in range(1, 11)
        ]
        subset = select_subset(tasks, phase="full", task_ids=[3, 7])
        assert len(subset) == 2
        assert {t.task_id for t in subset} == {3, 7}

    def test_load_metrics(self):
        from evaluation.prdbench.dataset import DEFAULT_PRDBENCH_ROOT, load_metrics, load_prdbench

        if not DEFAULT_PRDBENCH_ROOT.exists():
            pytest.skip("PRDBench dataset not available")
        tasks = load_prdbench()
        metrics = load_metrics(tasks[0])
        assert len(metrics) > 0
        assert metrics[0].metric

    def test_load_test_plan(self):
        from evaluation.prdbench.dataset import DEFAULT_PRDBENCH_ROOT, load_test_plan, load_prdbench

        if not DEFAULT_PRDBENCH_ROOT.exists():
            pytest.skip("PRDBench dataset not available")
        tasks = load_prdbench()
        plan = load_test_plan(tasks[0])
        assert len(plan) > 0
        assert plan[0].type in ("file_comparison", "shell_interaction", "unit_test")


class TestPRDWorkspace:
    """Tests for PRDWorkspace."""

    def test_prepare_creates_workspace(self):
        from evaluation.prdbench.workspace import PRDWorkspace

        with tempfile.TemporaryDirectory() as tmpdir:
            ws = PRDWorkspace(base_dir=tmpdir)
            # Create a fake source dir
            src = Path(tmpdir) / "fake_src"
            src.mkdir()
            (src / "PRD.md").write_text("# Test PRD")
            (src / "main.py").write_text("print('hello')")

            workspace = ws.prepare(task_id=1, source_dir=src)
            assert workspace.exists()
            assert (workspace / "src" / "PRD.md").exists()
            assert (workspace / "reports").exists()

    def test_cleanup_removes_workspace(self):
        from evaluation.prdbench.workspace import PRDWorkspace

        with tempfile.TemporaryDirectory() as tmpdir:
            ws = PRDWorkspace(base_dir=tmpdir)
            src = Path(tmpdir) / "fake_src"
            src.mkdir()
            (src / "test.py").write_text("pass")

            workspace = ws.prepare(task_id=1, source_dir=src)
            assert workspace.exists()
            ws.cleanup(task_id=1)
            assert not workspace.exists()


class TestPRDEvaluator:
    """Tests for PRDBench evaluator."""

    def test_parse_score_report_json_array(self):
        from evaluation.prdbench.evaluator import parse_score_report

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(
                [
                    {"metric": "m1", "score": 2, "explanation": "full"},
                    {"metric": "m2", "score": 1, "explanation": "partial"},
                    {"metric": "m3", "score": 0, "explanation": "failed"},
                ],
                f,
            )
            f.flush()
            results = parse_score_report(f.name)

        assert len(results) == 3
        assert results[0].score == 2
        assert results[1].score == 1
        assert results[2].score == 0

    def test_parse_score_report_jsonl(self):
        from evaluation.prdbench.evaluator import parse_score_report

        with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
            f.write('{"metric": "a", "score": 2, "explanation": "ok"}\n')
            f.write('{"metric": "b", "score": 1, "explanation": "meh"}\n')
            f.flush()
            results = parse_score_report(f.name)

        assert len(results) == 2

    def test_parse_score_report_empty(self):
        from evaluation.prdbench.evaluator import parse_score_report

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            f.write("")
            f.flush()
            results = parse_score_report(f.name)
        assert results == []

    def test_calculate_score(self):
        from evaluation.prdbench.evaluator import calculate_score
        from evaluation.prdbench.models import PRDMetricResult

        results = [
            PRDMetricResult(metric="a", score=2),
            PRDMetricResult(metric="b", score=1),
            PRDMetricResult(metric="c", score=0),
        ]
        total, count, normalized = calculate_score(results)
        assert total == 3
        assert count == 3
        assert normalized == 0.5  # 3 / (3*2) = 0.5

    def test_calculate_score_empty(self):
        from evaluation.prdbench.evaluator import calculate_score

        total, count, normalized = calculate_score([])
        assert total == 0
        assert count == 0
        assert normalized == 0.0

    def test_score_clamped_to_0_2(self):
        from evaluation.prdbench.evaluator import parse_score_report

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(
                [{"metric": "m1", "score": 5, "explanation": "overflow"}],
                f,
            )
            f.flush()
            results = parse_score_report(f.name)
        assert results[0].score == 2  # Clamped


# =====================================================================
# OctoCodingBench Tests
# =====================================================================


class TestOctoCodingBenchModels:
    """Tests for OctoCodingBench data models."""

    def test_task_from_dict(self):
        from evaluation.octo_codingbench.models import OctoCodingBenchTask

        data = {
            "instance_id": "test-001",
            "user_query": ["Fix the bug"],
            "system_prompt": "You are an assistant",
            "category": "Claude.md",
            "image": "minimaxai/feedfeed:test",
            "workspace_abs_path": "/workspace/test",
            "scaffold": {"name": "claudecode", "version": "2.0.69"},
            "checklist": {
                "SP": {
                    "description": "System prompt checks",
                    "checks": [
                        {
                            "check_id": "sp_001",
                            "description": "Follows rules",
                            "check_type": "compliance",
                        },
                        {
                            "check_id": "sp_002",
                            "description": "Uses tools correctly",
                            "check_type": "compliance",
                        },
                    ],
                },
            },
        }
        task = OctoCodingBenchTask.from_dict(data)
        assert task.instance_id == "test-001"
        assert len(task.user_query) == 1
        assert "SP" in task.checklist
        assert len(task.checklist["SP"].checks) == 2
        assert task.total_checks() == 2

    def test_task_to_dict_roundtrip(self):
        from evaluation.octo_codingbench.models import (
            ChecklistCategory,
            ChecklistCheck,
            OctoCodingBenchTask,
        )

        task = OctoCodingBenchTask(
            instance_id="round-trip",
            user_query=["Do something"],
            checklist={
                "UQ": ChecklistCategory(
                    name="UQ",
                    description="User query checks",
                    checks=[
                        ChecklistCheck(
                            check_id="uq_001",
                            description="Check A",
                            check_type="understanding",
                        ),
                    ],
                ),
            },
        )
        d = task.to_dict()
        restored = OctoCodingBenchTask.from_dict(d)
        assert restored.instance_id == "round-trip"
        assert restored.total_checks() == 1

    def test_result_serialization(self):
        from evaluation.octo_codingbench.models import (
            CheckResult,
            OctoCodingBenchResult,
        )

        r = OctoCodingBenchResult(
            instance_id="test-result",
            pass_rate=0.8,
            total_checks=10,
            passed_checks=8,
            check_results=[
                CheckResult(check_id="c1", passed=True, score=1.0),
                CheckResult(check_id="c2", passed=False, score=0.0),
            ],
        )
        d = r.to_dict()
        restored = OctoCodingBenchResult.from_dict(d)
        assert restored.instance_id == "test-result"
        assert restored.pass_rate == 0.8
        assert len(restored.check_results) == 2


class TestOctoCodingBenchDataset:
    """Tests for OctoCodingBench dataset loading."""

    def test_load_from_real_path(self):
        from evaluation.octo_codingbench.dataset import (
            DEFAULT_JSONL,
            load_octo_codingbench,
        )

        if not DEFAULT_JSONL.exists():
            pytest.skip("OctoCodingBench dataset not available")
        tasks = load_octo_codingbench()
        assert len(tasks) > 0
        assert tasks[0].instance_id

    def test_select_subset_verify(self):
        from evaluation.octo_codingbench.dataset import select_subset
        from evaluation.octo_codingbench.models import OctoCodingBenchTask

        tasks = [
            OctoCodingBenchTask(instance_id=f"task-{i}", user_query=["q"])
            for i in range(10)
        ]
        subset = select_subset(tasks, phase="verify")
        assert len(subset) == 3  # VERIFY_COUNT

    def test_select_subset_by_count(self):
        from evaluation.octo_codingbench.dataset import select_subset
        from evaluation.octo_codingbench.models import OctoCodingBenchTask

        tasks = [
            OctoCodingBenchTask(instance_id=f"task-{i}", user_query=["q"])
            for i in range(10)
        ]
        subset = select_subset(tasks, phase="full", count=5)
        assert len(subset) == 5

    def test_get_unique_images(self):
        from evaluation.octo_codingbench.dataset import get_unique_images
        from evaluation.octo_codingbench.models import OctoCodingBenchTask

        tasks = [
            OctoCodingBenchTask(instance_id="a", user_query=["q"], image="img:v1"),
            OctoCodingBenchTask(instance_id="b", user_query=["q"], image="img:v2"),
            OctoCodingBenchTask(instance_id="c", user_query=["q"], image="img:v1"),
        ]
        images = get_unique_images(tasks)
        assert images == ["img:v1", "img:v2"]


class TestChecklistEvaluator:
    """Tests for the checklist-based LLM Judge."""

    def test_build_judge_prompt(self):
        from evaluation.octo_codingbench.checklist_evaluator import (
            build_judge_prompt,
        )
        from evaluation.octo_codingbench.models import (
            ChecklistCategory,
            ChecklistCheck,
            OctoCodingBenchTask,
        )

        task = OctoCodingBenchTask(
            instance_id="test",
            user_query=["Fix bug"],
            checklist={
                "SP": ChecklistCategory(
                    name="SP",
                    description="System prompt checks",
                    checks=[
                        ChecklistCheck(
                            check_id="sp_001",
                            description="No emoji",
                            check_type="compliance",
                        ),
                    ],
                ),
            },
        )
        prompt = build_judge_prompt(
            task=task,
            agent_output="I fixed the bug",
            tool_trace=[
                {"type": "tool_call", "tool_name": "read", "args": {"path": "/file"}},
            ],
        )
        assert "sp_001" in prompt
        assert "No emoji" in prompt
        assert "I fixed the bug" in prompt

    def test_parse_judge_response_jsonl(self):
        from evaluation.octo_codingbench.checklist_evaluator import (
            parse_judge_response,
        )
        from evaluation.octo_codingbench.models import (
            ChecklistCategory,
            ChecklistCheck,
            OctoCodingBenchTask,
        )

        task = OctoCodingBenchTask(
            instance_id="test",
            user_query=["q"],
            checklist={
                "SP": ChecklistCategory(
                    name="SP",
                    description="SP",
                    checks=[
                        ChecklistCheck(check_id="c1", description="d", check_type="compliance"),
                        ChecklistCheck(check_id="c2", description="d", check_type="compliance"),
                    ],
                ),
            },
        )
        response = (
            '{"check_id": "c1", "passed": true, "reasoning": "ok"}\n'
            '{"check_id": "c2", "passed": false, "reasoning": "failed"}\n'
        )
        results = parse_judge_response(response, task)
        assert len(results) == 2
        assert results[0].passed is True
        assert results[1].passed is False

    def test_calculate_pass_rate(self):
        from evaluation.octo_codingbench.checklist_evaluator import (
            calculate_pass_rate,
        )
        from evaluation.octo_codingbench.models import CheckResult

        results = [
            CheckResult(check_id="a", passed=True, score=1.0),
            CheckResult(check_id="b", passed=True, score=1.0),
            CheckResult(check_id="c", passed=False, score=0.0),
            CheckResult(check_id="d", passed=False, score=0.0),
        ]
        passed, total, rate = calculate_pass_rate(results)
        assert passed == 2
        assert total == 4
        assert rate == 0.5

    def test_missing_checks_marked_as_failed(self):
        from evaluation.octo_codingbench.checklist_evaluator import (
            parse_judge_response,
        )
        from evaluation.octo_codingbench.models import (
            ChecklistCategory,
            ChecklistCheck,
            OctoCodingBenchTask,
        )

        task = OctoCodingBenchTask(
            instance_id="test",
            user_query=["q"],
            checklist={
                "SP": ChecklistCategory(
                    name="SP",
                    description="SP",
                    checks=[
                        ChecklistCheck(check_id="c1", description="d", check_type="compliance"),
                        ChecklistCheck(check_id="c2", description="d", check_type="compliance"),
                    ],
                ),
            },
        )
        # Only c1 in response, c2 is missing
        response = '{"check_id": "c1", "passed": true, "reasoning": "ok"}\n'
        results = parse_judge_response(response, task)
        assert len(results) == 2
        c2_result = next(r for r in results if r.check_id == "c2")
        assert c2_result.passed is False
        assert "Not evaluated" in c2_result.reasoning


class TestDockerManager:
    """Tests for DockerManager configuration."""

    def test_init_default_network(self):
        from evaluation.octo_codingbench.docker_manager import DockerManager

        dm = DockerManager()
        assert dm._network_mode == "bridge"

    def test_init_custom_network(self):
        from evaluation.octo_codingbench.docker_manager import DockerManager

        dm = DockerManager(network_mode="none")
        assert dm._network_mode == "none"


class TestRunnerIntegration:
    """Integration tests for runners (with mocked agent)."""

    @pytest.mark.asyncio
    async def test_prdbench_runner_accepts_params(self):
        from evaluation.prdbench.runner import PRDBenchRunner
        from evaluation.prdbench.workspace import PRDWorkspace

        with tempfile.TemporaryDirectory() as tmpdir:
            ws = PRDWorkspace(base_dir=tmpdir)
            bridge = MagicMock()
            runner = PRDBenchRunner(
                agent_bridge=bridge,
                workspace=ws,
                agent_timeout=300,
                enable_trajectory=True,
            )
            assert runner._timeout == 300
            assert runner._enable_trajectory is True

    @pytest.mark.asyncio
    async def test_octo_runner_accepts_params(self):
        from evaluation.octo_codingbench.docker_manager import DockerManager
        from evaluation.octo_codingbench.runner import OctoCodingBenchRunner

        bridge = MagicMock()
        dm = DockerManager()
        runner = OctoCodingBenchRunner(
            agent_bridge=bridge,
            docker_manager=dm,
            agent_timeout=200,
        )
        assert runner._timeout == 200
