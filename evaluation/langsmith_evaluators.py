"""LangSmith evaluator adapters — 将自研评测组件封装为 LangSmith 兼容的 evaluator。

职责:
1. 将 HybridJudge 适配为 LangSmith 自定义 evaluator (inputs/outputs/reference_outputs 签名)
2. 封装 agentevals trajectory evaluator 工厂函数
3. 提供组合 evaluator 的便捷方法
4. **新增**: 通过 ``create_adapted_trajectory_match_evaluator`` 支持跨框架工具名映射，
   可将 SWE-agent / OpenHands 的轨迹自动适配为 mini-OpenCode 格式

依赖:
    - langsmith>=0.3.11
    - openevals (可选，用于预置 evaluator)
    - agentevals (用于 trajectory 评估)
    - evaluation.adapters (用于跨框架工具名映射)

用法::

    from evaluation.langsmith_evaluators import (
        create_hybrid_judge_evaluator,
        create_trajectory_match_evaluator,
        create_adapted_trajectory_match_evaluator,  # 带工具名适配
        create_trajectory_judge_evaluator,
        build_evaluator_suite,
    )
    from evaluation.adapters import ToolNameMapper

    # 混合评判 evaluator
    hybrid_eval = create_hybrid_judge_evaluator(hybrid_judge, task)

    # 轨迹匹配 evaluator（无适配）
    traj_match = create_trajectory_match_evaluator(mode="superset")

    # 轨迹匹配 evaluator（带工具名适配，用于跨框架参考轨迹）
    mapper = ToolNameMapper()
    adapted_traj_match = create_adapted_trajectory_match_evaluator(
        mode="superset", mapper=mapper,
    )

    # 轨迹 LLM 评判 evaluator
    traj_judge = create_trajectory_judge_evaluator()

    # 一键构建完整套件（含适配）
    suite = build_evaluator_suite(
        hybrid_judge=hybrid_judge,
        tool_mapper=mapper,  # 传入映射器即可启用适配
    )
"""

from __future__ import annotations

import asyncio
import concurrent.futures
from typing import Any, Callable

import structlog

from evaluation.adapters.tool_mapper import ToolNameMapper, TrajectoryConverter
from evaluation.judges.hybrid_judge import HybridJudge
from evaluation.models import TaskDefinition

logger = structlog.get_logger(__name__)


# ── Async-to-Sync Bridge ───────────────────────────────────


def _run_async(coro: Any, timeout: int = 120) -> Any:
    """在同步上下文中安全地运行异步协程。

    自动检测当前线程是否在事件循环中，选择合适的方式运行。
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        # 当前线程没有运行中的事件循环，直接创建新的
        return asyncio.run(coro)

    # 已在事件循环中，在新线程中运行
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(asyncio.run, coro)
        return future.result(timeout=timeout)


# ==================== HybridJudge Adapter ====================


def create_hybrid_judge_evaluator(
    hybrid_judge: HybridJudge,
    task_factory: Callable[[dict[str, Any]], TaskDefinition] | None = None,
    default_task: TaskDefinition | None = None,
) -> Callable[..., dict[str, Any]]:
    """将 HybridJudge 包装为 LangSmith 自定义 evaluator。

    LangSmith 的 evaluator 签名为::

        (inputs: dict, outputs: dict, reference_outputs: dict) -> dict

    其中返回的 dict 格式::

        {"key": str, "score": float | bool, "comment": str | None}

    Args:
        hybrid_judge: HybridJudge 实例
        task_factory: 从 inputs dict 动态构造 TaskDefinition 的工厂函数。
            适用于每个评测任务有不同 rubric/rule_checks 的场景。
        default_task: 默认 TaskDefinition（当 task_factory 未提供时使用）

    Returns:
        LangSmith 兼容的 evaluator 函数

    Raises:
        ValueError: task_factory 和 default_task 均未提供
    """
    if task_factory is None and default_task is None:
        raise ValueError("必须提供 task_factory 或 default_task 之一")

    def evaluator(
        inputs: dict[str, Any],
        outputs: dict[str, Any],
        reference_outputs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """LangSmith evaluator 入口。"""
        try:
            return _evaluate(inputs, outputs, reference_outputs)
        except Exception as e:
            logger.warning(
                "hybrid_judge_evaluator.error",
                error=str(e),
                error_type=type(e).__name__,
            )
            return {
                "key": "hybrid_score",
                "score": 0.0,
                "comment": f"Evaluator error: {type(e).__name__}: {e}",
            }

    def _evaluate(
        inputs: dict[str, Any],
        outputs: dict[str, Any],
        reference_outputs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """实际评测逻辑。"""
        # 构造 TaskDefinition
        task = task_factory(inputs) if task_factory else default_task
        assert task is not None  # for type checker

        # 从 outputs 中提取 agent 输出和工具轨迹
        agent_output = outputs.get("output", "")
        tool_trace = outputs.get("tool_trace", [])

        # 安全地运行异步评判
        judge_result = _run_async(
            hybrid_judge.judge(task, agent_output, tool_trace),
            timeout=120,
        )

        return {
            "key": "hybrid_score",
            "score": judge_result.composite_score,
            "comment": judge_result.llm_reasoning or None,
        }

    return evaluator


def create_hybrid_judge_evaluator_async(
    hybrid_judge: HybridJudge,
    task_factory: Callable[[dict[str, Any]], TaskDefinition] | None = None,
    default_task: TaskDefinition | None = None,
) -> Callable[..., Any]:
    """HybridJudge 的异步版本 evaluator。

    与 create_hybrid_judge_evaluator 功能相同，但返回 async 函数，
    适用于 LangSmith 的异步 evaluate() 流程。
    """
    if task_factory is None and default_task is None:
        raise ValueError("必须提供 task_factory 或 default_task 之一")

    async def evaluator(
        inputs: dict[str, Any],
        outputs: dict[str, Any],
        reference_outputs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        task = task_factory(inputs) if task_factory else default_task
        assert task is not None

        agent_output = outputs.get("output", "")
        tool_trace = outputs.get("tool_trace", [])

        judge_result = await hybrid_judge.judge(task, agent_output, tool_trace)

        return {
            "key": "hybrid_score",
            "score": judge_result.composite_score,
            "comment": judge_result.llm_reasoning or None,
        }

    return evaluator


# ==================== Trajectory Evaluators ====================


def create_trajectory_match_evaluator(
    mode: str = "superset",
) -> Callable[..., Any]:
    """创建 agentevals trajectory match evaluator。

    对比 agent 的实际执行轨迹与参考轨迹，支持四种匹配模式：

    - ``strict``: 严格匹配，消息和工具调用必须按相同顺序
    - ``unordered``: 相同工具调用但允许任意顺序
    - ``subset``: Agent 只调用参考轨迹中的工具（无多余调用）
    - ``superset``: Agent 至少调用了参考轨迹中的所有工具（可额外调用）

    Args:
        mode: 匹配模式，默认 ``superset``（最适合 Coding Agent 场景，
            允许多余的探索性工具调用）

    Returns:
        LangSmith 兼容的 trajectory match evaluator

    Raises:
        ImportError: 未安装 agentevals
    """
    try:
        from agentevals.trajectory.match import create_trajectory_match_evaluator as _create
    except ImportError:
        raise ImportError(
            "agentevals 未安装。请运行: uv pip install agentevals "
            "或安装 eval-langsmith 可选依赖组: "
            "uv pip install mini-opencode[eval-langsmith]"
        ) from None

    _inner = _create(trajectory_match_mode=mode)

    def _safe_trajectory_match(
        inputs: dict[str, Any],
        outputs: dict[str, Any],
        reference_outputs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            return _inner(inputs, outputs, reference_outputs)
        except (ValueError, TypeError) as e:
            logger.debug("trajectory_match skipped", reason=str(e))
            return {
                "key": "trajectory_match",
                "score": None,
                "comment": f"Trajectory match not applicable: {e}",
            }

    return _safe_trajectory_match


def create_adapted_trajectory_match_evaluator(
    mode: str = "superset",
    mapper: ToolNameMapper | None = None,
) -> Callable[..., Any]:
    """创建适配了工具名映射的 trajectory match evaluator。

    在调用 agentevals trajectory match 之前，自动将 reference_outputs
    中的 SWE-agent 工具名映射为 mini-OpenCode 工具名，确保跨框架的
    轨迹匹配能正确工作。

    Args:
        mode: 匹配模式，同 ``create_trajectory_match_evaluator``
        mapper: 工具名映射器实例，不提供则使用默认 ``ToolNameMapper``

    Returns:
        LangSmith 兼容的 trajectory match evaluator（带工具名适配）
    """
    _mapper = mapper or ToolNameMapper()
    _inner = create_trajectory_match_evaluator(mode=mode)

    def _adapted_match(
        inputs: dict[str, Any],
        outputs: dict[str, Any],
        reference_outputs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """适配 reference_outputs 中的工具名后调用内部 evaluator。"""
        adapted_ref = reference_outputs
        if reference_outputs is not None:
            adapted_ref = _adapt_reference_outputs(reference_outputs, _mapper)
        return _inner(inputs, outputs, adapted_ref)

    return _adapted_match


def _adapt_reference_outputs(
    ref: dict[str, Any],
    mapper: ToolNameMapper,
) -> dict[str, Any]:
    """对 reference_outputs 中的工具名做映射适配。

    处理两种情况：
    1. ref 中包含 ``tool_trace``（已预转换的 mini-OpenCode 格式）→ 直接返回
    2. ref 中包含 SWE-agent 格式的 ``messages`` → 通过 TrajectoryConverter 转换

    Args:
        ref: 原始 reference_outputs
        mapper: 工具名映射器

    Returns:
        适配后的 reference_outputs
    """
    # 情况1: 已经是 mini-OpenCode 格式（tool_trace 字段中的 tool_name 已是映射后的）
    tool_trace = ref.get("tool_trace", [])
    if tool_trace:
        first_name = tool_trace[0].get("tool_name", "") if tool_trace else ""
        # 如果工具名已经是 mini-OpenCode 格式，不需要再映射
        known_mini_tools = {"read", "write", "edit", "grep", "ls", "tree", "bash", "todo_write"}
        if first_name in known_mini_tools:
            return ref
        # 否则进行映射
        mapped_trace = mapper.map_trace_to_mini(tool_trace)
        return {**ref, "tool_trace": mapped_trace}

    # 情况2: SWE-agent 格式的 messages
    messages = ref.get("messages", [])
    if messages:
        converted = TrajectoryConverter.convert_from_hf_dataset({"messages": messages})
        if converted:
            return converted

    # 无法识别格式 → 原样返回，让 agentevals 处理
    return ref


def create_trajectory_judge_evaluator(
    model: str = "deepseek/deepseek-chat",
    with_reference: bool = False,
) -> Callable[..., Any]:
    """创建 agentevals trajectory LLM-as-judge evaluator。

    使用 LLM 对 Agent 执行轨迹进行质量评估，评判维度包括：
    - 工具调用的合理性和效率
    - 消息序列的逻辑性
    - 整体执行路径的质量

    Args:
        model: 评判模型，LiteLLM 格式（默认 deepseek/deepseek-chat）
        with_reference: 是否在评判时使用参考轨迹。
            True 时使用 ``TRAJECTORY_ACCURACY_PROMPT_WITH_REFERENCE``，
            False 时使用 ``TRAJECTORY_ACCURACY_PROMPT``（仅评判轨迹质量）

    Returns:
        LangSmith 兼容的 trajectory LLM judge evaluator

    Raises:
        ImportError: 未安装 agentevals
    """
    try:
        from agentevals.trajectory.llm import (
            TRAJECTORY_ACCURACY_PROMPT,
            TRAJECTORY_ACCURACY_PROMPT_WITH_REFERENCE,
            create_trajectory_llm_as_judge,
        )
    except ImportError:
        raise ImportError(
            "agentevals 未安装。请运行: uv pip install agentevals "
            "或安装 eval-langsmith 可选依赖组: "
            "uv pip install mini-opencode[eval-langsmith]"
        ) from None

    prompt = (
        TRAJECTORY_ACCURACY_PROMPT_WITH_REFERENCE
        if with_reference
        else TRAJECTORY_ACCURACY_PROMPT
    )

    _inner = create_trajectory_llm_as_judge(
        model=model,
        prompt=prompt,
    )

    def _safe_trajectory_judge(
        inputs: dict[str, Any],
        outputs: dict[str, Any],
        reference_outputs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            return _inner(inputs, outputs, reference_outputs)
        except (ValueError, TypeError) as e:
            logger.debug("trajectory_judge skipped", reason=str(e))
            return {
                "key": "trajectory_judge",
                "score": None,
                "comment": f"Trajectory judge not applicable: {e}",
            }

    return _safe_trajectory_judge


# ==================== Composite Helpers ====================


def build_evaluator_suite(
    hybrid_judge: HybridJudge,
    task_factory: Callable[[dict[str, Any]], TaskDefinition] | None = None,
    default_task: TaskDefinition | None = None,
    include_trajectory_match: bool = True,
    trajectory_match_mode: str = "superset",
    include_trajectory_judge: bool = True,
    trajectory_judge_model: str = "deepseek/deepseek-chat",
    tool_mapper: ToolNameMapper | None = None,
) -> list[Callable[..., Any]]:
    """构建完整的 evaluator 套件。

    组合 HybridJudge + trajectory evaluators，用于传入
    ``client.evaluate(evaluators=...)`` 参数。

    如果提供 ``tool_mapper``，则 trajectory match evaluator 会
    使用 ``create_adapted_trajectory_match_evaluator``，自动将
    reference_outputs 中的外部工具名映射为 mini-OpenCode 工具名。

    Args:
        hybrid_judge: HybridJudge 实例
        task_factory: 从 inputs 动态构造 TaskDefinition 的工厂
        default_task: 默认 TaskDefinition
        include_trajectory_match: 是否包含轨迹匹配 evaluator
        trajectory_match_mode: 轨迹匹配模式
        include_trajectory_judge: 是否包含轨迹 LLM 评判 evaluator
        trajectory_judge_model: 轨迹评判模型
        tool_mapper: 工具名映射器（用于跨框架轨迹适配）

    Returns:
        evaluator 函数列表
    """
    evaluators: list[Callable[..., Any]] = []

    # 1. HybridJudge（核心评判）
    evaluators.append(
        create_hybrid_judge_evaluator(
            hybrid_judge=hybrid_judge,
            task_factory=task_factory,
            default_task=default_task,
        )
    )

    # 2. Trajectory match（工具调用校验）
    if include_trajectory_match:
        if tool_mapper:
            evaluators.append(
                create_adapted_trajectory_match_evaluator(
                    mode=trajectory_match_mode,
                    mapper=tool_mapper,
                )
            )
        else:
            evaluators.append(
                create_trajectory_match_evaluator(mode=trajectory_match_mode)
            )

    # 3. Trajectory LLM judge（轨迹质量评判）
    if include_trajectory_judge:
        evaluators.append(
            create_trajectory_judge_evaluator(model=trajectory_judge_model)
        )

    return evaluators
