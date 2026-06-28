"""Data models for OctoCodingBench evaluation.

OctoCodingBench evaluates coding agents on process compliance — whether the
agent follows system prompt constraints, tool usage policies, project-level
conventions, and task-specific requirements. Each task has a detailed
checklist of checks that are evaluated by an LLM Judge.

Reference: https://github.com/MiniMax-AI/OctoCodingBench
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ChecklistCheck:
    """A single check item within a checklist category.

    Attributes:
        check_id: Unique identifier for this check.
        description: What to verify.
        check_type: One of ``compliance``, ``understanding``,
            ``implementation``, ``modification``, ``testing``.
    """

    check_id: str
    description: str
    check_type: str


@dataclass
class ChecklistCategory:
    """A checklist category (e.g., SP, User query, Agents.md, Tool schema).

    Attributes:
        name: Category name (e.g., ``"SP"`` for System Prompt).
        description: Category-level description.
        checks: List of individual checks within this category.
    """

    name: str
    description: str
    checks: list[ChecklistCheck] = field(default_factory=list)


@dataclass
class OctoCodingBenchTask:
    """A single OctoCodingBench task.

    Attributes:
        instance_id: Unique task identifier.
        user_query: List of user query strings.
        system_prompt: Optional system prompt for the agent.
        category: Task category (e.g., ``"Claude.md"``).
        image: Docker image name for the workspace.
        workspace_abs_path: Absolute path to workspace inside the container.
        scaffold: Agent scaffold info (name, version).
        checklist: Dict mapping category name to :class:`ChecklistCategory`.
    """

    instance_id: str
    user_query: list[str]
    system_prompt: str = ""
    category: str = ""
    image: str = ""
    workspace_abs_path: str = ""
    scaffold: dict[str, str] = field(default_factory=dict)
    checklist: dict[str, ChecklistCategory] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "instance_id": self.instance_id,
            "user_query": self.user_query,
            "system_prompt": self.system_prompt,
            "category": self.category,
            "image": self.image,
            "workspace_abs_path": self.workspace_abs_path,
            "scaffold": self.scaffold,
            "checklist": {
                k: {
                    "name": v.name,
                    "description": v.description,
                    "checks": [asdict(c) for c in v.checks],
                }
                for k, v in self.checklist.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "OctoCodingBenchTask":
        """Build from a raw JSONL dict."""
        checklist: dict[str, ChecklistCategory] = {}
        raw_checklist = data.get("checklist", {})
        for cat_name, cat_data in raw_checklist.items():
            if not isinstance(cat_data, dict):
                continue
            checks = [
                ChecklistCheck(
                    check_id=c.get("check_id", ""),
                    description=c.get("description", ""),
                    check_type=c.get("check_type", "compliance"),
                )
                for c in cat_data.get("checks", [])
            ]
            checklist[cat_name] = ChecklistCategory(
                name=cat_name,
                description=cat_data.get("description", ""),
                checks=checks,
            )

        return cls(
            instance_id=data.get("instance_id", ""),
            user_query=data.get("user_query", []),
            system_prompt=data.get("system_prompt", ""),
            category=data.get("category", ""),
            image=data.get("image", ""),
            workspace_abs_path=data.get("workspace_abs_path", ""),
            scaffold=data.get("scaffold", {}),
            checklist=checklist,
        )

    def total_checks(self) -> int:
        """Return total number of checks across all categories."""
        return sum(len(cat.checks) for cat in self.checklist.values())


@dataclass
class CheckResult:
    """Result of evaluating a single checklist check.

    Attributes:
        check_id: The check identifier.
        passed: Whether the check passed.
        score: Score (0.0 or 1.0).
        reasoning: LLM Judge's reasoning.
    """

    check_id: str
    passed: bool
    score: float = 0.0
    reasoning: str = ""


@dataclass
class OctoCodingBenchResult:
    """Evaluation result for a single OctoCodingBench task.

    Attributes:
        instance_id: Task identifier.
        pass_rate: Fraction of checks that passed (0.0–1.0).
        total_checks: Number of checks evaluated.
        passed_checks: Number of checks that passed.
        check_results: Per-check results.
        agent_output: Agent's text output.
        tool_trace: Tool call trace.
        elapsed_ms: Wall-clock time in milliseconds.
        error: Error message if evaluation failed.
        trajectory: Trajectory analysis metrics.
    """

    instance_id: str
    pass_rate: float = 0.0
    total_checks: int = 0
    passed_checks: int = 0
    check_results: list[CheckResult] = field(default_factory=list)
    agent_output: str = ""
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    elapsed_ms: float = 0.0
    error: str | None = None
    trajectory: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "instance_id": self.instance_id,
            "pass_rate": self.pass_rate,
            "total_checks": self.total_checks,
            "passed_checks": self.passed_checks,
            "check_results": [asdict(r) for r in self.check_results],
            "agent_output": self.agent_output,
            "tool_trace": self.tool_trace,
            "elapsed_ms": self.elapsed_ms,
            "error": self.error,
            "trajectory": self.trajectory,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "OctoCodingBenchResult":
        return cls(
            instance_id=data["instance_id"],
            pass_rate=data.get("pass_rate", 0.0),
            total_checks=data.get("total_checks", 0),
            passed_checks=data.get("passed_checks", 0),
            check_results=[
                CheckResult(**r) for r in data.get("check_results", [])
            ],
            agent_output=data.get("agent_output", ""),
            tool_trace=data.get("tool_trace", []),
            elapsed_ms=data.get("elapsed_ms", 0.0),
            error=data.get("error"),
            trajectory=data.get("trajectory", {}),
        )


@dataclass
class OctoCodingBenchSuiteResult:
    """Aggregated results for an OctoCodingBench evaluation run.

    Attributes:
        total: Total number of tasks evaluated.
        completed: Tasks completed without error.
        failed: Tasks that errored.
        avg_pass_rate: Average pass rate across all tasks.
        results: Per-task results.
        timestamp: ISO timestamp.
    """

    total: int
    completed: int
    failed: int
    avg_pass_rate: float
    results: list[OctoCodingBenchResult] = field(default_factory=list)
    timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        from datetime import datetime

        return {
            "total": self.total,
            "completed": self.completed,
            "failed": self.failed,
            "avg_pass_rate": self.avg_pass_rate,
            "results": [r.to_dict() for r in self.results],
            "timestamp": self.timestamp or datetime.now().isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "OctoCodingBenchSuiteResult":
        return cls(
            total=data["total"],
            completed=data["completed"],
            failed=data["failed"],
            avg_pass_rate=data["avg_pass_rate"],
            results=[
                OctoCodingBenchResult.from_dict(r) for r in data.get("results", [])
            ],
            timestamp=data.get("timestamp", ""),
        )
