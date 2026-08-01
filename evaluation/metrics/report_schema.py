"""Unified result schema and output-path constants for evaluation results.

Every component evaluation writes a JSON report conforming to :func:`build_report`
so downstream tooling (report generator, regression gate) can read a single
shape. The schema mandates sample counts, per-metric confidence intervals, and a
saturation flag — no "bare percentage without a sample size" is permitted.

Output paths are centralised here (plan step 0-4): all pillar scripts and the
octo/prdbench runners write under ``evaluation/evaluation_results/`` rather than
the legacy repo-root ``evaluation_results/``.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from evaluation.metrics.statistics import (
    SATURATION_THRESHOLD,
    check_saturation,
    mean_ci,
    wilson_ci,
)

# --- Centralised output paths ---------------------------------------------

_EVAL_PACKAGE_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = _EVAL_PACKAGE_ROOT / "evaluation_results"
PILLARS_DIR = RESULTS_DIR / "pillars"
OCTO_RESULTS_DIR = RESULTS_DIR / "octo_codingbench"
PRDBENCH_RESULTS_DIR = RESULTS_DIR / "prdbench"

DEFAULT_MODEL = "deepseek-v4-flash"

# Required top-level keys for a conforming report.
_REQUIRED_KEYS = ("pillar", "timestamp", "model", "n_samples", "metrics", "saturated")
# Required keys inside each metric entry.
_REQUIRED_METRIC_KEYS = ("value", "ci_low", "ci_high", "n", "saturated")


def proportion_metric(
    successes: int, n: int, saturation_threshold: float = SATURATION_THRESHOLD
) -> dict[str, Any]:
    """Build a metric entry for a binomial proportion (value + Wilson CI).

    Args:
        successes: Number of positive outcomes.
        n: Number of trials.
        saturation_threshold: Value at/above which the metric is flagged
            saturated.

    Returns:
        A metric dict with ``value``, ``ci_low``, ``ci_high``, ``n`` and
        ``saturated``.
    """
    value = successes / n if n else 0.0
    ci_low, ci_high = wilson_ci(successes, n)
    return {
        "value": value,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "n": n,
        "saturated": check_saturation(value, saturation_threshold),
    }


def mean_metric(
    values: list[float] | tuple[float, ...],
    saturation_threshold: float | None = None,
) -> dict[str, Any]:
    """Build a metric entry for the mean of continuous samples (+ normal CI).

    Args:
        values: The per-sample observations.
        saturation_threshold: Optional threshold; when ``None`` the entry is
            never flagged saturated (continuous metrics such as token savings
            have no natural ``[0, 1]`` ceiling).

    Returns:
        A metric dict with ``value``, ``ci_low``, ``ci_high``, ``n`` and
        ``saturated``.
    """
    mean, ci_low, ci_high = mean_ci(list(values))
    saturated = (
        check_saturation(mean, saturation_threshold)
        if saturation_threshold is not None
        else False
    )
    return {
        "value": mean,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "n": len(values),
        "saturated": saturated,
    }


def build_report(
    pillar: str,
    metrics: dict[str, dict[str, Any]],
    n_samples: int,
    *,
    model: str = DEFAULT_MODEL,
    thresholds: dict[str, Any] | None = None,
    stratified: dict[str, Any] | None = None,
    passed: bool | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble a schema-conforming evaluation report.

    Args:
        pillar: Component identifier (e.g. ``tool_calling`` / ``intent``).
        metrics: Mapping of metric name -> metric entry (use
            :func:`proportion_metric` / :func:`mean_metric`).
        n_samples: Total number of samples the report is based on.
        model: LLM model spec used for any LLM calls in this run.
        thresholds: Optional acceptance thresholds.
        stratified: Optional stratified breakdown (per tier / bucket / category).
        passed: Optional overall pass flag.
        extra: Additional top-level fields to merge in.

    Returns:
        The report dict. The top-level ``saturated`` flag is the OR of every
        metric's saturation flag.
    """
    top_saturated = any(m.get("saturated", False) for m in metrics.values())
    report: dict[str, Any] = {
        "pillar": pillar,
        "timestamp": datetime.now().isoformat(),
        "model": model,
        "n_samples": n_samples,
        "metrics": metrics,
        "saturated": top_saturated,
    }
    if thresholds is not None:
        report["thresholds"] = thresholds
    if stratified is not None:
        report["stratified"] = stratified
    if passed is not None:
        report["passed"] = passed
    if extra:
        report.update(extra)
    return report


def validate_report(report: dict[str, Any]) -> list[str]:
    """Validate a report against the schema.

    Args:
        report: The report dict to check.

    Returns:
        A list of human-readable problems; empty when the report conforms.
    """
    problems: list[str] = []
    for key in _REQUIRED_KEYS:
        if key not in report:
            problems.append(f"missing top-level key: {key}")

    metrics = report.get("metrics")
    if not isinstance(metrics, dict):
        problems.append("metrics must be a dict")
        return problems
    if not metrics:
        problems.append("metrics is empty")

    for name, entry in metrics.items():
        if not isinstance(entry, dict):
            problems.append(f"metric '{name}' is not a dict")
            continue
        for mkey in _REQUIRED_METRIC_KEYS:
            if mkey not in entry:
                problems.append(f"metric '{name}' missing key: {mkey}")
        low, high = entry.get("ci_low"), entry.get("ci_high")
        if isinstance(low, (int, float)) and isinstance(high, (int, float)) and low > high:
            problems.append(f"metric '{name}' has ci_low > ci_high")
    return problems


def is_valid_report(report: dict[str, Any]) -> bool:
    """Return ``True`` when the report conforms to the schema."""
    return not validate_report(report)


def write_report(
    report: dict[str, Any],
    prefix: str,
    out_dir: Path = PILLARS_DIR,
) -> Path:
    """Persist a report as ``{prefix}_{YYYYmmdd_HHMMSS}.json``.

    Args:
        report: The report dict (should conform to the schema).
        prefix: File-name prefix (e.g. ``tool_calling``).
        out_dir: Target directory (defaults to the pillars results dir).

    Returns:
        The path written.
    """
    import json

    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = out_dir / f"{prefix}_{ts}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path
