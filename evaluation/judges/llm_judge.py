"""LLM-as-Judge — 使用 LLM 对 Agent 输出进行语义质量评分。

核心设计:
1. 构造评判 prompt，包含任务描述、Agent 输出、参考输出、评分维度
2. 要求 LLM 返回结构化 JSON（每个维度的分数 + 理由）
3. 使用 init_chat_model() 初始化 judge 模型
4. 通过 config 中 eval.judge_model 指定 judge 专用模型，避免自我评估偏差
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import structlog
from langchain_core.language_models.chat_models import BaseChatModel

from evaluation.models import RubricItem, TaskDefinition

logger = structlog.get_logger(__name__)

# ==================== Result Types ====================


@dataclass
class DimensionScore:
    """单个评分维度的结果。"""

    name: str
    score: float  # 1-scale 范围
    reason: str


@dataclass
class LLMJudgeResult:
    """LLM 评判器的完整结果。"""

    scores: dict[str, float]  # 各维度评分 (name → score)
    reasoning: str  # 整体评判理由
    dimension_details: list[DimensionScore] = field(default_factory=list)
    token_count: int = 0
    cost_usd: float = 0.0
    raw_response: str = ""


# ==================== Prompt Templates ====================

_JUDGE_SYSTEM_PROMPT = """\
你是一个代码质量评审专家。请根据以下维度对 Agent 的输出进行评分。

评分要求：
- 每个维度按 1-{scale} 分评分（{scale} 分为最高）
- 给出每个维度的评分理由
- 输出必须是有效的 JSON 格式
"""

_JUDGE_USER_PROMPT = """\
## 任务描述
{task_description}

## 用户输入
{task_prompt}

## Agent 输出
{agent_output}

{reference_section}

## 评分维度
{rubric_section}

## 工具调用轨迹摘要
{tool_trace_summary}

请以以下 JSON 格式返回评判结果：
{{
  "scores": {{
    "dimension_name": {{"score": <1-{scale}>, "reason": "<理由>"}},
    ...
  }},
  "overall_reasoning": "<整体评价和改进建议>"
}}
"""


# ==================== LLMJudge ====================


class LLMJudge:
    """LLM-as-Judge 语义评判器。

    使用另一个 LLM 对 Agent 输出进行多维度质量评分。
    Judge 模型与待评测模型使用不同配置以避免自我评估偏差。
    """

    def __init__(
        self,
        judge_model: BaseChatModel | None = None,
        temperature: float = 0.1,
    ) -> None:
        """初始化 LLM 评判器。

        Args:
            judge_model: 用于评判的 LLM 模型实例。若为 None，
                         将从 config 的 eval.judge_model 配置初始化。
            temperature: 评判温度（低温度保证一致性）
        """
        self._model = judge_model
        self._temperature = temperature

    def _ensure_model(self) -> BaseChatModel:
        """懒初始化 judge 模型。"""
        if self._model is not None:
            return self._model

        # 尝试从 config 读取 judge 专用模型
        try:
            from mini_opencode.config.config import get_config

            config = get_config()
            judge_model_name = (config.get("eval") or {}).get("judge_model")
        except Exception:
            judge_model_name = None

        if judge_model_name:
            from langchain.chat_models import init_chat_model as lc_init

            self._model = lc_init(
                model=judge_model_name,
                temperature=self._temperature,
            )
        else:
            # fallback: 使用项目默认模型
            from mini_opencode.models import init_chat_model

            self._model = init_chat_model()

        return self._model

    async def judge(
        self,
        task: TaskDefinition,
        agent_output: str,
        tool_trace: list[dict[str, Any]],
    ) -> LLMJudgeResult:
        """执行 LLM 语义评判。

        Args:
            task: 评测任务定义（需包含 rubric 列表）
            agent_output: Agent 生成的完整文本输出
            tool_trace: Agent 工具调用轨迹

        Returns:
            LLMJudgeResult 包含各维度评分和理由
        """
        if not task.rubric:
            logger.debug("llm_judge.no_rubric", task=task.name)
            return LLMJudgeResult(
                scores={},
                reasoning="No rubric defined — skipped LLM judging",
            )

        model = self._ensure_model()

        # 构造 prompt
        rubric_section = self._format_rubric(task.rubric)
        reference_section = (
            f"## 参考输出\n{task.reference}" if task.reference else ""
        )
        tool_trace_summary = self._format_tool_trace(tool_trace)
        max_scale = max(item.scale for item in task.rubric)

        system_msg = _JUDGE_SYSTEM_PROMPT.format(scale=max_scale)
        user_msg = _JUDGE_USER_PROMPT.format(
            task_description=task.description,
            task_prompt=task.prompt,
            agent_output=self._truncate(agent_output, max_chars=8000),
            reference_section=reference_section,
            rubric_section=rubric_section,
            tool_trace_summary=tool_trace_summary,
            scale=max_scale,
        )

        try:
            response = await model.ainvoke(
                [
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": user_msg},
                ]
            )
        except Exception as e:
            logger.error("llm_judge.invoke_failed", error=str(e))
            return LLMJudgeResult(
                scores={},
                reasoning=f"LLM judge invocation failed: {e}",
            )

        raw_text = response.content if hasattr(response, "content") else str(response)
        token_count = self._extract_token_count(response)

        # 解析 JSON 响应
        parsed = self._parse_judge_response(raw_text, task.rubric)

        logger.info(
            "eval.llm_judge_scored",
            task=task.name,
            scores=parsed.scores,
            token_count=token_count,
        )

        parsed.token_count = token_count
        parsed.raw_response = raw_text[:2000]
        return parsed

    # ==================== Helpers ====================

    @staticmethod
    def _format_rubric(rubric: list[RubricItem]) -> str:
        """格式化评分维度列表。"""
        lines = []
        for item in rubric:
            lines.append(f"- **{item.name}** (权重: {item.weight}, 满分: {item.scale})")
            lines.append(f"  {item.description}")
        return "\n".join(lines)

    @staticmethod
    def _format_tool_trace(tool_trace: list[dict[str, Any]]) -> str:
        """格式化工具调用轨迹为摘要文本。"""
        if not tool_trace:
            return "(无工具调用)"

        lines = []
        for i, event in enumerate(tool_trace[:20]):  # 限制最多 20 条
            etype = event.get("type", "unknown")
            if etype == "tool_call":
                name = event.get("tool_name", "?")
                args_str = str(event.get("args", {}))[:200]
                lines.append(f"{i + 1}. [CALL] {name}({args_str})")
            elif etype == "tool_result":
                content = str(event.get("content", ""))[:150]
                lines.append(f"   → result: {content}")
        if len(tool_trace) > 20:
            lines.append(f"   ... ({len(tool_trace) - 20} more events)")
        return "\n".join(lines)

    @staticmethod
    def _parse_judge_response(
        raw_text: str, rubric: list[RubricItem]
    ) -> LLMJudgeResult:
        """解析 LLM judge 的 JSON 响应。

        解析失败时给所有维度 0 分并记录原始响应。
        """
        # 尝试从文本中提取 JSON
        json_str = _extract_json_from_text(raw_text)
        if json_str is None:
            logger.warning("llm_judge.json_parse_failed", raw=raw_text[:500])
            return LLMJudgeResult(
                scores={item.name: 0.0 for item in rubric},
                reasoning=f"Failed to parse judge JSON. Raw: {raw_text[:300]}",
            )

        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            logger.warning("llm_judge.json_decode_error", error=str(e))
            return LLMJudgeResult(
                scores={item.name: 0.0 for item in rubric},
                reasoning=f"JSON decode error: {e}. Raw: {raw_text[:300]}",
            )

        # 提取各维度分数
        scores_data = data.get("scores", {})
        scores: dict[str, float] = {}
        dimension_details: list[DimensionScore] = []

        for item in rubric:
            dim_data = scores_data.get(item.name, {})
            if isinstance(dim_data, dict):
                raw_score = dim_data.get("score", 0)
                reason = dim_data.get("reason", "")
            elif isinstance(dim_data, (int, float)):
                raw_score = dim_data
                reason = ""
            else:
                raw_score = 0
                reason = f"Unexpected score format: {type(dim_data)}"

            # 校验分数范围
            score = max(0, min(float(raw_score), float(item.scale)))
            scores[item.name] = score
            dimension_details.append(
                DimensionScore(name=item.name, score=score, reason=reason)
            )

        overall_reasoning = data.get("overall_reasoning", "")

        return LLMJudgeResult(
            scores=scores,
            reasoning=overall_reasoning,
            dimension_details=dimension_details,
        )

    @staticmethod
    def _extract_token_count(response: Any) -> int:
        """从 LLM 响应中提取 token 使用量。"""
        if hasattr(response, "usage_metadata") and response.usage_metadata:
            return response.usage_metadata.get("total_tokens", 0)
        if hasattr(response, "response_metadata"):
            usage = response.response_metadata.get("usage", {})
            return usage.get("total_tokens", 0)
        return 0

    @staticmethod
    def _truncate(text: str, max_chars: int = 8000) -> str:
        """截断文本避免超出 LLM 上下文限制。"""
        if len(text) <= max_chars:
            return text
        return text[:max_chars] + f"\n\n... [truncated, {len(text) - max_chars} chars omitted]"


def _extract_json_from_text(text: str) -> str | None:
    """从文本中提取 JSON 块。

    支持 Markdown code block 包裹和裸 JSON。
    """
    import re

    # 尝试从 ```json ... ``` 中提取
    match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
    if match:
        candidate = match.group(1).strip()
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            pass

    # 尝试直接解析整段文本
    text = text.strip()
    try:
        json.loads(text)
        return text
    except json.JSONDecodeError:
        pass

    # 尝试找到第一个 { 到最后一个 } 之间的内容
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidate = text[start : end + 1]
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            pass

    return None
