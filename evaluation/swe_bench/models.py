"""Data models for SWE-bench evaluation.

These types define the structure of SWE-bench instances, test results,
and aggregated suite results. They are consumed exclusively by the
``evaluation.swe_bench`` package.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class SWEBenchInstance:
    """A single SWE-bench Verified instance.

    Attributes:
        repo: GitHub repository in ``owner/name`` format (e.g. ``"psf/requests"``).
        instance_id: Unique identifier (e.g. ``"psf__requests-1234"``).
        base_commit: The git commit SHA to checkout before the agent starts.
        problem_statement: The GitHub issue text given to the agent as input.
        patch: The gold (reference) patch in unified diff format.
        test_patch: The test-only patch (adds/modifies test files) in unified diff.
        fail_to_pass: Test IDs that should transition from fail→pass after fix.
        pass_to_pass: Test IDs that should remain passing after fix (regression).
        difficulty: Human-annotated difficulty (e.g. ``"<15 min fix"``).
        version: Version label of the repo at ``base_commit``.
        environment_setup_commit: Commit for environment setup (optional).
        hints_text: Optional hints text (usually empty in Verified).
        created_at: ISO timestamp of the original issue/PR.
    """

    repo: str
    instance_id: str
    base_commit: str
    problem_statement: str
    patch: str
    test_patch: str
    fail_to_pass: list[str]
    pass_to_pass: list[str]
    difficulty: str
    version: str
    environment_setup_commit: str = ""
    hints_text: str = ""
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SWEBenchInstance":
        """Build from a raw parquet row dict.

        ``FAIL_TO_PASS`` and ``PASS_TO_PASS`` are JSON-encoded strings
        in the parquet and need to be parsed. Both uppercase (parquet)
        and lowercase (to_dict) key names are accepted.
        """
        # Accept both uppercase (parquet) and lowercase (to_dict) keys.
        fail_to_pass = data.get("FAIL_TO_PASS", data.get("fail_to_pass", "[]"))
        if isinstance(fail_to_pass, str):
            fail_to_pass = json.loads(fail_to_pass)
        pass_to_pass = data.get("PASS_TO_PASS", data.get("pass_to_pass", "[]"))
        if isinstance(pass_to_pass, str):
            pass_to_pass = json.loads(pass_to_pass)

        return cls(
            repo=data["repo"],
            instance_id=data["instance_id"],
            base_commit=data["base_commit"],
            problem_statement=data["problem_statement"],
            patch=data["patch"],
            test_patch=data["test_patch"],
            fail_to_pass=list(fail_to_pass),
            pass_to_pass=list(pass_to_pass),
            difficulty=data.get("difficulty", ""),
            version=data.get("version", ""),
            environment_setup_commit=data.get("environment_setup_commit", ""),
            hints_text=data.get("hints_text", ""),
            created_at=data.get("created_at", ""),
        )


@dataclass
class SWEBenchTestResult:
    """Result of a single test case within a SWE-bench evaluation.

    Attributes:
        test_name: The pytest node ID (e.g. ``"tests/test_utils.py::test_foo"``).
        passed: Whether the test passed.
        output: Truncated pytest output for this test (error message on failure).
    """

    test_name: str
    passed: bool
    output: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SWEBenchResult:
    """Evaluation result for a single SWE-bench instance.

    Attributes:
        instance_id: The SWE-bench instance identifier.
        resolved: True iff all FAIL_TO_PASS tests pass AND all PASS_TO_PASS tests pass.
        fail_to_pass_results: Per-test results for FAIL_TO_PASS tests.
        pass_to_pass_results: Per-test results for PASS_TO_PASS tests.
        agent_patch: The git diff produced by the agent (may be empty).
        agent_output: The agent's text output.
        tool_trace: The agent's tool call trace.
        elapsed_ms: Total wall-clock time in milliseconds.
        error: Error message if the evaluation itself failed (not a test failure).
    """

    instance_id: str
    resolved: bool
    fail_to_pass_results: list[SWEBenchTestResult] = field(default_factory=list)
    pass_to_pass_results: list[SWEBenchTestResult] = field(default_factory=list)
    agent_patch: str = ""
    agent_output: str = ""
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    elapsed_ms: float = 0.0
    error: str | None = None
    # Trajectory evaluation results
    trajectory: dict[str, Any] = field(default_factory=dict)
    judge_scores: dict[str, float] = field(default_factory=dict)
    judge_reasoning: str = ""
    trajectory_match_score: float | None = None
    rule_check_results: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "instance_id": self.instance_id,
            "resolved": self.resolved,
            "fail_to_pass_results": [r.to_dict() for r in self.fail_to_pass_results],
            "pass_to_pass_results": [r.to_dict() for r in self.pass_to_pass_results],
            "agent_patch": self.agent_patch,
            "agent_output": self.agent_output,
            "tool_trace": self.tool_trace,
            "elapsed_ms": self.elapsed_ms,
            "error": self.error,
            "trajectory": self.trajectory,
            "judge_scores": self.judge_scores,
            "judge_reasoning": self.judge_reasoning,
            "trajectory_match_score": self.trajectory_match_score,
            "rule_check_results": self.rule_check_results,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SWEBenchResult":
        return cls(
            instance_id=data["instance_id"],
            resolved=data["resolved"],
            fail_to_pass_results=[
                SWEBenchTestResult(**r) for r in data.get("fail_to_pass_results", [])
            ],
            pass_to_pass_results=[
                SWEBenchTestResult(**r) for r in data.get("pass_to_pass_results", [])
            ],
            agent_patch=data.get("agent_patch", ""),
            agent_output=data.get("agent_output", ""),
            tool_trace=data.get("tool_trace", []),
            elapsed_ms=data.get("elapsed_ms", 0.0),
            error=data.get("error"),
            trajectory=data.get("trajectory", {}),
            judge_scores=data.get("judge_scores", {}),
            judge_reasoning=data.get("judge_reasoning", ""),
            trajectory_match_score=data.get("trajectory_match_score"),
            rule_check_results=data.get("rule_check_results", []),
        )


@dataclass
class SWEBenchSuiteResult:
    """Aggregated results for a SWE-bench evaluation run.

    Attributes:
        total: Total number of instances evaluated.
        resolved: Number of instances resolved (all tests pass).
        unresolved: Number of instances not resolved.
        resolve_rate: Fraction of resolved instances (0.0–1.0).
        results: List of per-instance results.
        timestamp: ISO timestamp of the aggregation.
    """

    total: int
    resolved: int
    unresolved: int
    resolve_rate: float
    results: list[SWEBenchResult] = field(default_factory=list)
    timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "resolved": self.resolved,
            "unresolved": self.unresolved,
            "resolve_rate": self.resolve_rate,
            "results": [r.to_dict() for r in self.results],
            "timestamp": self.timestamp or datetime.now().isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SWEBenchSuiteResult":
        return cls(
            total=data["total"],
            resolved=data["resolved"],
            unresolved=data["unresolved"],
            resolve_rate=data["resolve_rate"],
            results=[SWEBenchResult.from_dict(r) for r in data.get("results", [])],
            timestamp=data.get("timestamp", ""),
        )
