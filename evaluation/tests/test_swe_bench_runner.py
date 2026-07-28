"""SWE-bench Runner 单元测试。

This module tests:
1. SWEBenchInstance - 数据模型和 JSON 字段解析
2. Dataset loading - parquet 加载和子集选择
3. TestEvaluator - pytest 输出解析和评判逻辑
4. SWEBenchRunner - prompt 构造和结果持久化
5. RepoEnvironment - 配置和约束映射
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from evaluation.swe_bench.models import (
    SWEBenchInstance,
    SWEBenchResult,
    SWEBenchSuiteResult,
    SWEBenchTestResult,
)


# ==================== SWEBenchInstance Tests ====================


class TestSWEBenchInstance:
    """测试 SWE-bench 数据模型。"""

    def test_from_dict_parses_json_fields(self):
        """测试 from_dict 正确解析 JSON 编码的 FAIL_TO_PASS 和 PASS_TO_PASS。"""
        data = {
            "repo": "psf/requests",
            "instance_id": "psf__requests-1234",
            "base_commit": "abc123",
            "problem_statement": "Fix the timeout bug",
            "patch": "diff --git a/foo.py b/foo.py",
            "test_patch": "diff --git a/test_foo.py b/test_foo.py",
            "FAIL_TO_PASS": '["test_foo.py::test_timeout"]',
            "PASS_TO_PASS": '["test_foo.py::test_basic", "test_foo.py::test_auth"]',
            "difficulty": "<15 min fix",
            "version": "2.28",
        }
        inst = SWEBenchInstance.from_dict(data)

        assert inst.repo == "psf/requests"
        assert inst.instance_id == "psf__requests-1234"
        assert inst.fail_to_pass == ["test_foo.py::test_timeout"]
        assert inst.pass_to_pass == ["test_foo.py::test_basic", "test_foo.py::test_auth"]
        assert inst.difficulty == "<15 min fix"

    def test_from_dict_handles_list_fields(self):
        """测试 from_dict 处理已经是列表的字段。"""
        data = {
            "repo": "pallets/flask",
            "instance_id": "pallets__flask-5014",
            "base_commit": "def456",
            "problem_statement": "Empty name not allowed",
            "patch": "patch",
            "test_patch": "test_patch",
            "FAIL_TO_PASS": ["test_blueprints.py::test_empty"],  # Already a list
            "PASS_TO_PASS": [],  # Empty list
            "difficulty": "<15 min fix",
            "version": "2.3",
        }
        inst = SWEBenchInstance.from_dict(data)

        assert inst.fail_to_pass == ["test_blueprints.py::test_empty"]
        assert inst.pass_to_pass == []

    def test_to_dict_roundtrip(self):
        """测试 to_dict/from_dict 往返一致性。"""
        original = SWEBenchInstance(
            repo="pytest-dev/pytest",
            instance_id="pytest-dev__pytest-10081",
            base_commit="abc789",
            problem_statement="Fix collection bug",
            patch="patch content",
            test_patch="test patch",
            fail_to_pass=["test_a.py::test_one"],
            pass_to_pass=["test_b.py::test_two"],
            difficulty="15 min - 1 hour",
            version="7.4",
        )
        d = original.to_dict()
        restored = SWEBenchInstance.from_dict(d)

        assert restored.repo == original.repo
        assert restored.instance_id == original.instance_id
        assert restored.fail_to_pass == original.fail_to_pass
        assert restored.pass_to_pass == original.pass_to_pass


# ==================== Dataset Loading Tests ====================


class TestDatasetLoading:
    """测试数据集加载和子集选择。"""

    def test_load_swe_bench_returns_500(self):
        """测试 parquet 加载返回 500 个实例。"""
        from evaluation.swe_bench.dataset import load_swe_bench

        instances = load_swe_bench()
        assert len(instances) == 500

    def test_load_swe_bench_fields_populated(self):
        """测试所有实例的必填字段已填充。"""
        from evaluation.swe_bench.dataset import load_swe_bench

        instances = load_swe_bench()
        for inst in instances[:10]:  # Check first 10
            assert inst.repo, f"repo empty for {inst.instance_id}"
            assert inst.instance_id, "instance_id empty"
            assert inst.base_commit, "base_commit empty"
            assert inst.problem_statement, "problem_statement empty"
            assert isinstance(inst.fail_to_pass, list), "fail_to_pass not a list"
            assert isinstance(inst.pass_to_pass, list), "pass_to_pass not a list"

    def test_select_subset_verify_returns_5(self):
        """测试 verify 阶段返回 5 个实例。"""
        from evaluation.swe_bench.dataset import load_swe_bench, select_subset

        instances = load_swe_bench()
        subset = select_subset(instances, phase="verify")
        assert len(subset) == 5

    def test_select_subset_full_returns_25(self):
        """测试 full 阶段返回 25 个实例。"""
        from evaluation.swe_bench.dataset import load_swe_bench, select_subset

        instances = load_swe_bench()
        subset = select_subset(instances, phase="full")
        assert len(subset) == 25

    def test_select_subset_verify_all_easy(self):
        """测试 verify 阶段所有实例都是 <15 min fix。"""
        from evaluation.swe_bench.dataset import load_swe_bench, select_subset

        instances = load_swe_bench()
        subset = select_subset(instances, phase="verify")
        for inst in subset:
            assert inst.difficulty == "<15 min fix", \
                f"{inst.instance_id} has difficulty {inst.difficulty}"

    def test_select_subset_full_covers_5_repos(self):
        """测试 full 阶段覆盖 5 个目标仓库。"""
        from evaluation.swe_bench.dataset import load_swe_bench, select_subset

        instances = load_swe_bench()
        subset = select_subset(instances, phase="full")
        repos = {inst.repo for inst in subset}
        assert len(repos) == 5, f"Expected 5 repos, got {repos}"

    def test_select_subset_invalid_phase_raises(self):
        """测试无效 phase 参数抛出 ValueError。"""
        from evaluation.swe_bench.dataset import load_swe_bench, select_subset

        instances = load_swe_bench()
        with pytest.raises(ValueError, match="Unknown phase"):
            select_subset(instances, phase="invalid")


# ==================== TestEvaluator Tests ====================


class TestEvaluatorParsing:
    """测试 TestEvaluator 的 pytest 输出解析。"""

    def test_parse_passed_test(self):
        """测试解析 PASSED 测试。"""
        from evaluation.swe_bench.evaluator import TestEvaluator

        output = "PASSED tests/test_foo.py::test_bar\n"
        results = TestEvaluator._parse_test_results(
            output, ["tests/test_foo.py::test_bar"]
        )
        assert len(results) == 1
        assert results[0].passed is True
        assert results[0].test_name == "tests/test_foo.py::test_bar"

    def test_parse_failed_test(self):
        """测试解析 FAILED 测试。"""
        from evaluation.swe_bench.evaluator import TestEvaluator

        output = "FAILED tests/test_foo.py::test_baz - AssertionError: assert 1 == 2\n"
        results = TestEvaluator._parse_test_results(
            output, ["tests/test_foo.py::test_baz"]
        )
        assert len(results) == 1
        assert results[0].passed is False

    def test_parse_error_test(self):
        """测试解析 ERROR 测试。"""
        from evaluation.swe_bench.evaluator import TestEvaluator

        output = "ERROR tests/test_foo.py::test_qux\n"
        results = TestEvaluator._parse_test_results(
            output, ["tests/test_foo.py::test_qux"]
        )
        assert len(results) == 1
        assert results[0].passed is False

    def test_parse_mixed_results(self):
        """测试混合解析 PASSED/FAILED/ERROR。"""
        from evaluation.swe_bench.evaluator import TestEvaluator

        output = """
============================= test session starts ==============================
collected 3 items

tests/test_foo.py::test_bar PASSED [ 33%]
tests/test_foo.py::test_baz FAILED [ 66%]
tests/test_foo.py::test_qux ERROR [100%]

=========================== short test summary info ============================
PASSED tests/test_foo.py::test_bar
FAILED tests/test_foo.py::test_baz - ValueError: bad value
ERROR tests/test_foo.py::test_qux
"""
        test_names = [
            "tests/test_foo.py::test_bar",
            "tests/test_foo.py::test_baz",
            "tests/test_foo.py::test_qux",
        ]
        results = TestEvaluator._parse_test_results(output, test_names)

        assert len(results) == 3
        assert results[0].passed is True   # test_bar
        assert results[1].passed is False  # test_baz
        assert results[2].passed is False  # test_qux

    def test_parse_test_not_found(self):
        """测试输出中找不到测试时标记为失败。"""
        from evaluation.swe_bench.evaluator import TestEvaluator

        output = "No tests collected\n"
        results = TestEvaluator._parse_test_results(
            output, ["tests/test_foo.py::test_missing"]
        )
        assert len(results) == 1
        assert results[0].passed is False
        assert "not found" in results[0].output.lower()

    def test_parse_empty_test_list(self):
        """测试空测试列表返回空结果。"""
        from evaluation.swe_bench.evaluator import TestEvaluator

        results = TestEvaluator._parse_test_results("output", [])
        assert results == []

    def test_parse_failed_test_with_error_message(self):
        """测试解析失败测试时提取错误信息。"""
        from evaluation.swe_bench.evaluator import TestEvaluator

        output = "FAILED tests/test_foo.py::test_baz - ValueError: bad value\n"
        results = TestEvaluator._parse_test_results(
            output, ["tests/test_foo.py::test_baz"]
        )
        assert results[0].passed is False
        assert len(results[0].output) > 0  # Should have error output


# ==================== SWEBenchRunner Tests ====================


class TestRunnerPrompt:
    """测试 SWEBenchRunner 的 prompt 构造。"""

    def test_prompt_contains_workspace(self):
        """测试 prompt 包含工作区路径。"""
        from evaluation.swe_bench.runner import SWEBenchRunner

        inst = SWEBenchInstance(
            repo="pallets/flask",
            instance_id="pallets__flask-5014",
            base_commit="abc",
            problem_statement="Fix the bug",
            patch="patch",
            test_patch="test_patch",
            fail_to_pass=["test_a"],
            pass_to_pass=["test_b"],
            difficulty="<15 min fix",
            version="2.3",
        )
        workspace = Path("/fake/workspace")
        prompt = SWEBenchRunner._build_prompt(inst, workspace)

        assert str(workspace) in prompt

    def test_prompt_contains_repo_and_version(self):
        """测试 prompt 包含仓库名和版本。"""
        from evaluation.swe_bench.runner import SWEBenchRunner

        inst = SWEBenchInstance(
            repo="psf/requests",
            instance_id="psf__requests-1234",
            base_commit="abc",
            problem_statement="Fix timeout",
            patch="patch",
            test_patch="test_patch",
            fail_to_pass=["test_a"],
            pass_to_pass=["test_b"],
            difficulty="<15 min fix",
            version="2.28",
        )
        prompt = SWEBenchRunner._build_prompt(inst, Path("/workspace"))

        assert "psf/requests" in prompt
        assert "2.28" in prompt

    def test_prompt_contains_problem_statement(self):
        """测试 prompt 包含问题描述。"""
        from evaluation.swe_bench.runner import SWEBenchRunner

        problem = "When calling Blueprint with empty name, it should raise ValueError"
        inst = SWEBenchInstance(
            repo="pallets/flask",
            instance_id="pallets__flask-5014",
            base_commit="abc",
            problem_statement=problem,
            patch="patch",
            test_patch="test_patch",
            fail_to_pass=["test_a"],
            pass_to_pass=["test_b"],
            difficulty="<15 min fix",
            version="2.3",
        )
        prompt = SWEBenchRunner._build_prompt(inst, Path("/workspace"))

        assert problem in prompt

    def test_prompt_contains_instructions(self):
        """测试 prompt 包含操作指令。"""
        from evaluation.swe_bench.runner import SWEBenchRunner

        inst = SWEBenchInstance(
            repo="pallets/flask",
            instance_id="pallets__flask-5014",
            base_commit="abc",
            problem_statement="Fix the bug",
            patch="patch",
            test_patch="test_patch",
            fail_to_pass=["test_a"],
            pass_to_pass=["test_b"],
            difficulty="<15 min fix",
            version="2.3",
        )
        prompt = SWEBenchRunner._build_prompt(inst, Path("/workspace"))

        assert "Instructions:" in prompt
        assert "Do not modify any test files" in prompt


class TestRunnerPersistence:
    """测试 SWEBenchRunner 的结果持久化。"""

    def test_persist_and_load_results(self, tmp_path):
        """测试结果持久化和加载。"""
        from evaluation.swe_bench.runner import SWEBenchRunner

        # Create a runner with mocked dependencies.
        bridge = MagicMock()
        env = MagicMock()
        evaluator = MagicMock()
        runner = SWEBenchRunner(
            agent_bridge=bridge,
            env_manager=env,
            test_evaluator=evaluator,
            results_dir=tmp_path / "results",
        )

        # Create some results.
        results = [
            SWEBenchResult(
                instance_id="test-1",
                resolved=True,
                fail_to_pass_results=[SWEBenchTestResult("test_a", True)],
                pass_to_pass_results=[SWEBenchTestResult("test_b", True)],
                agent_patch="diff",
                elapsed_ms=1000.0,
            ),
            SWEBenchResult(
                instance_id="test-2",
                resolved=False,
                fail_to_pass_results=[SWEBenchTestResult("test_c", False)],
                pass_to_pass_results=[],
                error="Some error",
            ),
        ]

        # Persist.
        runner._persist_incremental(results, "verify")

        # Load back.
        loaded = runner._load_existing_results("verify")
        assert len(loaded) == 2
        assert loaded[0].instance_id == "test-1"
        assert loaded[0].resolved is True
        assert loaded[1].instance_id == "test-2"
        assert loaded[1].resolved is False
        assert loaded[1].error == "Some error"

    def test_load_nonexistent_results(self, tmp_path):
        """测试加载不存在的结果文件返回空列表。"""
        from evaluation.swe_bench.runner import SWEBenchRunner

        bridge = MagicMock()
        env = MagicMock()
        evaluator = MagicMock()
        runner = SWEBenchRunner(
            agent_bridge=bridge,
            env_manager=env,
            test_evaluator=evaluator,
            results_dir=tmp_path / "results",
        )

        loaded = runner._load_existing_results("verify")
        assert loaded == []

    def test_aggregate_results(self):
        """测试结果聚合统计。"""
        from evaluation.swe_bench.runner import SWEBenchRunner

        results = [
            SWEBenchResult(instance_id="t1", resolved=True),
            SWEBenchResult(instance_id="t2", resolved=True),
            SWEBenchResult(instance_id="t3", resolved=False),
        ]
        suite = SWEBenchRunner._aggregate(results, "verify")

        assert suite.total == 3
        assert suite.resolved == 2
        assert suite.unresolved == 1
        assert suite.resolve_rate == pytest.approx(2 / 3)

    def test_aggregate_empty_results(self):
        """测试空结果列表的聚合。"""
        from evaluation.swe_bench.runner import SWEBenchRunner

        suite = SWEBenchRunner._aggregate([], "verify")
        assert suite.total == 0
        assert suite.resolved == 0
        assert suite.resolve_rate == 0.0


# ==================== RepoEnvironment Tests ====================


class TestRepoEnvironmentConfig:
    """测试 RepoEnvironment 配置。"""

    def test_default_config(self):
        """测试默认配置值。"""
        from evaluation.swe_bench.environment import (
            BASE_DIR,
            GIT_PROXY,
            REPOS_DIR,
            WORKSPACES_DIR,
            RepoEnvironment,
        )

        env = RepoEnvironment()
        assert env._base_dir == BASE_DIR
        assert env._repos_dir == REPOS_DIR
        assert env._workspaces_dir == WORKSPACES_DIR
        assert env._git_proxy == GIT_PROXY

    def test_custom_config(self, tmp_path):
        """测试自定义配置。"""
        from evaluation.swe_bench.environment import RepoEnvironment

        custom_base = tmp_path / "custom_swe_bench"
        env = RepoEnvironment(
            base_dir=custom_base,
            git_proxy="http://custom-proxy:8080",
        )
        assert env._base_dir == custom_base
        assert env._repos_dir == custom_base / "repos"
        assert env._workspaces_dir == custom_base / "workspaces"
        assert env._git_proxy == "http://custom-proxy:8080"

    def test_directories_created(self, tmp_path):
        """测试初始化时创建目录。"""
        from evaluation.swe_bench.environment import RepoEnvironment

        custom_base = tmp_path / "swe_test"
        env = RepoEnvironment(base_dir=custom_base)
        assert (custom_base / "repos").exists()
        assert (custom_base / "workspaces").exists()

    def test_repo_constraints_mapping(self):
        """测试仓库约束映射包含已知仓库。"""
        from evaluation.swe_bench.environment import REPO_CONSTRAINTS

        assert "pallets/flask" in REPO_CONSTRAINTS
        assert "werkzeug<3" in REPO_CONSTRAINTS["pallets/flask"]


# ==================== SWEBenchResult Tests ====================


class TestSWEBenchResult:
    """测试 SWEBenchResult 序列化。"""

    def test_to_dict_serialization(self):
        """测试 to_dict 正确序列化。"""
        result = SWEBenchResult(
            instance_id="test-1",
            resolved=True,
            fail_to_pass_results=[
                SWEBenchTestResult("test_a", True, ""),
                SWEBenchTestResult("test_b", False, "Error msg"),
            ],
            pass_to_pass_results=[],
            agent_patch="diff --git",
            elapsed_ms=5000.0,
        )
        d = result.to_dict()

        assert d["instance_id"] == "test-1"
        assert d["resolved"] is True
        assert len(d["fail_to_pass_results"]) == 2
        assert d["fail_to_pass_results"][0]["test_name"] == "test_a"
        assert d["fail_to_pass_results"][0]["passed"] is True
        assert d["fail_to_pass_results"][1]["passed"] is False
        assert d["agent_patch"] == "diff --git"
        assert d["elapsed_ms"] == 5000.0
        assert d["error"] is None

    def test_from_dict_deserialization(self):
        """测试 from_dict 正确反序列化。"""
        data = {
            "instance_id": "test-2",
            "resolved": False,
            "fail_to_pass_results": [
                {"test_name": "test_c", "passed": False, "output": "fail"}
            ],
            "pass_to_pass_results": [
                {"test_name": "test_d", "passed": True, "output": ""}
            ],
            "agent_patch": "",
            "agent_output": "agent text",
            "tool_trace": [{"type": "tool_call", "tool_name": "bash"}],
            "elapsed_ms": 3000.0,
            "error": "timeout",
        }
        result = SWEBenchResult.from_dict(data)

        assert result.instance_id == "test-2"
        assert result.resolved is False
        assert len(result.fail_to_pass_results) == 1
        assert result.fail_to_pass_results[0].test_name == "test_c"
        assert result.fail_to_pass_results[0].passed is False
        assert len(result.pass_to_pass_results) == 1
        assert result.pass_to_pass_results[0].passed is True
        assert result.error == "timeout"
        assert result.tool_trace == [{"type": "tool_call", "tool_name": "bash"}]

    def test_roundtrip_serialization(self):
        """测试 to_dict/from_dict 往返一致性。"""
        original = SWEBenchResult(
            instance_id="roundtrip-test",
            resolved=True,
            fail_to_pass_results=[SWEBenchTestResult("test_x", True, "ok")],
            pass_to_pass_results=[SWEBenchTestResult("test_y", True, "")],
            agent_patch="patch",
            agent_output="output",
            tool_trace=[{"tool": "bash"}],
            elapsed_ms=1234.5,
            error=None,
        )
        d = original.to_dict()
        restored = SWEBenchResult.from_dict(d)

        assert restored.instance_id == original.instance_id
        assert restored.resolved == original.resolved
        assert len(restored.fail_to_pass_results) == len(original.fail_to_pass_results)
        assert restored.fail_to_pass_results[0].test_name == "test_x"
        assert restored.elapsed_ms == original.elapsed_ms


# ==================== SWEBenchSuiteResult Tests ====================


class TestSWEBenchSuiteResult:
    """测试 SWEBenchSuiteResult 聚合结果。"""

    def test_to_dict_serialization(self):
        """测试聚合结果序列化。"""
        suite = SWEBenchSuiteResult(
            total=10,
            resolved=7,
            unresolved=3,
            resolve_rate=0.7,
            results=[
                SWEBenchResult(instance_id="t1", resolved=True),
            ],
            timestamp="2024-01-01T00:00:00",
        )
        d = suite.to_dict()

        assert d["total"] == 10
        assert d["resolved"] == 7
        assert d["unresolved"] == 3
        assert d["resolve_rate"] == 0.7
        assert len(d["results"]) == 1
        assert d["timestamp"] == "2024-01-01T00:00:00"

    def test_from_dict_deserialization(self):
        """测试聚合结果反序列化。"""
        data = {
            "total": 5,
            "resolved": 3,
            "unresolved": 2,
            "resolve_rate": 0.6,
            "results": [
                {
                    "instance_id": "t1",
                    "resolved": True,
                    "fail_to_pass_results": [],
                    "pass_to_pass_results": [],
                    "agent_patch": "",
                    "agent_output": "",
                    "tool_trace": [],
                    "elapsed_ms": 0.0,
                    "error": None,
                }
            ],
            "timestamp": "2024-06-01T12:00:00",
        }
        suite = SWEBenchSuiteResult.from_dict(data)

        assert suite.total == 5
        assert suite.resolved == 3
        assert suite.resolve_rate == 0.6
        assert len(suite.results) == 1
        assert suite.results[0].instance_id == "t1"
        assert suite.results[0].resolved is True


# ==================== TrajectoryAnalyzer Tests ====================


class TestTrajectoryAnalyzer:
    """测试 TrajectoryAnalyzer 轨迹分析。"""

    def test_analyze_empty_trace(self):
        """测试空轨迹返回默认指标。"""
        from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

        analyzer = TrajectoryAnalyzer()
        metrics = analyzer.analyze(tool_trace=[], elapsed_ms=5000.0)

        assert metrics.tool_calls_count == 0
        assert metrics.unique_tools == []
        assert metrics.elapsed_ms == 5000.0
        assert metrics.exploration_ratio == 0.0
        assert metrics.modification_ratio == 0.0

    def test_analyze_tool_counts(self):
        """测试工具调用计数。"""
        from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

        analyzer = TrajectoryAnalyzer()
        trace = [
            {"tool_name": "read", "args": {"path": "foo.py"}},
            {"tool_name": "read", "args": {"path": "bar.py"}},
            {"tool_name": "bash", "args": {"command": "ls"}},
            {"tool_name": "write", "args": {"path": "foo.py"}},
        ]
        metrics = analyzer.analyze(tool_trace=trace, elapsed_ms=60000.0)

        assert metrics.tool_calls_count == 4
        assert set(metrics.unique_tools) == {"read", "bash", "write"}
        assert metrics.tool_breakdown["read"] == 2
        assert metrics.tool_breakdown["bash"] == 1
        assert metrics.tool_breakdown["write"] == 1

    def test_analyze_exploration_ratio(self):
        """测试探索-修改比例计算。"""
        from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

        analyzer = TrajectoryAnalyzer()
        trace = [
            {"tool_name": "read", "args": {"path": "a.py"}},
            {"tool_name": "read", "args": {"path": "b.py"}},
            {"tool_name": "grep", "args": {"pattern": "foo"}},
            {"tool_name": "write", "args": {"path": "a.py"}},
        ]
        metrics = analyzer.analyze(tool_trace=trace)

        # 3 exploration calls (read, read, grep) out of 4 total
        assert metrics.exploration_ratio == pytest.approx(0.75)
        # 1 modification call (write) out of 4 total
        assert metrics.modification_ratio == pytest.approx(0.25)

    def test_analyze_file_tracking(self):
        """测试文件读取/修改追踪。"""
        from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

        analyzer = TrajectoryAnalyzer()
        trace = [
            {"tool_name": "read", "args": {"path": "src/main.py"}},
            {"tool_name": "read", "args": {"path": "src/utils.py"}},
            {"tool_name": "edit", "args": {"path": "src/main.py"}},
            {"tool_name": "write", "args": {"file_path": "src/new.py"}},
        ]
        metrics = analyzer.analyze(tool_trace=trace)

        assert "src/main.py" in metrics.files_read
        assert "src/utils.py" in metrics.files_read
        assert "src/main.py" in metrics.files_modified
        assert "src/new.py" in metrics.files_modified

    def test_parse_git_diff(self):
        """测试 git diff 解析。"""
        from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

        analyzer = TrajectoryAnalyzer()
        diff = """diff --git a/foo.py b/foo.py
index abc..def 100644
--- a/foo.py
+++ b/foo.py
@@ -1,3 +1,4 @@
 import os
+import sys
 def hello():
-    pass
+    return "hello"
"""
        added, removed, changed = analyzer._parse_git_diff(diff)

        assert added == 2  # +import sys, +return "hello"
        assert removed == 1  # -pass
        assert changed == 1  # 1 file

    def test_parse_git_diff_empty(self):
        """测试空 git diff 返回零。"""
        from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

        analyzer = TrajectoryAnalyzer()
        added, removed, changed = analyzer._parse_git_diff("")

        assert added == 0
        assert removed == 0
        assert changed == 0

    def test_analyze_with_git_diff(self):
        """测试带 git diff 的完整分析。"""
        from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

        analyzer = TrajectoryAnalyzer()
        trace = [
            {"tool_name": "read", "args": {"path": "foo.py"}},
            {"tool_name": "edit", "args": {"path": "foo.py"}},
        ]
        diff = """diff --git a/foo.py b/foo.py
--- a/foo.py
+++ b/foo.py
@@ -1,2 +1,3 @@
 line1
+line2
 line3
"""
        metrics = analyzer.analyze(tool_trace=trace, git_diff=diff)

        assert metrics.lines_added == 1
        assert metrics.lines_removed == 0
        assert metrics.files_changed == 1

    def test_analyze_tool_calls_per_minute(self):
        """测试每分钟工具调用数计算。"""
        from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

        analyzer = TrajectoryAnalyzer()
        trace = [
            {"tool_name": "read", "args": {}},
            {"tool_name": "read", "args": {}},
            {"tool_name": "bash", "args": {}},
        ]
        # 3 calls in 60000ms (1 minute) = 3 calls/minute
        metrics = analyzer.analyze(tool_trace=trace, elapsed_ms=60000.0)

        assert metrics.tool_calls_per_minute == pytest.approx(3.0)

    def test_analyze_thinking_steps(self):
        """测试推理步骤估算。"""
        from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

        analyzer = TrajectoryAnalyzer()
        output = """First, let me look at the code.
Next, I'll check the tests.
Then I'll fix the bug.
Finally, let me verify."""
        trace = [{"tool_name": "read", "args": {}}]
        metrics = analyzer.analyze(
            tool_trace=trace, agent_output=output
        )

        assert metrics.thinking_steps >= 3  # First, Next, Then, Finally
        assert metrics.reasoning_tokens > 0

    def test_metrics_to_dict(self):
        """测试 TrajectoryMetrics 序列化。"""
        from evaluation.swe_bench.trajectory_analyzer import TrajectoryMetrics

        metrics = TrajectoryMetrics(
            tool_calls_count=5,
            unique_tools=["read", "write"],
            elapsed_ms=10000.0,
            exploration_ratio=0.6,
            modification_ratio=0.4,
        )
        d = metrics.to_dict()

        assert d["tool_calls_count"] == 5
        assert d["unique_tools"] == ["read", "write"]
        assert d["elapsed_ms"] == 10000.0
        assert d["exploration_ratio"] == 0.6
        assert d["modification_ratio"] == 0.4


# ==================== Runner Trajectory Integration Tests ====================


class TestRunnerTrajectoryIntegration:
    """测试 SWEBenchRunner 的轨迹分析集成。"""

    def test_runner_accepts_trajectory_analyzer(self, tmp_path):
        """测试 Runner 接受 TrajectoryAnalyzer 参数。"""
        from evaluation.swe_bench.runner import SWEBenchRunner
        from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

        analyzer = TrajectoryAnalyzer()
        runner = SWEBenchRunner(
            agent_bridge=MagicMock(),
            env_manager=MagicMock(),
            test_evaluator=MagicMock(),
            results_dir=tmp_path,
            trajectory_analyzer=analyzer,
        )

        assert runner._trajectory_analyzer is analyzer

    def test_runner_accepts_hybrid_judge(self, tmp_path):
        """测试 Runner 接受 hybrid_judge 参数。"""
        from evaluation.swe_bench.runner import SWEBenchRunner

        mock_judge = MagicMock()
        runner = SWEBenchRunner(
            agent_bridge=MagicMock(),
            env_manager=MagicMock(),
            test_evaluator=MagicMock(),
            results_dir=tmp_path,
            hybrid_judge=mock_judge,
        )

        assert runner._hybrid_judge is mock_judge

    def test_runner_default_no_judge(self, tmp_path):
        """测试 Runner 默认不启用 HybridJudge。"""
        from evaluation.swe_bench.runner import SWEBenchRunner

        runner = SWEBenchRunner(
            agent_bridge=MagicMock(),
            env_manager=MagicMock(),
            test_evaluator=MagicMock(),
            results_dir=tmp_path,
        )

        assert runner._hybrid_judge is None
        assert runner._trajectory_analyzer is None

    @pytest.mark.asyncio
    async def test_run_single_with_trajectory(self, tmp_path):
        """测试 run_single 启用轨迹分析时填充 trajectory 字段。"""
        from evaluation.swe_bench.runner import SWEBenchRunner
        from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

        # Mock bridge result.
        bridge_result = MagicMock()
        bridge_result.error = None
        bridge_result.output = "Fixed the bug"
        bridge_result.tool_trace = [
            {"tool_name": "read", "args": {"path": "foo.py"}},
            {"tool_name": "read", "args": {"path": "bar.py"}},
            {"tool_name": "edit", "args": {"path": "foo.py"}},
        ]
        bridge_result.elapsed_ms = 30000.0

        # Mock evaluator result.
        eval_result = SWEBenchResult(
            instance_id="test-inst",
            resolved=True,
            agent_patch="",
        )

        bridge = AsyncMock()
        bridge.invoke = AsyncMock(return_value=bridge_result)

        env = AsyncMock()
        env.setup = AsyncMock(return_value=(tmp_path, "/fake/python"))
        env.cleanup = AsyncMock()

        evaluator = AsyncMock()
        evaluator.evaluate = AsyncMock(return_value=eval_result)

        runner = SWEBenchRunner(
            agent_bridge=bridge,
            env_manager=env,
            test_evaluator=evaluator,
            results_dir=tmp_path / "results",
            trajectory_analyzer=TrajectoryAnalyzer(),
        )

        inst = SWEBenchInstance(
            repo="test/repo",
            instance_id="test-inst",
            base_commit="abc",
            problem_statement="Fix bug",
            patch="patch",
            test_patch="test_patch",
            fail_to_pass=["test_a"],
            pass_to_pass=["test_b"],
            difficulty="<15 min fix",
            version="1.0",
        )

        result = await runner.run_single(inst, enable_trajectory=True)

        assert result.trajectory != {}
        assert result.trajectory["tool_calls_count"] == 3
        assert result.trajectory["exploration_ratio"] > 0
        assert result.elapsed_ms == 30000.0

    @pytest.mark.asyncio
    async def test_run_single_without_trajectory(self, tmp_path):
        """测试 run_single 禁用轨迹分析时 trajectory 为空。"""
        from evaluation.swe_bench.runner import SWEBenchRunner

        bridge_result = MagicMock()
        bridge_result.error = None
        bridge_result.output = "Done"
        bridge_result.tool_trace = [{"tool_name": "read", "args": {}}]
        bridge_result.elapsed_ms = 1000.0

        eval_result = SWEBenchResult(
            instance_id="test-inst", resolved=True
        )

        bridge = AsyncMock()
        bridge.invoke = AsyncMock(return_value=bridge_result)

        env = AsyncMock()
        env.setup = AsyncMock(return_value=(tmp_path, "/fake/python"))
        env.cleanup = AsyncMock()

        evaluator = AsyncMock()
        evaluator.evaluate = AsyncMock(return_value=eval_result)

        runner = SWEBenchRunner(
            agent_bridge=bridge,
            env_manager=env,
            test_evaluator=evaluator,
            results_dir=tmp_path / "results",
        )

        inst = SWEBenchInstance(
            repo="test/repo",
            instance_id="test-inst",
            base_commit="abc",
            problem_statement="Fix bug",
            patch="p",
            test_patch="tp",
            fail_to_pass=["test_a"],
            pass_to_pass=[],
            difficulty="<15 min fix",
            version="1.0",
        )

        result = await runner.run_single(inst, enable_trajectory=False)

        assert result.trajectory == {}


# ==================== LangSmith Adapter Tests ====================


class TestLangSmithAdapter:
    """测试 LangSmith 适配器。"""

    def test_instance_to_langsmith_example(self):
        """测试 SWEBenchInstance 转换为 LangSmith Example。"""
        from evaluation.swe_bench.langsmith_adapter import (
            instance_to_langsmith_example,
        )

        inst = SWEBenchInstance(
            repo="pallets/flask",
            instance_id="pallets__flask-5014",
            base_commit="abc",
            problem_statement="Fix empty name",
            patch="diff --git",
            test_patch="diff --git test",
            fail_to_pass=["test_empty"],
            pass_to_pass=["test_basic"],
            difficulty="<15 min fix",
            version="2.3",
        )
        example = instance_to_langsmith_example(inst)

        assert example["inputs"]["prompt"] == "Fix empty name"
        assert example["inputs"]["repo"] == "pallets/flask"
        assert example["outputs"]["reference_patch"] == "diff --git"
        assert example["outputs"]["fail_to_pass"] == ["test_empty"]
        assert example["metadata"]["instance_id"] == "pallets__flask-5014"
        assert example["metadata"]["difficulty"] == "<15 min fix"

    def test_result_to_langsmith_output(self):
        """测试 SWEBenchResult 转换为 LangSmith output。"""
        from evaluation.swe_bench.langsmith_adapter import (
            result_to_langsmith_output,
        )

        result = SWEBenchResult(
            instance_id="test-1",
            resolved=True,
            agent_output="Fixed",
            agent_patch="diff",
            tool_trace=[{"tool_name": "read"}],
            elapsed_ms=5000.0,
            fail_to_pass_results=[SWEBenchTestResult("t1", True)],
            pass_to_pass_results=[SWEBenchTestResult("t2", True)],
            trajectory={"tool_calls_count": 3},
            judge_scores={"correctness": 4.5},
        )
        output = result_to_langsmith_output(result)

        assert output["resolved"] is True
        assert output["agent_output"] == "Fixed"
        assert output["trajectory"]["tool_calls_count"] == 3
        assert output["judge_scores"]["correctness"] == 4.5
        assert len(output["fail_to_pass_results"]) == 1
        assert output["fail_to_pass_results"][0]["passed"] is True

    def test_result_to_langsmith_without_optional(self):
        """测试无可选字段时的 LangSmith 输出。"""
        from evaluation.swe_bench.langsmith_adapter import (
            result_to_langsmith_output,
        )

        result = SWEBenchResult(
            instance_id="test-2",
            resolved=False,
        )
        output = result_to_langsmith_output(result)

        assert output["resolved"] is False
        assert "trajectory" not in output
        assert "judge_scores" not in output
        assert "trajectory_match_score" not in output

    def test_results_to_json(self, tmp_path):
        """测试结果导出为 JSON。"""
        from evaluation.swe_bench.langsmith_adapter import results_to_json

        results = [
            SWEBenchResult(
                instance_id="j1",
                resolved=True,
                trajectory={"tool_calls_count": 5},
            ),
            SWEBenchResult(
                instance_id="j2",
                resolved=False,
                error="timeout",
            ),
        ]

        output_path = tmp_path / "export.json"
        results_to_json(results, output_path)

        assert output_path.exists()
        data = json.loads(output_path.read_text(encoding="utf-8"))
        assert len(data) == 2
        assert data[0]["instance_id"] == "j1"
        assert data[0]["trajectory"]["tool_calls_count"] == 5
        assert data[1]["error"] == "timeout"


# ==================== SWEBenchResult Trajectory Fields Tests ====================


class TestSWEBenchResultTrajectoryFields:
    """测试 SWEBenchResult 的轨迹评测字段。"""

    def test_trajectory_fields_default(self):
        """测试轨迹字段默认值。"""
        result = SWEBenchResult(instance_id="t1", resolved=True)

        assert result.trajectory == {}
        assert result.judge_scores == {}
        assert result.judge_reasoning == ""
        assert result.trajectory_match_score is None
        assert result.rule_check_results == []

    def test_trajectory_fields_serialization(self):
        """测试轨迹字段序列化。"""
        result = SWEBenchResult(
            instance_id="t1",
            resolved=True,
            trajectory={"tool_calls_count": 10, "exploration_ratio": 0.6},
            judge_scores={"correctness": 4.0, "minimal": 3.5},
            judge_reasoning="Good fix",
            trajectory_match_score=0.85,
            rule_check_results=[{"name": "has_patch", "passed": True}],
        )
        d = result.to_dict()

        assert d["trajectory"]["tool_calls_count"] == 10
        assert d["judge_scores"]["correctness"] == 4.0
        assert d["judge_reasoning"] == "Good fix"
        assert d["trajectory_match_score"] == 0.85
        assert d["rule_check_results"][0]["name"] == "has_patch"

    def test_trajectory_fields_roundtrip(self):
        """测试轨迹字段往返一致性。"""
        original = SWEBenchResult(
            instance_id="rt1",
            resolved=True,
            trajectory={"tool_calls_count": 7},
            judge_scores={"correctness": 5.0},
            judge_reasoning="Excellent",
            trajectory_match_score=0.9,
            rule_check_results=[{"name": "test", "passed": True, "details": "ok"}],
        )
        d = original.to_dict()
        restored = SWEBenchResult.from_dict(d)

        assert restored.trajectory == original.trajectory
        assert restored.judge_scores == original.judge_scores
        assert restored.judge_reasoning == original.judge_reasoning
        assert restored.trajectory_match_score == original.trajectory_match_score
        assert restored.rule_check_results == original.rule_check_results
