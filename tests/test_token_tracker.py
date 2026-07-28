"""Tests for TokenTracker service."""

from unittest.mock import patch

import pytest

from mini_opencode.services.token_tracker import TokenTracker, TokenUsage, get_token_tracker


class TestTokenUsage:
    def test_defaults(self) -> None:
        u = TokenUsage()
        assert u.input_tokens == 0
        assert u.output_tokens == 0
        assert u.total_tokens == 0

    def test_iadd(self) -> None:
        a = TokenUsage(input_tokens=10, output_tokens=5, total_tokens=15)
        b = TokenUsage(input_tokens=20, output_tokens=10, total_tokens=30)
        a += b
        assert a.input_tokens == 30
        assert a.output_tokens == 15
        assert a.total_tokens == 45


class TestTokenTracker:
    @pytest.fixture
    def tracker(self) -> TokenTracker:
        """Fresh tracker with config overrides disabled."""
        with patch(
            "mini_opencode.services.token_tracker.get_config_section",
            return_value=None,
        ):
            return TokenTracker()

    def test_record_usage(self, tracker: TokenTracker) -> None:
        tracker.record_usage(
            {"input_tokens": 100, "output_tokens": 50, "total_tokens": 150},
            model_name="deepseek-chat",
        )
        summary = tracker.get_summary()
        assert summary["input_tokens"] == 100
        assert summary["output_tokens"] == 50
        assert summary["total_tokens"] == 150
        assert summary["turns"] == 1
        assert summary["model"] == "deepseek-chat"

    def test_cumulative_recording(self, tracker: TokenTracker) -> None:
        for _ in range(3):
            tracker.record_usage(
                {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
            )
        summary = tracker.get_summary()
        assert summary["input_tokens"] == 30
        assert summary["output_tokens"] == 15
        assert summary["total_tokens"] == 45
        assert summary["turns"] == 3

    def test_estimate_cost_known_model(self, tracker: TokenTracker) -> None:
        tracker.record_usage(
            {"input_tokens": 1000, "output_tokens": 1000, "total_tokens": 2000},
            model_name="deepseek-chat",
        )
        cost = tracker.estimate_cost()
        # deepseek-chat: input 0.00014/1k, output 0.00028/1k
        expected = (1000 / 1000) * 0.00014 + (1000 / 1000) * 0.00028
        assert abs(cost - expected) < 1e-8

    def test_estimate_cost_unknown_model(self, tracker: TokenTracker) -> None:
        tracker.record_usage(
            {"input_tokens": 1000, "output_tokens": 1000, "total_tokens": 2000},
            model_name="unknown-model-xyz",
        )
        assert tracker.estimate_cost() == 0.0

    def test_context_window_usage(self, tracker: TokenTracker) -> None:
        tracker.record_usage(
            {"input_tokens": 32768, "output_tokens": 0, "total_tokens": 32768},
            model_name="deepseek-chat",
        )
        with patch(
            "mini_opencode.services.token_tracker.resolve_context_window_optional",
            return_value=65536,
        ):
            usage = tracker.get_context_window_usage()
        assert usage is not None
        assert abs(usage - 0.5) < 0.01

    def test_context_window_unknown_model(self, tracker: TokenTracker) -> None:
        tracker.record_usage(
            {"input_tokens": 100, "output_tokens": 0, "total_tokens": 100},
            model_name="unknown-model",
        )
        with patch(
            "mini_opencode.services.token_tracker.resolve_context_window_optional",
            return_value=None,
        ):
            assert tracker.get_context_window_usage() is None

    def test_should_warn_context(self, tracker: TokenTracker) -> None:
        # window = 65536, threshold = 0.8 → warn at 52428
        tracker.record_usage(
            {"input_tokens": 53000, "output_tokens": 0, "total_tokens": 53000},
            model_name="deepseek-chat",
        )
        with patch(
            "mini_opencode.services.token_tracker.resolve_context_window_optional",
            return_value=65536,
        ):
            assert tracker.should_warn_context() is True
            # Second call should not warn again
            assert tracker.should_warn_context() is False

    def test_should_warn_below_threshold(self, tracker: TokenTracker) -> None:
        tracker.record_usage(
            {"input_tokens": 10000, "output_tokens": 0, "total_tokens": 10000},
            model_name="deepseek-chat",
        )
        with patch(
            "mini_opencode.services.token_tracker.resolve_context_window_optional",
            return_value=65536,
        ):
            assert tracker.should_warn_context() is False

    def test_reset(self, tracker: TokenTracker) -> None:
        tracker.record_usage(
            {"input_tokens": 100, "output_tokens": 50, "total_tokens": 150}
        )
        tracker.reset()
        summary = tracker.get_summary()
        assert summary["total_tokens"] == 0
        assert summary["turns"] == 0
        assert summary["model"] == ""

    def test_disabled_via_config(self) -> None:
        with patch(
            "mini_opencode.services.token_tracker.get_config_section",
            return_value={"enabled": False},
        ):
            tracker = TokenTracker()
            tracker.record_usage(
                {"input_tokens": 1000, "output_tokens": 1000, "total_tokens": 2000}
            )
            assert tracker.get_summary()["total_tokens"] == 0

    def test_get_summary_keys(self, tracker: TokenTracker) -> None:
        summary = tracker.get_summary()
        expected_keys = {
            "input_tokens", "output_tokens", "total_tokens",
            "turns", "estimated_cost_usd", "model", "context_usage_pct",
        }
        assert set(summary.keys()) == expected_keys


class TestSingleton:
    def test_get_token_tracker_returns_same_instance(self) -> None:
        import mini_opencode.services.token_tracker as mod

        mod._instance = None  # Reset singleton
        a = get_token_tracker()
        b = get_token_tracker()
        assert a is b
        mod._instance = None  # Clean up
