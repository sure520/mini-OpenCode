"""LangSmith dataset sync — 将本地 JSON 评测数据集同步到 LangSmith Dataset。

职责:
1. 读取本地 JSON 数据集（evaluation/datasets/*.json）
2. 在 LangSmith 中创建或更新对应的 Dataset
3. 将每个 TaskDefinition 转换为 LangSmith Example
4. 支持增量同步（通过 example name 去重）

依赖:
    - langsmith>=0.3.11

用法::

    from evaluation.langsmith_dataset import sync_dataset_to_langsmith

    dataset_id = sync_dataset_to_langsmith(
        Path("evaluation/datasets/code_generation.json"),
    )
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import structlog
from langsmith import Client

from evaluation.models import TaskDefinition

logger = structlog.get_logger(__name__)


def _task_to_example(task: TaskDefinition) -> dict[str, Any]:
    """将 TaskDefinition 转换为 LangSmith Example 格式。

    LangSmith Example 结构::

        {
            "inputs": { ... },      # 传递给 target function 的输入
            "outputs": { ... },     # reference outputs（可选）
            "metadata": { ... },    # 元数据（可选）
        }

    Args:
        task: 评测任务定义

    Returns:
        LangSmith Example dict
    """
    inputs: dict[str, Any] = {
        "prompt": task.prompt,
    }

    # 上下文信息（初始文件、setup 命令等）
    if task.context:
        inputs["context"] = task.context
    if task.setup_commands:
        inputs["setup_commands"] = task.setup_commands

    outputs: dict[str, Any] = {}

    # 参考输出
    if task.reference:
        outputs["reference"] = task.reference

    # 预期文件和内容模式
    if task.expected_file:
        outputs["expected_file"] = task.expected_file
    if task.expected_content_patterns:
        outputs["expected_content_patterns"] = task.expected_content_patterns

    # 测试命令（用于 rule judge 的 test_pass 校验）
    if task.test_commands:
        outputs["test_commands"] = task.test_commands

    # 元数据
    metadata: dict[str, Any] = {
        "category": task.category,
        "difficulty": task.difficulty,
        "tags": task.tags,
        "timeout_seconds": task.timeout_seconds,
        "max_iterations": task.max_iterations,
    }

    # Rubric 和 rule_checks 序列化到 metadata
    if task.rubric:
        metadata["rubric"] = [r.to_dict() for r in task.rubric]
    if task.rule_checks:
        metadata["rule_checks"] = [r.to_dict() for r in task.rule_checks]

    return {
        "inputs": inputs,
        "outputs": outputs,
        "metadata": metadata,
    }


def _task_from_example(
    example_inputs: dict[str, Any],
    example_outputs: dict[str, Any],
    example_metadata: dict[str, Any] | None = None,
) -> TaskDefinition:
    """从 LangSmith Example 反向构造 TaskDefinition。

    用于从 LangSmith Dataset 加载任务定义，供本地评测使用。

    Args:
        example_inputs: LangSmith Example 的 inputs
        example_outputs: LangSmith Example 的 outputs
        example_metadata: LangSmith Example 的 metadata

    Returns:
        TaskDefinition 实例
    """
    metadata = example_metadata or {}

    # 从 metadata 恢复 rubric 和 rule_checks
    from evaluation.models import RubricItem, RuleCheck

    rubric = [
        RubricItem.from_dict(r) for r in metadata.get("rubric", [])
    ]
    rule_checks = [
        RuleCheck.from_dict(r) for r in metadata.get("rule_checks", [])
    ]

    return TaskDefinition(
        name=metadata.get("name", ""),
        description=metadata.get("description", ""),
        prompt=example_inputs.get("prompt", ""),
        context=example_inputs.get("context", {}),
        setup_commands=example_inputs.get("setup_commands", []),
        reference=example_outputs.get("reference"),
        expected_file=example_outputs.get("expected_file"),
        expected_content_patterns=example_outputs.get("expected_content_patterns", []),
        test_commands=example_outputs.get("test_commands", []),
        category=metadata.get("category", ""),
        difficulty=metadata.get("difficulty", "medium"),
        tags=metadata.get("tags", []),
        timeout_seconds=metadata.get("timeout_seconds", 300),
        max_iterations=metadata.get("max_iterations", 10),
        rubric=rubric,
        rule_checks=rule_checks,
    )


def sync_dataset_to_langsmith(
    dataset_path: Path,
    dataset_name: str | None = None,
    client: Client | None = None,
) -> str:
    """将本地 JSON 评测数据集同步到 LangSmith Dataset。

    同步策略:
    - 如果同名 Dataset 已存在，获取其 ID 并更新 examples
    - 如果不存在，创建新 Dataset
    - 每个 TaskDefinition 以 ``task.name`` 作为 Example 的唯一标识
    - 已存在的 Example 会被更新，新的会被添加

    Args:
        dataset_path: 本地 JSON 数据集文件路径
        dataset_name: LangSmith 中的数据集名称（默认使用文件 stem）
        client: LangSmith Client 实例（默认自动创建）

    Returns:
        LangSmith Dataset ID

    Raises:
        FileNotFoundError: 数据集文件不存在
        json.JSONDecodeError: JSON 格式错误
    """
    dataset_path = Path(dataset_path)
    if not dataset_path.exists():
        raise FileNotFoundError(f"Dataset not found: {dataset_path}")

    if dataset_name is None:
        dataset_name = dataset_path.stem

    ls_client = client or Client()

    # 加载本地数据集
    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    tasks_data = data.get("tasks", [])
    tasks = [TaskDefinition.from_dict(t) for t in tasks_data]

    logger.info(
        "langsmith_dataset.loading_local",
        dataset=dataset_name,
        task_count=len(tasks),
    )

    # 查找或创建 Dataset
    dataset_id = _get_or_create_dataset(ls_client, dataset_name, data.get("description", ""))

    # 获取已有 examples（按 name 索引）
    existing_examples = {}
    for ex in ls_client.list_examples(dataset_id=dataset_id):
        name = ex.metadata.get("name", "") if ex.metadata else ""
        if name:
            existing_examples[name] = ex

    # 同步每个 task
    created = 0
    updated = 0
    for task in tasks:
        example_data = _task_to_example(task)
        # 将 task name 和 description 注入 metadata
        metadata = example_data.get("metadata", {})
        metadata["name"] = task.name
        metadata["description"] = task.description
        example_data["metadata"] = metadata

        if task.name in existing_examples:
            # 更新已有 example
            ls_client.update_example(
                example_id=existing_examples[task.name].id,
                inputs=example_data["inputs"],
                outputs=example_data["outputs"],
                metadata=metadata,
            )
            updated += 1
        else:
            # 创建新 example
            ls_client.create_example(
                inputs=example_data["inputs"],
                outputs=example_data["outputs"],
                metadata=metadata,
                dataset_id=dataset_id,
            )
            created += 1

    logger.info(
        "langsmith_dataset.sync_complete",
        dataset=dataset_name,
        dataset_id=dataset_id,
        created=created,
        updated=updated,
        total=len(tasks),
    )

    return dataset_id


def _get_or_create_dataset(
    client: Client,
    name: str,
    description: str = "",
) -> str:
    """获取或创建 LangSmith Dataset。

    Args:
        client: LangSmith Client
        name: Dataset 名称
        description: Dataset 描述

    Returns:
        Dataset ID
    """
    # 尝试查找已有 dataset
    try:
        for ds in client.list_datasets():
            if ds.name == name:
                logger.info(
                    "langsmith_dataset.found_existing",
                    dataset=name,
                    dataset_id=ds.id,
                )
                return str(ds.id)
    except Exception:
        pass  # list_datasets 可能失败，直接创建

    # 创建新 dataset
    ds = client.create_dataset(
        dataset_name=name,
        description=description or f"Evaluation dataset: {name}",
    )
    logger.info(
        "langsmith_dataset.created_new",
        dataset=name,
        dataset_id=ds.id,
    )
    return str(ds.id)


def download_dataset_from_langsmith(
    dataset_name: str,
    output_path: Path | None = None,
    client: Client | None = None,
) -> list[TaskDefinition]:
    """从 LangSmith Dataset 下载评测任务到本地。

    反向同步：将 LangSmith 中的 Dataset 转换为本地 JSON 格式。

    Args:
        dataset_name: LangSmith Dataset 名称
        output_path: 本地输出文件路径（None 则不写文件）
        client: LangSmith Client 实例

    Returns:
        TaskDefinition 列表
    """
    ls_client = client or Client()

    # 获取 dataset
    dataset = ls_client.read_dataset(dataset_name=dataset_name)
    examples = list(ls_client.list_examples(dataset_id=dataset.id))

    tasks: list[TaskDefinition] = []
    for ex in examples:
        if ex.inputs is None:
            continue

        task = _task_from_example(
            example_inputs=ex.inputs,
            example_outputs=ex.outputs or {},
            example_metadata=ex.metadata,
        )
        # 用 example name 覆盖 task name
        if ex.metadata and ex.metadata.get("name"):
            task.name = ex.metadata["name"]
        tasks.append(task)

    if output_path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "dataset_name": dataset_name,
            "tasks": [t.to_dict() for t in tasks],
        }
        output_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info(
            "langsmith_dataset.downloaded",
            dataset=dataset_name,
            task_count=len(tasks),
            output=str(output_path),
        )

    return tasks
