"""Base judge protocol and shared result types for evaluation judges."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from evaluation.models import TaskDefinition


@dataclass
class RuleCheckResult:
    """单个规则校验的结果。

    Attributes:
        name: 规则名称
        passed: 是否通过
        detail: 详细说明
    """

    name: str
    passed: bool
    detail: str


@runtime_checkable
class BaseJudge(Protocol):
    """评判器协议 — 所有评判器必须实现此接口。"""

    async def judge(
        self,
        task: TaskDefinition,
        agent_output: str,
        tool_trace: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """执行评判并返回结构化结果。

        Args:
            task: 评测任务定义
            agent_output: Agent 生成的完整文本输出
            tool_trace: Agent 执行过程中的工具调用轨迹

        Returns:
            包含评分信息的字典（具体字段由各实现定义）
        """
        ...  # pragma: no cover
