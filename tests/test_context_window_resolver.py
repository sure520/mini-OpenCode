"""Tests for ContextWindowResolver."""

from typing import Any
from unittest.mock import patch

from mini_opencode.services.context_window.window_resolver import (
    ContextWindowResolver,
    resolve_context_window,
    resolve_context_window_optional,
)

MODULE = "mini_opencode.services.context_window.window_resolver"


def _no_config(_key: list[str]) -> None:
    return None


class TestContextWindowResolver:
    def test_config_override_takes_precedence(self) -> None:
        def fake_config(key: list[str]) -> Any:
            if key == ["models", "model_pool", "text_models"]:
                return [
                    {
                        "name": "deepseek-chat",
                        "model": "deepseek/deepseek-chat",
                        "context_window": 400000,
                    }
                ]
            return None

        resolver = ContextWindowResolver()
        with patch(f"{MODULE}.get_config_section", side_effect=fake_config):
            assert resolver.resolve_optional("deepseek-chat") == 400000
            # Config registers both the profile name and the litellm model string.
            assert resolver.resolve_optional("deepseek/deepseek-chat") == 400000

    def test_litellm_used_when_no_config(self) -> None:
        resolver = ContextWindowResolver()
        with (
            patch(f"{MODULE}.get_config_section", side_effect=_no_config),
            patch("litellm.get_model_info", return_value={"max_input_tokens": 200000}),
        ):
            assert resolver.resolve_optional("some-model") == 200000

    def test_default_table_when_litellm_unknown(self) -> None:
        resolver = ContextWindowResolver()
        with (
            patch(f"{MODULE}.get_config_section", side_effect=_no_config),
            patch("litellm.get_model_info", side_effect=Exception("unknown")),
        ):
            # openai/kimi-k2.5 lives in the built-in default table.
            assert resolver.resolve_optional("openai/kimi-k2.5") == 131072

    def test_unknown_model_returns_none(self) -> None:
        resolver = ContextWindowResolver()
        with (
            patch(f"{MODULE}.get_config_section", side_effect=_no_config),
            patch("litellm.get_model_info", side_effect=Exception("unknown")),
        ):
            assert resolver.resolve_optional("totally-unknown-model") is None

    def test_resolve_applies_fallback(self) -> None:
        resolver = ContextWindowResolver()
        with (
            patch(f"{MODULE}.get_config_section", side_effect=_no_config),
            patch("litellm.get_model_info", side_effect=Exception("unknown")),
        ):
            assert resolver.resolve("totally-unknown-model") == 128_000

    def test_provider_prefix_normalization(self) -> None:
        def fake_config(key: list[str]) -> Any:
            if key == ["models", "profiles"]:
                return [{"name": "kimi", "model": "kimi-k2.5", "context_window": 262144}]
            return None

        resolver = ContextWindowResolver()
        with patch(f"{MODULE}.get_config_section", side_effect=fake_config):
            # Querying with the provider-prefixed form strips to match "kimi-k2.5".
            assert resolver.resolve_optional("openai/kimi-k2.5") == 262144

    def test_empty_model_name(self) -> None:
        resolver = ContextWindowResolver()
        assert resolver.resolve_optional("") is None
        assert resolver.resolve("") == 128_000

    def test_invalid_config_value_ignored(self) -> None:
        def fake_config(key: list[str]) -> Any:
            if key == ["models", "chat_model"]:
                return {"model": "deepseek-chat", "context_window": -1}
            return None

        resolver = ContextWindowResolver()
        with (
            patch(f"{MODULE}.get_config_section", side_effect=fake_config),
            patch("litellm.get_model_info", side_effect=Exception("unknown")),
        ):
            # Non-positive config value is skipped; falls through to default table.
            assert resolver.resolve_optional("deepseek-chat") == 65536


class TestModuleFunctions:
    def test_singleton_convenience_functions(self) -> None:
        import mini_opencode.services.context_window.window_resolver as mod

        mod._instance = None
        with (
            patch(f"{MODULE}.get_config_section", side_effect=_no_config),
            patch("litellm.get_model_info", side_effect=Exception("unknown")),
        ):
            assert resolve_context_window_optional("nope-model") is None
            assert resolve_context_window("nope-model") == 128_000
        mod._instance = None
