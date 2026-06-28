"""OctoCodingBench dataset loader.

Loads tasks from the OctoCodingBench JSONL file. Each line is a JSON object
containing instance_id, user_query, system_prompt, checklist, Docker image,
and workspace path.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import structlog

from evaluation.octo_codingbench.models import OctoCodingBenchTask

logger = structlog.get_logger(__name__)

# Default path to the downloaded OctoCodingBench dataset.
DEFAULT_JSONL = (
    Path(__file__).resolve().parent.parent
    / "datasets"
    / "external"
    / "OctoCodingBench"
    / "OctoCodingBench.jsonl"
)

# Small subset for quick pipeline verification (first 3 instances).
VERIFY_COUNT = 3


def load_octo_codingbench(
    jsonl_path: str | Path | None = None,
) -> list[OctoCodingBenchTask]:
    """Load all OctoCodingBench tasks from JSONL.

    Args:
        jsonl_path: Path to the ``.jsonl`` file.

    Returns:
        List of :class:`OctoCodingBenchTask` objects.

    Raises:
        FileNotFoundError: If the JSONL file does not exist.
    """
    path = Path(jsonl_path) if jsonl_path else DEFAULT_JSONL
    if not path.exists():
        raise FileNotFoundError(f"OctoCodingBench JSONL not found: {path}")

    tasks: list[OctoCodingBenchTask] = []
    with open(path, "r", encoding="utf-8") as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                task = OctoCodingBenchTask.from_dict(data)
                tasks.append(task)
            except (json.JSONDecodeError, KeyError, ValueError) as e:
                logger.warning(
                    "octo_codingbench.skip_line",
                    line=line_num,
                    error=str(e),
                )

    logger.info(
        "octo_codingbench.loaded",
        path=str(path),
        total=len(tasks),
    )
    return tasks


def select_subset(
    tasks: list[OctoCodingBenchTask],
    phase: str = "verify",
    instance_ids: list[str] | None = None,
    count: int | None = None,
) -> list[OctoCodingBenchTask]:
    """Select a subset of tasks for evaluation.

    Args:
        tasks: Full list of tasks.
        phase: ``"verify"`` (3 tasks) or ``"full"`` (all).
        instance_ids: Explicit list of instance IDs to select.
        count: Select first N tasks.

    Returns:
        Selected subset of tasks.
    """
    if instance_ids:
        return [t for t in tasks if t.instance_id in instance_ids]

    if count is not None:
        return tasks[:count]

    if phase == "verify":
        return tasks[:VERIFY_COUNT]
    elif phase == "full":
        return tasks
    else:
        raise ValueError(f"Unknown phase: {phase!r}. Use 'verify' or 'full'.")


def get_unique_images(tasks: list[OctoCodingBenchTask]) -> list[str]:
    """Extract unique Docker image names from tasks.

    Args:
        tasks: List of tasks.

    Returns:
        Sorted list of unique Docker image names.
    """
    images = {t.image for t in tasks if t.image}
    return sorted(images)
