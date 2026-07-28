"""Tests for the model gateway service (capability-aware routing).

The gateway lives in :mod:`mini_opencode.services.model_gateway` and is built
around a LiteLLM Router. This suite covers:

1. ModelCapability enum + ModelEntry data class
2. CapabilityRouter — pool routing, priority ordering, selection & fallback
3. ModelGateway — model-info resolution, request routing, caching, cache clear
4. Singleton management — get_model_gateway() / reset_model_gateway()
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from mini_opencode.services.model_gateway import (
    CapabilityRouter,
    ModelCapability,
    ModelEntry,
    ModelGateway,
    get_model_gateway,
    reset_model_gateway,
)

_MG = "mini_opencode.services.model_gateway"


def _entry(
    name: str,
    *,
    image: bool = False,
    priority: int = 1,
    model: str | None = None,
) -> ModelEntry:
    caps = {ModelCapability.TEXT}
    if image:
        caps.add(ModelCapability.IMAGE)
    return ModelEntry(
        name=name,
        model=model or f"provider/{name}",
        capabilities=caps,
        priority=priority,
    )


def _make_gateway(
    *,
    text_models: list[dict] | None = None,
    multimodal_models: list[dict] | None = None,
    agent_modes: dict | None = None,
    gateway: dict | None = None,
) -> ModelGateway:
    """Build a ModelGateway with fully controlled config (no real config.yaml)."""
    pool = {
        "text_models": text_models or [],
        "multimodal_models": multimodal_models or [],
    }

    def _cfg(keys: list[str]) -> object:
        if keys == ["models", "gateway"]:
            return gateway or {}
        if keys == ["models", "model_pool"]:
            return pool
        if keys == ["models", "agent_modes"]:
            return agent_modes or {}
        return None

    with patch(f"{_MG}.get_config_section", side_effect=_cfg):
        return ModelGateway()


# ── ModelCapability / ModelEntry ───────────────────────────────────────


class TestModelCapability:
    def test_values(self) -> None:
        assert ModelCapability.TEXT.value == "text"
        assert ModelCapability.IMAGE.value == "image"
        assert ModelCapability.AUDIO.value == "audio"
        assert ModelCapability.VIDEO.value == "video"


class TestModelEntry:
    def test_defaults(self) -> None:
        entry = ModelEntry(name="m", model="p/m", capabilities={ModelCapability.TEXT})
        assert entry.api_key is None
        assert entry.api_base is None
        assert entry.weight == 1.0
        assert entry.priority == 1
        assert entry.temperature == 0.0
        assert entry.max_tokens == 8192
        assert entry.supports_structured_output is True

    def test_capabilities_stored(self) -> None:
        entry = _entry("vision", image=True)
        assert ModelCapability.IMAGE in entry.capabilities
        assert ModelCapability.TEXT in entry.capabilities


# ── CapabilityRouter ───────────────────────────────────────────────────


class TestCapabilityRouter:
    def test_register_routes_by_capability(self) -> None:
        router = CapabilityRouter()
        router.register_model(_entry("text1"))
        router.register_model(_entry("vision1", image=True))

        assert [m.name for m in router.get_text_models()] == ["text1"]
        assert [m.name for m in router.get_multimodal_models()] == ["vision1"]

    def test_priority_ordering(self) -> None:
        router = CapabilityRouter()
        router.register_model(_entry("low", priority=2))
        router.register_model(_entry("high", priority=1))
        assert [m.name for m in router.get_text_models()] == ["high", "low"]

    def test_get_models_returns_copy(self) -> None:
        router = CapabilityRouter()
        router.register_model(_entry("text1"))
        models = router.get_text_models()
        models.clear()
        assert len(router.get_text_models()) == 1

    def test_select_text_when_no_images(self) -> None:
        router = CapabilityRouter()
        router.register_model(_entry("text1"))
        router.register_model(_entry("vision1", image=True))
        selected = router.select_model(has_images=False)
        assert selected is not None
        assert selected.name == "text1"

    def test_select_multimodal_when_images(self) -> None:
        router = CapabilityRouter()
        router.register_model(_entry("text1"))
        router.register_model(_entry("vision1", image=True))
        selected = router.select_model(has_images=True)
        assert selected is not None
        assert selected.name == "vision1"

    def test_select_preferred_model(self) -> None:
        router = CapabilityRouter()
        router.register_model(_entry("text1"))
        router.register_model(_entry("text2"))
        selected = router.select_model(has_images=False, preferred_model="text2")
        assert selected is not None
        assert selected.name == "text2"

    def test_select_falls_back_to_other_pool(self) -> None:
        """Request images but only text models exist → fall back to text."""
        router = CapabilityRouter()
        router.register_model(_entry("text1"))
        selected = router.select_model(has_images=True)
        assert selected is not None
        assert selected.name == "text1"

    def test_select_none_when_empty(self) -> None:
        router = CapabilityRouter()
        assert router.select_model(has_images=False) is None
        assert router.select_model(has_images=True) is None


# ── ModelGateway ───────────────────────────────────────────────────────


class TestModelGatewayInfo:
    def test_info_unknown_when_empty(self) -> None:
        gw = _make_gateway()
        info = gw.get_model_info()
        assert info["model"] == "unknown"
        assert info["capabilities"] == []

    def test_info_selects_primary(self) -> None:
        gw = _make_gateway(
            text_models=[{"name": "primary", "model": "deepseek/deepseek-chat"}],
            agent_modes={"coding": {"primary_model": "primary"}},
        )
        info = gw.get_model_info(agent_mode="coding", has_images=False)
        assert info["model"] == "primary"
        assert info["model_id"] == "deepseek/deepseek-chat"
        assert "text" in info["capabilities"]
        assert info["has_images"] is False

    def test_info_selects_multimodal(self) -> None:
        gw = _make_gateway(
            multimodal_models=[
                {"name": "vision", "model": "openai/gpt-4o", "capabilities": ["image"]}
            ],
            agent_modes={"coding": {"multimodal_fallback": "vision"}},
        )
        info = gw.get_model_info(agent_mode="coding", has_images=True)
        assert info["model"] == "vision"
        assert "image" in info["capabilities"]


class TestModelGatewayRequest:
    def test_raises_when_no_capable_model(self) -> None:
        gw = _make_gateway()
        with pytest.raises(ValueError, match="No capable model"):
            gw.get_model_for_request(agent_mode="coding")

    @patch(f"{_MG}.ChatLiteLLMRouter")
    @patch(f"{_MG}.Router")
    def test_builds_model(
        self, mock_router: MagicMock, mock_chat: MagicMock
    ) -> None:
        gw = _make_gateway(
            text_models=[{"name": "primary", "model": "deepseek/deepseek-chat"}],
            agent_modes={"coding": {"primary_model": "primary", "temperature": 0.1}},
        )
        model = gw.get_model_for_request(agent_mode="coding", has_images=False)
        assert model is mock_chat.return_value
        mock_chat.assert_called_once()
        assert mock_chat.call_args.kwargs["model_name"] == "primary"
        assert mock_chat.call_args.kwargs["temperature"] == 0.1

    @patch(f"{_MG}.ChatLiteLLMRouter")
    @patch(f"{_MG}.Router")
    def test_caches_model(
        self, mock_router: MagicMock, mock_chat: MagicMock
    ) -> None:
        gw = _make_gateway(
            text_models=[{"name": "primary", "model": "deepseek/deepseek-chat"}],
            agent_modes={"coding": {"primary_model": "primary"}},
        )
        first = gw.get_model_for_request(agent_mode="coding")
        second = gw.get_model_for_request(agent_mode="coding")
        assert first is second
        mock_chat.assert_called_once()  # cached on the second call

    @patch(f"{_MG}.ChatLiteLLMRouter")
    @patch(f"{_MG}.Router")
    def test_clear_cache(
        self, mock_router: MagicMock, mock_chat: MagicMock
    ) -> None:
        gw = _make_gateway(
            text_models=[{"name": "primary", "model": "deepseek/deepseek-chat"}],
            agent_modes={"coding": {"primary_model": "primary"}},
        )
        gw.get_model_for_request(agent_mode="coding")
        gw.clear_cache()
        # After clearing, a new instance must be built (called twice total).
        gw.get_model_for_request(agent_mode="coding")
        assert mock_chat.call_count == 2


# ── Singleton management ───────────────────────────────────────────────


class TestSingleton:
    def test_get_returns_same_instance(self) -> None:
        reset_model_gateway()
        gw1 = get_model_gateway()
        gw2 = get_model_gateway()
        assert gw1 is gw2
        assert isinstance(gw1, ModelGateway)

    def test_reset_creates_new_instance(self) -> None:
        gw1 = get_model_gateway()
        reset_model_gateway()
        gw2 = get_model_gateway()
        assert gw1 is not gw2
        reset_model_gateway()  # cleanup
