"""Token usage tracking and cost estimation service.

Tracks cumulative token consumption per session and provides
cost estimates based on model pricing. Designed as a lightweight
singleton with zero external dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog

from mini_opencode.config import get_config_section

logger = structlog.get_logger()

# Default pricing per 1K tokens (USD) — updated 2026-06
_DEFAULT_PRICES: dict[str, dict[str, float]] = {
    "deepseek-chat": {"input_per_1k": 0.00014, "output_per_1k": 0.00028},
    "deepseek/deepseek-chat": {"input_per_1k": 0.00014, "output_per_1k": 0.00028},
    "deepseek-reasoner": {"input_per_1k": 0.00055, "output_per_1k": 0.00219},
    "openai/kimi-k2.5": {"input_per_1k": 0.00060, "output_per_1k": 0.00240},
    "openai/kimi-vl": {"input_per_1k": 0.00060, "output_per_1k": 0.00240},
    "openai/qwen-vl-max": {"input_per_1k": 0.00080, "output_per_1k": 0.00200},
    "openai/qwen3.5-plus": {"input_per_1k": 0.00040, "output_per_1k": 0.00120},
}

# Default context window sizes per model
_DEFAULT_CONTEXT_WINDOWS: dict[str, int] = {
    "deepseek-chat": 65536,
    "deepseek/deepseek-chat": 65536,
    "deepseek-reasoner": 65536,
    "openai/kimi-k2.5": 131072,
    "openai/kimi-vl": 131072,
    "openai/qwen-vl-max": 32768,
    "openai/qwen3.5-plus": 131072,
}


@dataclass
class TokenUsage:
    """Cumulative token usage counters."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0

    def __iadd__(self, other: TokenUsage) -> TokenUsage:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.total_tokens += other.total_tokens
        return self


class TokenTracker:
    """Track cumulative token usage and estimated cost per session.

    Usage::

        tracker = get_token_tracker()
        tracker.record_usage(message.usage_metadata)
        summary = tracker.get_summary()
    """

    def __init__(self) -> None:
        self._session_usage = TokenUsage()
        self._turn_count: int = 0
        self._last_model: str = ""
        self._warned: bool = False
        self._prices = dict(_DEFAULT_PRICES)
        self._context_windows = dict(_DEFAULT_CONTEXT_WINDOWS)
        self._load_config_overrides()

    def _load_config_overrides(self) -> None:
        """Load price overrides from config.yaml token_tracking section."""
        config = get_config_section(["token_tracking"])
        if not isinstance(config, dict):
            return
        overrides = config.get("price_overrides")
        if isinstance(overrides, dict):
            for model_name, pricing in overrides.items():
                if isinstance(pricing, dict):
                    self._prices[model_name] = {
                        "input_per_1k": float(pricing.get("input_per_1k", 0)),
                        "output_per_1k": float(pricing.get("output_per_1k", 0)),
                    }

    @property
    def enabled(self) -> bool:
        """Check if token tracking is enabled in config."""
        config = get_config_section(["token_tracking"])
        if isinstance(config, dict):
            return bool(config.get("enabled", True))
        return True  # Enabled by default

    @property
    def warn_threshold(self) -> float:
        """Threshold (0-1) at which to warn about context window usage."""
        config = get_config_section(["token_tracking"])
        if isinstance(config, dict):
            return float(config.get("warn_threshold", 0.8))
        return 0.8

    def record_usage(
        self,
        usage_metadata: dict[str, Any],
        model_name: str = "",
    ) -> None:
        """Record token usage from an AIMessage's usage_metadata.

        Args:
            usage_metadata: Dict with keys like ``input_tokens``,
                ``output_tokens``, ``total_tokens``.
            model_name: The model that produced this response (for pricing).
        """
        if not self.enabled:
            return

        incoming = TokenUsage(
            input_tokens=int(usage_metadata.get("input_tokens", 0)),
            output_tokens=int(usage_metadata.get("output_tokens", 0)),
            total_tokens=int(usage_metadata.get("total_tokens", 0)),
        )
        self._session_usage += incoming
        self._turn_count += 1
        if model_name:
            self._last_model = model_name

        logger.debug(
            "token_usage_recorded",
            turn=self._turn_count,
            turn_input=incoming.input_tokens,
            turn_output=incoming.output_tokens,
            session_total=self._session_usage.total_tokens,
        )

    def estimate_cost(self, model_name: str | None = None) -> float:
        """Estimate the cumulative cost in USD.

        Args:
            model_name: Model to use for pricing. Defaults to last used model.

        Returns:
            Estimated cost in USD.
        """
        name = model_name or self._last_model
        pricing = self._prices.get(name)
        if not pricing:
            return 0.0

        input_cost = (self._session_usage.input_tokens / 1000) * pricing["input_per_1k"]
        output_cost = (self._session_usage.output_tokens / 1000) * pricing["output_per_1k"]
        return round(input_cost + output_cost, 6)

    def get_context_window_usage(self, model_name: str | None = None) -> float | None:
        """Return the fraction of context window used (0.0–1.0), or None if unknown.

        Args:
            model_name: Model to check. Defaults to last used model.
        """
        name = model_name or self._last_model
        window = self._context_windows.get(name)
        if not window or window <= 0:
            return None
        return self._session_usage.total_tokens / window

    def should_warn_context(self, model_name: str | None = None) -> bool:
        """Return True if context usage exceeds the warning threshold."""
        if self._warned:
            return False
        usage = self.get_context_window_usage(model_name)
        if usage is not None and usage >= self.warn_threshold:
            self._warned = True
            return True
        return False

    def get_summary(self) -> dict[str, Any]:
        """Get a summary of session token usage.

        Returns:
            Dict with keys: input_tokens, output_tokens, total_tokens,
            turns, estimated_cost_usd, model, context_usage_pct.
        """
        cost = self.estimate_cost()
        ctx = self.get_context_window_usage()
        return {
            "input_tokens": self._session_usage.input_tokens,
            "output_tokens": self._session_usage.output_tokens,
            "total_tokens": self._session_usage.total_tokens,
            "turns": self._turn_count,
            "estimated_cost_usd": cost,
            "model": self._last_model,
            "context_usage_pct": round(ctx * 100, 1) if ctx is not None else None,
        }

    def reset(self) -> None:
        """Reset all counters (e.g. on session clear)."""
        self._session_usage = TokenUsage()
        self._turn_count = 0
        self._last_model = ""
        self._warned = False


# ---- Singleton access ----

_instance: TokenTracker | None = None


def get_token_tracker() -> TokenTracker:
    """Get or create the global TokenTracker singleton."""
    global _instance
    if _instance is None:
        _instance = TokenTracker()
    return _instance
