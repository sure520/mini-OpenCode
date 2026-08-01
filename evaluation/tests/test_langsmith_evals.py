"""LangSmith pytest 评测用例模板。

本模块提供 pytest + @pytest.mark.langsmith 风格的评测用例，
适合 CI/CD 集成。每个 test 函数对应一个评测任务，结果自动同步到 LangSmith。

前置条件::

    1. 安装: uv pip install "langsmith[pytest]" openevals agentevals
    2. 环境变量: LANGSMITH_API_KEY, LANGSMITH_TRACING=true

运行方式::

    # 运行全部评测
    LANGSMITH_TEST_SUITE="eval-all" pytest evaluation/tests/test_langsmith_evals.py --langsmith-output -v

    # 只运行代码生成评测
    LANGSMITH_TEST_SUITE="eval-code-gen" pytest evaluation/tests/test_langsmith_evals.py \
        --langsmith-output -v -k code_generation

    # 只运行 bug_fix 评测
    LANGSMITH_TEST_SUITE="eval-bugfix" pytest evaluation/tests/test_langsmith_evals.py --langsmith-output -v -k bug_fix

注意: 这些是集成测试，需要真实的 LLM API 调用，会产生费用。
标记为 @pytest.mark.integration 以便可以用 -m "not integration" 跳过。
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from evaluation.models import TaskDefinition

# 评测数据集目录
_DATASETS_DIR = Path(__file__).parent.parent / "datasets"


def _load_tasks(dataset_name: str) -> list[TaskDefinition]:
    """从本地 JSON 加载评测任务。"""
    path = _DATASETS_DIR / f"{dataset_name}.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return [TaskDefinition.from_dict(t) for t in data.get("tasks", [])]


def _get_bridge_and_judge() -> tuple[Any, Any]:
    """延迟初始化 AgentBridge 和 HybridJudge。

    使用延迟导入避免在 pytest collect 阶段就加载 agent，
    减少启动开销。
    """
    from mini_opencode.agents.coding_agent import create_coding_agent
    from evaluation.agent_bridge import AgentBridge
    from evaluation.judges.rule_judge import RuleJudge
    from evaluation.judges.llm_judge import LLMJudge
    from evaluation.judges.hybrid_judge import HybridJudge

    agent = create_coding_agent()
    bridge = AgentBridge(agent)
    rule_judge = RuleJudge(project_dir=Path.cwd())
    llm_judge = LLMJudge()
    hybrid = HybridJudge(rule_judge, llm_judge)

    return bridge, hybrid


def _run_eval_task(
    task: TaskDefinition,
    bridge: Any,
    hybrid: Any,
    t: Any,  # langsmith.testing
) -> None:
    """运行单个评测任务并记录到 LangSmith。

    Args:
        task: 评测任务定义
        bridge: AgentBridge 实例
        hybrid: HybridJudge 实例
        t: langsmith.testing 模块
    """
    # 记录输入
    t.log_inputs({"prompt": task.prompt, "context": task.context})

    # 记录参考输出
    reference_outputs: dict[str, Any] = {}
    if task.reference:
        reference_outputs["reference"] = task.reference
    if task.expected_content_patterns:
        reference_outputs["expected_patterns"] = task.expected_content_patterns
    if reference_outputs:
        t.log_reference_outputs(reference_outputs)

    # 调用 agent
    result = asyncio.run(
        bridge.invoke(
            prompt=task.prompt,
            timeout_seconds=task.timeout_seconds,
            collect_messages=True,
        )
    )

    # 记录输出
    t.log_outputs({
        "output": result.output,
        "tool_trace": result.tool_trace,
        "elapsed_ms": result.elapsed_ms,
        "messages": result.messages,
    })

    # HybridJudge 评判
    judge_result = asyncio.run(
        hybrid.judge(
            task=task,
            agent_output=result.output,
            tool_trace=result.tool_trace,
        )
    )

    # 记录各维度分数
    t.log_feedback(key="composite_score", score=judge_result.composite_score)
    t.log_feedback(key="rule_score", score=judge_result.rule_score)
    t.log_feedback(key="llm_score", score=judge_result.llm_score_normalized)

    for dim_name, dim_score in judge_result.llm_scores.items():
        t.log_feedback(key=f"llm_{dim_name}", score=dim_score)

    # 记录规则详情
    for rule_result in judge_result.rule_results:
        t.log_feedback(
            key=f"rule_{rule_result.name}",
            score=rule_result.passed,
        )

    # 基本断言: composite_score >= 0.6 视为通过
    assert judge_result.composite_score >= 0.6, (
        f"Task '{task.name}' composite_score={judge_result.composite_score:.3f} < 0.6. "
        f"Reasoning: {judge_result.llm_reasoning}"
    )


# ==================== 代码生成评测 ====================

_code_gen_tasks = _load_tasks("code_generation")


@pytest.mark.integration
@pytest.mark.langsmith
@pytest.mark.parametrize(
    "task",
    _code_gen_tasks,
    ids=[t.name for t in _code_gen_tasks],
)
def test_code_generation(task: TaskDefinition) -> None:
    """代码生成评测用例。"""
    from langsmith import testing as t

    bridge, hybrid = _get_bridge_and_judge()
    _run_eval_task(task, bridge, hybrid, t)


# ==================== Bug 修复评测 ====================

_bug_fix_tasks = _load_tasks("bug_fix")


@pytest.mark.integration
@pytest.mark.langsmith
@pytest.mark.parametrize(
    "task",
    _bug_fix_tasks,
    ids=[t.name for t in _bug_fix_tasks],
)
def test_bug_fix(task: TaskDefinition) -> None:
    """Bug 修复评测用例。"""
    from langsmith import testing as t

    bridge, hybrid = _get_bridge_and_judge()
    _run_eval_task(task, bridge, hybrid, t)


# ==================== 代码修改评测 ====================

_code_mod_tasks = _load_tasks("code_modification")


@pytest.mark.integration
@pytest.mark.langsmith
@pytest.mark.parametrize(
    "task",
    _code_mod_tasks,
    ids=[t.name for t in _code_mod_tasks],
)
def test_code_modification(task: TaskDefinition) -> None:
    """代码修改评测用例。"""
    from langsmith import testing as t

    bridge, hybrid = _get_bridge_and_judge()
    _run_eval_task(task, bridge, hybrid, t)


# ==================== QA 推理评测 ====================

_qa_tasks = _load_tasks("qa_reasoning")


@pytest.mark.integration
@pytest.mark.langsmith
@pytest.mark.parametrize(
    "task",
    _qa_tasks,
    ids=[t.name for t in _qa_tasks],
)
def test_qa_reasoning(task: TaskDefinition) -> None:
    """QA 推理评测用例。"""
    from langsmith import testing as t

    bridge, hybrid = _get_bridge_and_judge()
    _run_eval_task(task, bridge, hybrid, t)
