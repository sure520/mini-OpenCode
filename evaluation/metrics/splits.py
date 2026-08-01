"""Deterministic dev / holdout dataset splitting for anti-overfitting.

Optimization iterations may only observe the **dev** split; the **holdout**
split is reserved for post-optimization generalization checks and is where the
target-line acceptance is measured (task anti-overfitting constraint).

Assignment is a pure function of a stable per-item key (hashed), so the split is
reproducible across runs and machines without storing a manifest, and adding new
items never reshuffles existing ones.
"""

from __future__ import annotations

import hashlib
from typing import Any, Callable, Iterable

Split = str  # "dev" | "holdout" | "all"

DEFAULT_HOLDOUT_FRAC = 0.5
_SEED = "p4-split-v1"
_BUCKETS = 10_000


def assign_split(key: str, holdout_frac: float = DEFAULT_HOLDOUT_FRAC) -> Split:
    """Assign a stable item key to ``dev`` or ``holdout``.

    Args:
        key: A stable identifier for the item (id or canonical text).
        holdout_frac: Fraction routed to the holdout split.

    Returns:
        ``"holdout"`` or ``"dev"``.
    """
    digest = hashlib.md5(f"{_SEED}:{key}".encode("utf-8")).hexdigest()
    bucket = int(digest, 16) % _BUCKETS
    return "holdout" if bucket < holdout_frac * _BUCKETS else "dev"


def filter_split(
    items: Iterable[Any],
    key_fn: Callable[[Any], str],
    split: Split,
    holdout_frac: float = DEFAULT_HOLDOUT_FRAC,
) -> list[Any]:
    """Filter items to a split (``all`` returns everything unchanged).

    Args:
        items: The items to filter.
        key_fn: Extracts a stable string key from an item.
        split: ``dev`` / ``holdout`` / ``all``.
        holdout_frac: Fraction routed to holdout.

    Returns:
        The items belonging to the requested split.
    """
    seq = list(items)
    if split == "all":
        return seq
    if split not in ("dev", "holdout"):
        raise ValueError(f"unknown split: {split}")
    return [it for it in seq if assign_split(key_fn(it), holdout_frac) == split]


def split_counts(
    items: Iterable[Any],
    key_fn: Callable[[Any], str],
    holdout_frac: float = DEFAULT_HOLDOUT_FRAC,
) -> dict[str, int]:
    """Return ``{"dev": n, "holdout": m}`` counts for a dataset."""
    dev = holdout = 0
    for it in items:
        if assign_split(key_fn(it), holdout_frac) == "holdout":
            holdout += 1
        else:
            dev += 1
    return {"dev": dev, "holdout": holdout}
