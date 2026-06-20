"""Hybrid judge — combines RuleJudge + LLMJudge with weighted scoring.

综合分计算公式:
    composite_score = rule_weight * rule_score + llm_weight * llm_score

    rule_score  = passed_rules / total_rules  (规则通过率)
    llm_score   = sum(score_i * weight_i) / max_scale  (归一化到 0-1)

特殊规则: 任一 critical rule 失败 → composite_score 直接归零
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

import structlog

from evaluation.models import TaskDefinition
from evaluation.judges.base_judge import RuleCheckResult
from evaluation.judges.llm_judge import LLMJudge, LLMJudgeResult
from evaluation.judges.rule_judge import RuleJudge

logger = structlog.get_logger(__name__)


@dataclass
class HybridJudgeResult:
    """混合评判器的完整结果。"""

    rule_results: list[RuleCheckResult]
    llm_scores: dict[str, float]
    llm_reasoning: str
    composite_score: float
    judge_token_count: int = 0
    judge_cost_usd: float = 0.0
    rule_score: float = 0.0
    llm_score_normalized: float = 0.0
    critical_failed: bool = False


class HybridJudge:
    """混合评判器: 组合 RuleJudge + LLMJudge。

    并行执行规则校验和 LLM 评判，然后按权重合成综合分。
    """

    def __init__(
        self,
        rule_judge: RuleJudge,
        llm_judge: LLMJudge,
        rule_weight: float = 0.4,
        llm_weight: float = 0.6,
    ) -> None:
        """初始化混合评判器。

        Args:
            rule_judge: 规则评判器实例
            llm_judge: LLM 评判器实例
            rule_weight: 规则得分权重（默认 0.4）
            llm_weight: LLM 得分权重（默认 0.6）
        """
        self._rule_judge = rule_judge
        self._llm_judge = llm_judge
        self._rule_weight = rule_weight
        self._llm_weight = llm_weight

    async def judge(
        self,
        task: TaskDefinition,
        agent_output: str,
        tool_trace: list[dict[str, Any]],
    ) -> HybridJudgeResult:
        """执行混合评判。

        1. 并行执行 rule_judge 和 llm_judge (asyncio.gather)
        2. 检查 critical rule 失败 → 直接归零
        3. 否则按权重计算 composite_score

        Args:
            task: 评测任务定义
            agent_output: Agent 生成的完整文本输出
            tool_trace: Agent 工具调用轨迹

        Returns:
            HybridJudgeResult 包含完整评判结果
        """
        # 并行执行规则和 LLM 评判
        rule_coro = self._rule_judge.check_all(task.rule_checks, agent_output)
        llm_coro = self._llm_judge.judge(task, agent_output, tool_trace)

        rule_results, llm_result = await asyncio.gather(rule_coro, llm_coro)

        # 检查 critical rule 失败
        critical_names = {rc.name for rc in task.rule_checks if rc.critical}
        critical_failed = any(
            not r.passed for r in rule_results if r.name in critical_names
        )

        # 计算规则分
        if task.rule_checks:
            rule_score = sum(1 for r in rule_results if r.passed) / len(rule_results)
        else:
            rule_score = 1.0  # 无规则时满分

        # 计算 LLM 分（归一化到 0-1）
        llm_score_normalized = self._compute_llm_score(task, llm_result)

        # 合成综合分
        if critical_failed:
            composite = 0.0
            logger.warning(
                "hybrid_judge.critical_rule_failed",
                task=task.name,
                failed_rules=[r.name for r in rule_results if not r.passed and r.name in critical_names],
            )
        else:
            has_rules = bool(task.rule_checks)
            has_rubric = bool(task.rubric)

            if has_rules and has_rubric:
                composite = (
                    self._rule_weight * rule_score
                    + self._llm_weight * llm_score_normalized
                )
            elif has_rules:
                composite = rule_score
            elif has_rubric:
                composite = llm_score_normalized
            else:
                # 既无规则也无 rubric，默认满分
                composite = 1.0

        result = HybridJudgeResult(
            rule_results=rule_results,
            llm_scores=llm_result.scores,
            llm_reasoning=llm_result.reasoning,
            composite_score=round(composite, 4),
            judge_token_count=llm_result.token_count,
            judge_cost_usd=llm_result.cost_usd,
            rule_score=round(rule_score, 4),
            llm_score_normalized=round(llm_score_normalized, 4),
            critical_failed=critical_failed,
        )

        logger.info(
            "eval.hybrid_judge_completed",
            task=task.name,
            composite=round(composite, 4),
            rule_score=round(rule_score, 4),
            llm_score=round(llm_score_normalized, 4),
            critical_failed=critical_failed,
        )

        return result

    @staticmethod
    def _compute_llm_score(task: TaskDefinition, llm_result: LLMJudgeResult) -> float:
        """计算 LLM 加权分并归一化到 0-1。

        llm_score = sum(score_i * weight_i) / max_scale
        """
        if not task.rubric or not llm_result.scores:
            return 0.0

        weighted_sum = 0.0
        for item in task.rubric:
            score = llm_result.scores.get(item.name, 0.0)
            weighted_sum += score * item.weight

        # 归一化到 0-1 (除以最大可能的 scale)
        max_scale = max(item.scale for item in task.rubric)
        if max_scale > 0:
            return weighted_sum / max_scale
        return 0.0
