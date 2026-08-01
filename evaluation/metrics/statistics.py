"""Shared statistical utilities for component-level evaluation.

Provides confidence-interval estimation, minimum sample-size checks, and metric
saturation detection. Uses only the standard library ``math`` module so the
evaluation harness has no scientific-computing dependency (no scipy/numpy).

All confidence intervals are two-sided at the given confidence level (default
95%). Proportions use the Wilson score interval (well-behaved for small ``n``
and extreme ``p``); continuous means use a normal/t approximation.
"""

from __future__ import annotations

import math

# z critical values for common two-sided confidence levels.
_Z_BY_CONFIDENCE: dict[float, float] = {
    0.80: 1.2815515594,
    0.90: 1.6448536270,
    0.95: 1.9599639845,
    0.98: 2.3263478740,
    0.99: 2.5758293035,
}

DEFAULT_CONFIDENCE = 0.95
SATURATION_THRESHOLD = 0.95

# Two-sided 95% t critical values for n = 2..30 (n-1 degrees of freedom).
# Beyond 30 the normal approximation (z = 1.96) is within 3% of the t value.
_T95_BY_N: dict[int, float] = {
    2: 12.706, 3: 4.303, 4: 3.182, 5: 2.776, 6: 2.571, 7: 2.447, 8: 2.365,
    9: 2.306, 10: 2.262, 11: 2.228, 12: 2.201, 13: 2.179, 14: 2.160, 15: 2.145,
    16: 2.131, 17: 2.120, 18: 2.110, 19: 2.101, 20: 2.093, 21: 2.086, 22: 2.080,
    23: 2.074, 24: 2.069, 25: 2.064, 26: 2.060, 27: 2.056, 28: 2.052, 29: 2.048,
    30: 2.045,
}


def z_for_confidence(confidence: float = DEFAULT_CONFIDENCE) -> float:
    """Return the two-sided z critical value for a confidence level.

    Falls back to an inverse-normal approximation when the level is not one of
    the tabulated values.
    """
    if confidence in _Z_BY_CONFIDENCE:
        return _Z_BY_CONFIDENCE[confidence]
    return _inverse_normal_cdf(1.0 - (1.0 - confidence) / 2.0)


def _inverse_normal_cdf(p: float) -> float:
    """Acklam's rational approximation of the standard-normal quantile."""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")
    a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
         1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00]
    b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
         6.680131188771972e01, -1.328068155288572e01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
         -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00,
         3.754408661907416e00]
    p_low = 0.02425
    p_high = 1.0 - p_low
    if p < p_low:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    if p <= p_high:
        q = p - 0.5
        r = q * q
        return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
               (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
        ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)


def wilson_ci(
    successes: int, n: int, confidence: float = DEFAULT_CONFIDENCE
) -> tuple[float, float]:
    """Wilson score confidence interval for a binomial proportion.

    Args:
        successes: Number of successes (``0 <= successes <= n``).
        n: Number of trials.
        confidence: Two-sided confidence level.

    Returns:
        ``(ci_low, ci_high)`` clamped to ``[0, 1]``. For ``n == 0`` returns
        ``(0.0, 1.0)`` (no information).
    """
    if n <= 0:
        return 0.0, 1.0
    if successes < 0 or successes > n:
        raise ValueError("successes must be within [0, n]")
    z = z_for_confidence(confidence)
    p = successes / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    margin = (z * math.sqrt((p * (1 - p) + z2 / (4 * n)) / n)) / denom
    return max(0.0, center - margin), min(1.0, center + margin)


def proportion_ci(
    successes: int, n: int, confidence: float = DEFAULT_CONFIDENCE
) -> tuple[float, float]:
    """Alias for :func:`wilson_ci` (proportion confidence interval)."""
    return wilson_ci(successes, n, confidence)


def mean_ci(
    values: list[float] | tuple[float, ...], confidence: float = DEFAULT_CONFIDENCE
) -> tuple[float, float, float]:
    """Confidence interval for the mean of samples.

    Uses the t distribution for small samples (n <= 30, tabulated at the 95%
    level) and the normal approximation otherwise, so small-bucket CIs are not
    systematically too narrow.

    Args:
        values: The observed sample values.
        confidence: Two-sided confidence level.

    Returns:
        ``(mean, ci_low, ci_high)``. For a single sample the interval collapses
        to the point estimate; for an empty input returns ``(0.0, 0.0, 0.0)``.
    """
    n = len(values)
    if n == 0:
        return 0.0, 0.0, 0.0
    mean = sum(values) / n
    if n == 1:
        return mean, mean, mean
    variance = sum((v - mean) ** 2 for v in values) / (n - 1)
    std_err = math.sqrt(variance / n)
    if confidence == DEFAULT_CONFIDENCE and n <= 30:
        critical = _T95_BY_N.get(n, z_for_confidence(confidence))
    else:
        critical = z_for_confidence(confidence)
    return mean, mean - critical * std_err, mean + critical * std_err


def check_saturation(value: float, threshold: float = SATURATION_THRESHOLD) -> bool:
    """Return ``True`` when a metric is saturated (``>= threshold``).

    A saturated metric (default ``>= 0.95``) has too little headroom to be a
    credible signal; callers should escalate data difficulty rather than
    trusting relative-gain conclusions built on it.
    """
    return value >= threshold


def min_sample_size(
    margin_of_error: float = 0.1,
    confidence: float = DEFAULT_CONFIDENCE,
    p: float = 0.5,
) -> int:
    """Minimum trials for a binomial proportion at a target margin of error.

    Uses the normal approximation ``n = z^2 p(1-p) / e^2`` (worst case at
    ``p = 0.5``). Useful for validating that a dataset is large enough to make
    a claimed precision meaningful.
    """
    if not 0.0 < margin_of_error < 1.0:
        raise ValueError("margin_of_error must be in (0, 1)")
    z = z_for_confidence(confidence)
    return math.ceil((z * z * p * (1 - p)) / (margin_of_error * margin_of_error))


def has_sufficient_samples(
    n: int, margin_of_error: float = 0.1, confidence: float = DEFAULT_CONFIDENCE
) -> bool:
    """Whether ``n`` meets the binomial sample-size lower bound."""
    return n >= min_sample_size(margin_of_error, confidence)
