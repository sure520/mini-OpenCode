"""L1 offline unit tests for evaluation statistics utilities (plan step 0-3)."""

from __future__ import annotations

import math

from evaluation.metrics.statistics import (
    check_saturation,
    has_sufficient_samples,
    mean_ci,
    min_sample_size,
    proportion_ci,
    wilson_ci,
    z_for_confidence,
)


class TestWilsonCI:
    def test_n_zero_returns_full_interval(self):
        low, high = wilson_ci(0, 0)
        assert (low, high) == (0.0, 1.0)

    def test_n_one_all_success(self):
        low, high = wilson_ci(1, 1)
        assert 0.0 <= low <= high <= 1.0
        assert high == 1.0 or math.isclose(high, 1.0)
        assert low > 0.0  # Wilson keeps a lower bound above 0 for p=1

    def test_n_one_all_failure(self):
        low, high = wilson_ci(0, 1)
        assert low == 0.0 or math.isclose(low, 0.0)
        assert high < 1.0

    def test_p_zero_bounds(self):
        low, high = wilson_ci(0, 50)
        assert low == 0.0
        assert 0.0 < high < 0.2

    def test_p_one_bounds(self):
        low, high = wilson_ci(50, 50)
        assert high == 1.0
        assert 0.8 < low < 1.0

    def test_half_is_symmetric_around_center(self):
        low, high = wilson_ci(50, 100)
        assert low < 0.5 < high
        assert math.isclose((low + high) / 2, 0.5, abs_tol=0.02)

    def test_interval_shrinks_with_n(self):
        _, small_high = wilson_ci(5, 10)
        small_low, _ = wilson_ci(5, 10)
        wide = small_high - small_low
        big_low, big_high = wilson_ci(500, 1000)
        assert (big_high - big_low) < wide

    def test_proportion_ci_alias(self):
        assert proportion_ci(3, 10) == wilson_ci(3, 10)


class TestMeanCI:
    def test_empty(self):
        assert mean_ci([]) == (0.0, 0.0, 0.0)

    def test_single_collapses(self):
        mean, low, high = mean_ci([0.4])
        assert mean == low == high == 0.4

    def test_multiple(self):
        mean, low, high = mean_ci([0.2, 0.4, 0.6, 0.8])
        assert math.isclose(mean, 0.5)
        assert low < mean < high

    def test_zero_variance(self):
        mean, low, high = mean_ci([0.5, 0.5, 0.5])
        assert mean == 0.5
        assert math.isclose(low, 0.5) and math.isclose(high, 0.5)


class TestSaturation:
    def test_saturated_at_threshold(self):
        assert check_saturation(0.95) is True

    def test_above_threshold(self):
        assert check_saturation(1.0) is True

    def test_below_threshold(self):
        assert check_saturation(0.949) is False

    def test_custom_threshold(self):
        assert check_saturation(0.9, threshold=0.9) is True
        assert check_saturation(0.89, threshold=0.9) is False


class TestSampleSize:
    def test_min_sample_size_default(self):
        # 95% CI, 10pp margin, worst case p=0.5 -> ~96 samples.
        assert min_sample_size(0.1, 0.95) == 97 or min_sample_size(0.1, 0.95) == 96

    def test_tighter_margin_needs_more(self):
        assert min_sample_size(0.05) > min_sample_size(0.1)

    def test_has_sufficient_samples(self):
        assert has_sufficient_samples(200, 0.1) is True
        assert has_sufficient_samples(10, 0.1) is False


class TestZForConfidence:
    def test_tabulated(self):
        assert math.isclose(z_for_confidence(0.95), 1.9599639845, abs_tol=1e-6)

    def test_interpolated(self):
        z = z_for_confidence(0.975)
        assert 1.9 < z < 2.4
