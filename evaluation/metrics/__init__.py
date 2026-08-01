"""Evaluation metrics — shared statistics and unified result schema.

Public API used across the component-level evaluation scripts::

    from evaluation.metrics import wilson_ci, check_saturation
    from evaluation.metrics import build_report, write_report, PILLARS_DIR
"""

from evaluation.metrics.report_schema import (
    DEFAULT_MODEL,
    OCTO_RESULTS_DIR,
    PILLARS_DIR,
    PRDBENCH_RESULTS_DIR,
    RESULTS_DIR,
    build_report,
    is_valid_report,
    mean_metric,
    proportion_metric,
    validate_report,
    write_report,
)
from evaluation.metrics.statistics import (
    SATURATION_THRESHOLD,
    check_saturation,
    has_sufficient_samples,
    mean_ci,
    min_sample_size,
    proportion_ci,
    wilson_ci,
    z_for_confidence,
)
from evaluation.metrics.splits import (
    DEFAULT_HOLDOUT_FRAC,
    assign_split,
    filter_split,
    split_counts,
)

__all__ = [
    # statistics
    "wilson_ci",
    "proportion_ci",
    "mean_ci",
    "check_saturation",
    "min_sample_size",
    "has_sufficient_samples",
    "z_for_confidence",
    "SATURATION_THRESHOLD",
    # report schema
    "build_report",
    "write_report",
    "validate_report",
    "is_valid_report",
    "proportion_metric",
    "mean_metric",
    "DEFAULT_MODEL",
    "RESULTS_DIR",
    "PILLARS_DIR",
    "OCTO_RESULTS_DIR",
    "PRDBENCH_RESULTS_DIR",
    # splits
    "assign_split",
    "filter_split",
    "split_counts",
    "DEFAULT_HOLDOUT_FRAC",
]
