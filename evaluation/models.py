"""Evaluation domain data models for the external evaluation toolkit.

These types define the structure of evaluation tasks, rubric items,
rule checks, and result aggregation. They are consumed exclusively by
the ``evaluation`` package and must NOT be imported from
``mini_opencode`` (the production package knows nothing about them).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class RubricItem:
    """LLM-as-Judge 评分维度。"""

    name: str  # e.g. "correctness", "readability", "completeness"
    description: str  # 评判标准描述
    weight: float  # 权重 (所有权重之和=1.0)
    scale: int = 5  # 评分范围 1-scale

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "weight": self.weight,
            "scale": self.scale,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RubricItem":
        return cls(
            name=data["name"],
            description=data["description"],
            weight=data["weight"],
            scale=data.get("scale", 5),
        )


@dataclass
class RuleCheck:
    """规则硬校验项。"""

    name: str  # e.g. "file_exists", "syntax_valid"
    check_type: str  # file_exists | syntax_valid | test_pass | contains | not_contains | import_valid
    params: dict[str, Any] = field(default_factory=dict)
    critical: bool = False  # 关键规则失败时综合分直接归零

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "check_type": self.check_type,
            "params": self.params,
            "critical": self.critical,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RuleCheck":
        return cls(
            name=data["name"],
            check_type=data["check_type"],
            params=data.get("params", {}),
            critical=data.get("critical", False),
        )


@dataclass
class EvalResult:
    """单个评测任务的语义评测结果。"""

    task_name: str
    category: str  # code_gen | code_modify | bug_fix | qa
    llm_scores: dict[str, float]  # 各维度 LLM 评分
    rule_results: dict[str, bool]  # 各规则校验结果
    composite_score: float  # 综合分 (0-1)
    llm_reasoning: str  # LLM 评判理由
    elapsed_ms: float
    tool_trace: list[dict[str, Any]]  # Agent 执行过程中的工具调用轨迹
    judge_token_count: int = 0  # Judge LLM 消耗 token 数
    judge_cost_usd: float = 0.0  # Judge LLM 调用成本

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EvalResult":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class EvalSuiteResult:
    """评测套件的汇总结果。"""

    dataset_name: str
    total_tasks: int
    passed: int  # composite_score >= 0.6
    failed: int
    pass_rate: float
    avg_composite_score: float
    avg_elapsed_ms: float
    total_judge_tokens: int
    total_judge_cost_usd: float
    results: list[EvalResult]
    timestamp: datetime

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset_name": self.dataset_name,
            "total_tasks": self.total_tasks,
            "passed": self.passed,
            "failed": self.failed,
            "pass_rate": self.pass_rate,
            "avg_composite_score": self.avg_composite_score,
            "avg_elapsed_ms": self.avg_elapsed_ms,
            "total_judge_tokens": self.total_judge_tokens,
            "total_judge_cost_usd": self.total_judge_cost_usd,
            "results": [r.to_dict() for r in self.results],
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class TaskDefinition:
    """Define a reproducible evaluation task."""

    name: str
    description: str
    setup_commands: list[str] = field(default_factory=list)
    prompt: str = ""
    expected_file: str | None = None
    expected_content_patterns: list[str] = field(default_factory=list)
    test_commands: list[str] = field(default_factory=list)
    success_criteria: dict[str, Any] = field(default_factory=dict)
    max_iterations: int = 10
    timeout_seconds: int = 300
    tags: list[str] = field(default_factory=list)

    # --- 语义评测扩展字段 ---
    category: str = ""  # code_gen | code_modify | bug_fix | qa
    difficulty: str = "medium"  # easy | medium | hard
    context: dict[str, Any] = field(default_factory=dict)  # 项目上下文
    reference: str | None = None  # 参考输出(可选)
    rubric: list[RubricItem] = field(default_factory=list)
    rule_checks: list[RuleCheck] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "setup_commands": self.setup_commands,
            "prompt": self.prompt,
            "expected_file": self.expected_file,
            "expected_content_patterns": self.expected_content_patterns,
            "test_commands": self.test_commands,
            "success_criteria": self.success_criteria,
            "max_iterations": self.max_iterations,
            "timeout_seconds": self.timeout_seconds,
            "tags": self.tags,
            "category": self.category,
            "difficulty": self.difficulty,
            "context": self.context,
            "reference": self.reference,
            "rubric": [r.to_dict() for r in self.rubric],
            "rule_checks": [r.to_dict() for r in self.rule_checks],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskDefinition":
        return cls(
            name=data.get("name", ""),
            description=data.get("description", ""),
            setup_commands=data.get("setup_commands", []),
            prompt=data.get("prompt", ""),
            expected_file=data.get("expected_file"),
            expected_content_patterns=data.get("expected_content_patterns", []),
            test_commands=data.get("test_commands", []),
            success_criteria=data.get("success_criteria", {}),
            max_iterations=data.get("max_iterations", 10),
            timeout_seconds=data.get("timeout_seconds", 300),
            tags=data.get("tags", []),
            category=data.get("category", ""),
            difficulty=data.get("difficulty", "medium"),
            context=data.get("context", {}),
            reference=data.get("reference"),
            rubric=[
                RubricItem.from_dict(r)
                for r in data.get("rubric", [])
            ],
            rule_checks=[
                RuleCheck.from_dict(r)
                for r in data.get("rule_checks", [])
            ],
        )


@dataclass
class TaskResult:
    """Result of running a single evaluation task."""

    task_name: str
    success: bool
    score: float = 0.0
    elapsed_ms: float = 0.0
    tool_calls_count: int = 0
    iterations: int = 0
    error_analyses: list[dict[str, Any]] = field(default_factory=list)
    output_summary: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_name": self.task_name,
            "success": self.success,
            "score": self.score,
            "elapsed_ms": self.elapsed_ms,
            "tool_calls_count": self.tool_calls_count,
            "iterations": self.iterations,
            "error_analyses": self.error_analyses,
            "output_summary": self.output_summary,
            "details": self.details,
        }


@dataclass
class ABTestResult:
    """Result of comparing two configurations on the same task."""

    task_name: str
    config_a_name: str
    config_b_name: str
    result_a: TaskResult
    result_b: TaskResult
    winner: str = ""  # "a", "b", or "tie"
    score_delta: float = 0.0
    analysis: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_name": self.task_name,
            "config_a_name": self.config_a_name,
            "config_b_name": self.config_b_name,
            "result_a": self.result_a.to_dict(),
            "result_b": self.result_b.to_dict(),
            "winner": self.winner,
            "score_delta": self.score_delta,
            "analysis": self.analysis,
        }
