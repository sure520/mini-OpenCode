"""PRDBench dataset loader.

Loads task metadata from the local PRDBench directory structure.
Each task is a numbered directory (1–50) under the root path, containing:
- ``src/PRD.md`` — the Product Requirements Document
- ``evaluation/detailed_test_plan.json`` — structured test cases
- ``evaluation/metric.json`` — scoring rubric
- ``aux_data.json`` (root) — auxiliary data file mappings
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import structlog

from evaluation.prdbench.models import (
    PRDBenchTask,
    PRDMetric,
    PRDTestPlan,
)

logger = structlog.get_logger(__name__)

# Default path to the downloaded PRDBench dataset.
DEFAULT_PRDBENCH_ROOT = Path(r"D:\python\code\eval\PRDBench\PRDBench")

TOTAL_TASKS = 50

# Small subset for quick pipeline verification.
VERIFY_TASK_IDS: list[int] = [1, 2, 5]


def load_prdbench(root_path: str | Path | None = None) -> list[PRDBenchTask]:
    """Load all 50 PRDBench tasks.

    Args:
        root_path: Path to the ``PRDBench/PRDBench/`` directory.

    Returns:
        List of :class:`PRDBenchTask` objects.

    Raises:
        FileNotFoundError: If the root path does not exist.
    """
    root = Path(root_path) if root_path else DEFAULT_PRDBENCH_ROOT
    if not root.exists():
        raise FileNotFoundError(f"PRDBench root not found: {root}")

    # Load aux_data.json
    aux_data: dict[str, list[str]] = {}
    aux_path = root / "aux_data.json"
    if aux_path.exists():
        with open(aux_path, "r", encoding="utf-8") as f:
            aux_data = json.load(f)

    tasks: list[PRDBenchTask] = []
    for task_id in range(1, TOTAL_TASKS + 1):
        task_dir = root / str(task_id)
        if not task_dir.exists():
            logger.warning("prdbench.missing_task", task_id=task_id)
            continue

        prd_path = task_dir / "src" / "PRD.md"
        test_plan_path = task_dir / "evaluation" / "detailed_test_plan.json"
        metric_path = task_dir / "evaluation" / "metric.json"

        task = PRDBenchTask(
            task_id=task_id,
            prd_path=str(prd_path),
            test_plan_path=str(test_plan_path),
            metric_path=str(metric_path),
            source_dir=str(task_dir / "src"),
            evaluation_dir=str(task_dir / "evaluation"),
            aux_files=aux_data.get(str(task_id), []),
        )
        tasks.append(task)

    logger.info("prdbench.loaded", root=str(root), total=len(tasks))
    return tasks


def select_subset(
    tasks: list[PRDBenchTask],
    phase: str = "verify",
    task_ids: list[int] | None = None,
) -> list[PRDBenchTask]:
    """Select a subset of tasks for evaluation.

    Args:
        tasks: Full list of tasks.
        phase: ``"verify"`` (3 tasks) or ``"full"`` (all 50).
        task_ids: Explicit list of task IDs to select (overrides phase).

    Returns:
        Selected subset of tasks.
    """
    if task_ids:
        return [t for t in tasks if t.task_id in task_ids]

    if phase == "verify":
        return [t for t in tasks if t.task_id in VERIFY_TASK_IDS]
    elif phase == "full":
        return tasks
    else:
        raise ValueError(f"Unknown phase: {phase!r}. Use 'verify' or 'full'.")


def load_metrics(task: PRDBenchTask) -> list[PRDMetric]:
    """Load metric.json for a task.

    Args:
        task: The PRDBench task.

    Returns:
        List of :class:`PRDMetric` objects.
    """
    path = Path(task.metric_path)
    if not path.exists():
        logger.warning("prdbench.metrics_not_found", path=str(path))
        return []

    with open(path, "r", encoding="utf-8") as f:
        data: list[dict[str, Any]] = json.load(f)

    return [
        PRDMetric(
            metric=item.get("metric", ""),
            description=item.get("description", ""),
            expected_output=item.get("expected_output", ""),
        )
        for item in data
    ]


def load_test_plan(task: PRDBenchTask) -> list[PRDTestPlan]:
    """Load detailed_test_plan.json for a task.

    Args:
        task: The PRDBench task.

    Returns:
        List of :class:`PRDTestPlan` objects.
    """
    path = Path(task.test_plan_path)
    if not path.exists():
        logger.warning("prdbench.test_plan_not_found", path=str(path))
        return []

    with open(path, "r", encoding="utf-8") as f:
        data: list[dict[str, Any]] = json.load(f)

    return [
        PRDTestPlan(
            metric=item.get("metric", ""),
            description=item.get("description", ""),
            type=item.get("type", "shell_interaction"),
            input_files=item.get("input_files"),
            expected_output_files=item.get("expected_output_files"),
            expected_output=item.get("expected_output", ""),
            testcases=item.get("testcases", []),
        )
        for item in data
    ]


def load_prd_content(task: PRDBenchTask) -> str:
    """Load the PRD.md content for a task.

    Args:
        task: The PRDBench task.

    Returns:
        PRD markdown string, or empty if not found.
    """
    path = Path(task.prd_path)
    if not path.exists():
        logger.warning("prdbench.prd_not_found", path=str(path))
        return ""
    return path.read_text(encoding="utf-8")
