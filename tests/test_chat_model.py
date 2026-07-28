"""Tests for chat_model.py — model initialisation and gateway delegation.

The gateway architecture moved to :mod:`mini_opencode.services.model_gateway`;
``chat_model`` now exposes a thin, config-driven API:

1. is_vlm_model()               — VLM model name detection (pattern based)
2. get_model_info()             — current model metadata from config
3. init_chat_model()            — build a model directly from config
4. init_vlm_model()             — build/select a vision-capable model
5. is_gateway_enabled()         — read the gateway feature flag
6. get_model_for_request()      — route to gateway or legacy init
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from langchain_core.language_models import BaseChatModel

from mini_opencode.models.chat_model import (
    VLM_MODEL_PATTERNS,
    get_model_for_request,
    get_model_info,
    init_chat_model,
    init_vlm_model,
    is_gateway_enabled,
    is_vlm_model,
)

_CM = "mini_opencode.models.chat_model"


# ── is_vlm_model() ─────────────────────────────────────────────────────


class TestIsVlmModel:
    """Test VLM model name detection (pure pattern matching)."""

    @pytest.mark.parametrize(
        "model_name",
        [
            "gpt-4o",
            "gpt-4o-mini",
            "gpt-4-turbo-2024-04-09",
            "gpt-4-vision-preview",
            "o1-mini",
            "o1-preview",
            "o3-mini",
            "o4-mini",
            "deepseek-vl-7b",
            "deepseek-vl2",
            "kimi-vl",
            "moonshot-v1-8k-vision",
            "doubao-vision",
            "doubao-1.5-vision-pro",
            "qwen-vl-max",
            "qwen2-vl-72b",
            "qwen2.5-vl-72b-instruct",
            "qvq-72b-preview",
            "claude-3-opus-20240229",
            "claude-3-5-sonnet-20241022",
            "claude-4-sonnet",
            "gemini-1.5-pro",
            "gemini-2.0-flash",
            "glm-4v-plus",
        ],
    )
    def test_vlm_model_patterns(self, model_name: str) -> None:
        assert is_vlm_model(model_name) is True

    @pytest.mark.parametrize(
        "model_name",
        [
            "gpt-3.5-turbo",
            "gpt-4",
            "deepseek-chat",
            "deepseek-coder",
            "kimi-k2",
            "doubao-seed-1-8",
            "qwen-turbo",
            "qwen-plus",
            "claude-2",
            "claude-2.1",
            "llama-3-70b",
            "mistral-large",
        ],
    )
    def test_non_vlm_model_patterns(self, model_name: str) -> None:
        assert is_vlm_model(model_name) is False

    def test_case_insensitive(self) -> None:
        assert is_vlm_model("GPT-4O") is True
        assert is_vlm_model("Gpt-4o-Mini") is True
        assert is_vlm_model("QWEN-VL-MAX") is True
        assert is_vlm_model("Claude-3-Opus") is True

    def test_empty_string(self) -> None:
        assert is_vlm_model("") is False

    def test_patterns_are_non_empty(self) -> None:
        assert len(VLM_MODEL_PATTERNS) > 0


# ── get_model_info() ───────────────────────────────────────────────────


class TestGetModelInfo:
    """Test model information retrieval from config."""

    @patch(f"{_CM}.get_config_section")
    def test_with_config(self, mock_cfg: MagicMock) -> None:
        mock_cfg.return_value = {
            "type": "deepseek",
            "model": "deepseek-chat",
            "api_key": "test-key",
        }
        info = get_model_info()
        assert info["model"] == "deepseek-chat"
        assert info["type"] == "deepseek"
        assert info["is_vlm"] is False
        mock_cfg.assert_called_once_with(["models", "chat_model"])

    @patch(f"{_CM}.get_config_section")
    def test_with_vlm(self, mock_cfg: MagicMock) -> None:
        mock_cfg.return_value = {"type": "openai", "model": "gpt-4o", "api_key": "k"}
        info = get_model_info()
        assert info["model"] == "gpt-4o"
        assert info["type"] == "openai"
        assert info["is_vlm"] is True

    @patch(f"{_CM}.get_config_section")
    def test_no_config(self, mock_cfg: MagicMock) -> None:
        mock_cfg.return_value = None
        info = get_model_info()
        assert info["model"] == "unknown"
        assert info["type"] == "unknown"
        assert info["is_vlm"] is False

    @patch(f"{_CM}.get_config_section")
    def test_partial_config(self, mock_cfg: MagicMock) -> None:
        mock_cfg.return_value = {"model": "test-model"}
        info = get_model_info()
        assert info["model"] == "test-model"
        assert info["type"] == "unknown"
        assert info["is_vlm"] is False


# ── init_chat_model() ──────────────────────────────────────────────────


class TestInitChatModel:
    """Test config-driven model construction."""

    @patch(f"{_CM}.get_config_section")
    def test_missing_section_raises(self, mock_cfg: MagicMock) -> None:
        mock_cfg.return_value = None
        with pytest.raises(ValueError, match="chat_model"):
            init_chat_model()

    @patch(f"{_CM}.get_config_section")
    def test_missing_model_raises(self, mock_cfg: MagicMock) -> None:
        mock_cfg.return_value = {"type": "openai", "api_key": "k"}
        with pytest.raises(ValueError, match="model"):
            init_chat_model()

    @patch(f"{_CM}.get_config_section")
    def test_missing_api_key_raises(self, mock_cfg: MagicMock) -> None:
        mock_cfg.return_value = {"type": "openai", "model": "gpt-4o"}
        with pytest.raises(ValueError, match="api_key"):
            init_chat_model()

    @patch(f"{_CM}.ChatDeepSeek")
    @patch(f"{_CM}.get_config_section")
    def test_deepseek_type_uses_deepseek(
        self, mock_cfg: MagicMock, mock_ds: MagicMock
    ) -> None:
        mock_cfg.return_value = {
            "type": "deepseek",
            "model": "deepseek-chat",
            "api_key": "k",
        }
        result = init_chat_model()
        assert result is mock_ds.return_value
        mock_ds.assert_called_once()
        assert mock_ds.call_args.kwargs["model"] == "deepseek-chat"

    @patch(f"{_CM}.ChatOpenAI")
    @patch(f"{_CM}.get_config_section")
    def test_other_type_uses_openai(
        self, mock_cfg: MagicMock, mock_oai: MagicMock
    ) -> None:
        mock_cfg.return_value = {"type": "openai", "model": "gpt-4o", "api_key": "k"}
        result = init_chat_model()
        assert result is mock_oai.return_value
        mock_oai.assert_called_once()
        assert mock_oai.call_args.kwargs["model"] == "gpt-4o"

    @patch(f"{_CM}.ChatDeepSeek")
    @patch(f"{_CM}.get_config_section")
    def test_extra_settings_forwarded(
        self, mock_cfg: MagicMock, mock_ds: MagicMock
    ) -> None:
        """Keys other than type/model/api_key are forwarded to the constructor."""
        mock_cfg.return_value = {
            "type": "kimi",
            "model": "kimi-k2",
            "api_key": "k",
            "temperature": 0.3,
        }
        init_chat_model()
        assert mock_ds.call_args.kwargs["temperature"] == 0.3


# ── init_vlm_model() ───────────────────────────────────────────────────


class TestInitVlmModel:
    """Test vision model selection."""

    @patch(f"{_CM}._init_vlm_from_config")
    def test_dedicated_vlm_config(self, mock_vlm_cfg: MagicMock) -> None:
        mock_model = MagicMock(spec=BaseChatModel)
        mock_vlm_cfg.return_value = mock_model
        assert init_vlm_model() is mock_model

    @patch(f"{_CM}.init_chat_model")
    @patch(f"{_CM}.get_config_section")
    @patch(f"{_CM}._init_vlm_from_config")
    def test_main_model_is_vlm(
        self, mock_vlm_cfg: MagicMock, mock_cfg: MagicMock, mock_init: MagicMock
    ) -> None:
        mock_vlm_cfg.return_value = None  # no dedicated VLM config
        mock_cfg.return_value = {"model": "gpt-4o"}  # main model supports vision
        mock_model = MagicMock(spec=BaseChatModel)
        mock_init.return_value = mock_model
        assert init_vlm_model() is mock_model

    @patch(f"{_CM}.get_config_section")
    @patch(f"{_CM}._init_vlm_from_config")
    def test_no_vlm_available(
        self, mock_vlm_cfg: MagicMock, mock_cfg: MagicMock
    ) -> None:
        mock_vlm_cfg.return_value = None
        mock_cfg.return_value = {"model": "deepseek-chat"}  # text-only
        assert init_vlm_model() is None


# ── is_gateway_enabled() ───────────────────────────────────────────────


class TestGatewayFlag:
    """Test the gateway feature flag reader."""

    @patch(f"{_CM}.get_config_section")
    def test_enabled(self, mock_cfg: MagicMock) -> None:
        mock_cfg.return_value = {"enabled": True}
        assert is_gateway_enabled() is True

    @patch(f"{_CM}.get_config_section")
    def test_disabled(self, mock_cfg: MagicMock) -> None:
        mock_cfg.return_value = {"enabled": False}
        assert is_gateway_enabled() is False

    @patch(f"{_CM}.get_config_section")
    def test_missing_config(self, mock_cfg: MagicMock) -> None:
        mock_cfg.return_value = None
        assert is_gateway_enabled() is False


# ── get_model_for_request() routing ────────────────────────────────────


class TestGetModelForRequest:
    """Route to gateway when enabled, otherwise legacy init."""

    @patch(f"{_CM}.init_chat_model_with_gateway")
    @patch(f"{_CM}.is_gateway_enabled")
    def test_gateway_branch(
        self, mock_enabled: MagicMock, mock_gw: MagicMock
    ) -> None:
        mock_enabled.return_value = True
        model = MagicMock(spec=BaseChatModel)
        mock_gw.return_value = model
        result = get_model_for_request(agent_mode="debugger", has_images=True)
        assert result is model
        mock_gw.assert_called_once_with(agent_mode="debugger", has_images=True)

    @patch(f"{_CM}.init_chat_model")
    @patch(f"{_CM}.is_gateway_enabled")
    def test_legacy_branch(
        self, mock_enabled: MagicMock, mock_init: MagicMock
    ) -> None:
        mock_enabled.return_value = False
        model = MagicMock(spec=BaseChatModel)
        mock_init.return_value = model
        result = get_model_for_request(has_images=True)
        assert result is model
        # has_images propagates into the legacy vlm flag.
        assert mock_init.call_args.kwargs["vlm_enabled"] is True
