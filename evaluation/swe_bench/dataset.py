"""SWE-bench Verified dataset loader and subset selector.

Reads the SWE-bench Verified parquet file, converts rows to
:class:`SWEBenchInstance` objects, and provides phase-based subset
selection for quick verification (5 instances) or full evaluation (25
instances).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import structlog

from evaluation.swe_bench.models import SWEBenchInstance

logger = structlog.get_logger(__name__)

# Default path to the downloaded SWE-bench Verified parquet file.
DEFAULT_PARQUET = (
    Path(__file__).resolve().parent.parent
    / "datasets"
    / "external"
    / "SWE-bench_Verified"
    / "data"
    / "test-00000-of-00001.parquet"
)

# Repositories ordered by size (smallest first) for subset selection.
# These are the 5 smallest repos in SWE-bench Verified.
TARGET_REPOS: list[str] = [
    "pallets/flask",      # 1 instance
    "mwaskom/seaborn",    # 2 instances
    "psf/requests",       # 8 instances
    "pylint-dev/pylint",  # 10 instances
    "pytest-dev/pytest",  # 19 instances
]

# Per-repo quotas for the "verify" phase (5 instances total).
VERIFY_QUOTAS: dict[str, int] = {
    "pallets/flask": 1,
    "mwaskom/seaborn": 1,
    "psf/requests": 2,
    "pytest-dev/pytest": 1,
}

# Per-repo quotas for the "full" phase (25 instances total).
FULL_QUOTAS: dict[str, int] = {
    "pallets/flask": 1,
    "mwaskom/seaborn": 2,
    "psf/requests": 8,
    "pylint-dev/pylint": 7,
    "pytest-dev/pytest": 7,
}


def load_swe_bench(parquet_path: str | Path | None = None) -> list[SWEBenchInstance]:
    """Load all instances from the SWE-bench Verified parquet file.

    Args:
        parquet_path: Path to the ``.parquet`` file. Defaults to
            :data:`DEFAULT_PARQUET`.

    Returns:
        A list of :class:`SWEBenchInstance` objects (500 for Verified).

    Raises:
        FileNotFoundError: If the parquet file does not exist.
        ImportError: If ``pandas`` is not installed.
    """
    path = Path(parquet_path) if parquet_path else DEFAULT_PARQUET
    if not path.exists():
        raise FileNotFoundError(f"SWE-bench parquet not found: {path}")

    import pandas as pd

    df = pd.read_parquet(path)
    instances: list[SWEBenchInstance] = []

    for _, row in df.iterrows():
        row_dict: dict[str, Any] = row.to_dict()
        try:
            instances.append(SWEBenchInstance.from_dict(row_dict))
        except (KeyError, ValueError) as e:
            logger.warning(
                "swe_bench.skip_row",
                instance_id=row_dict.get("instance_id", "?"),
                error=str(e),
            )

    logger.info(
        "swe_bench.dataset_loaded",
        path=str(path),
        total=len(instances),
    )
    return instances


def select_subset(
    instances: list[SWEBenchInstance],
    phase: str = "verify",
) -> list[SWEBenchInstance]:
    """Select a subset of instances for evaluation.

    Two phases are supported:

    - ``"verify"``: 5 instances, all ``<15 min fix`` difficulty, from
      the 4 smallest repos. Used for quick pipeline verification.
    - ``"full"``: 25 instances, including ``<15 min fix`` and
      ``15 min - 1 hour`` difficulties, covering all 5 target repos.

    Args:
        instances: The full list of SWE-bench instances.
        phase: Either ``"verify"`` or ``"full"``.

    Returns:
        A list of selected :class:`SWEBenchInstance` objects.
    """
    if phase == "verify":
        quotas = VERIFY_QUOTAS
        allowed_difficulties = {"<15 min fix"}
    elif phase == "full":
        quotas = FULL_QUOTAS
        allowed_difficulties = {"<15 min fix", "15 min - 1 hour"}
    else:
        raise ValueError(f"Unknown phase: {phase!r}. Use 'verify' or 'full'.")

    selected: list[SWEBenchInstance] = []
    seen_repos: dict[str, int] = {repo: 0 for repo in quotas}

    # Sort by difficulty to prefer easier instances first.
    difficulty_order = {"<15 minfix": 0, "<15 min fix": 0, "15 min - 1 hour": 1}
    sorted_instances = sorted(
        instances,
        key=lambda i: difficulty_order.get(i.difficulty, 99),
    )

    for inst in sorted_instances:
        repo = inst.repo
        if repo not in quotas:
            continue
        if inst.difficulty not in allowed_difficulties:
            continue
        if seen_repos[repo] >= quotas[repo]:
            continue

        selected.append(inst)
        seen_repos[repo] += 1

    # Fill remaining slots from any target repo if quotas weren't met.
    total_quota = sum(quotas.values())
    if len(selected) < total_quota:
        for inst in sorted_instances:
            if len(selected) >= total_quota:
                break
            if inst in selected:
                continue
            if inst.repo in quotas and inst.difficulty in allowed_difficulties:
                selected.append(inst)

    logger.info(
        "swe_bench.subset_selected",
        phase=phase,
        selected=len(selected),
        repos={r: c for r, c in seen_repos.items() if c > 0},
    )
    return selected
