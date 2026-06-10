"""Model gateway service with capability-aware routing.

This module provides:
1. ModelCapability - Enum for model capability types
2. ModelEntry - Data class for model pool entries
3. CapabilityRouter - Route requests based on required capabilities
4. ModelGateway - High-level model gateway with LiteLLM Router integration

Architecture:
    User Request (text / text + images)
        ↓
    ModelGateway
        ├── CapabilityRouter (select capable model pool)
        └── LiteLLM Router (load balance, failover, retry)
        ↓
    ChatLiteLLMRouter (LangChain compatible)
"""

from __future__ import annotations

from enum import Enum
from dataclasses import dataclass, field
from typing import Any

import structlog
from langchain_core.language_models import BaseChatModel
from langchain_litellm import ChatLiteLLMRouter
from litellm import Router

from mini_opencode.config import get_config_section
from mini_opencode.logging_config import get_agent_logger

logger = structlog.get_logger()


class ModelCapability(Enum):
    """Model capability types."""
    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"


@dataclass
class ModelEntry:
    """Model entry in the pool."""
    name: str
    model: str
    capabilities: set[ModelCapability]
    api_key: str | None = None
    api_base: str | None = None
    weight: float = 1.0
    priority: int = 1
    temperature: float = 0.0
    max_tokens: int = 8192
    supports_structured_output: bool = True


class CapabilityRouter:
    """Route requests based on required capabilities.

    Maintains separate model pools for different capability sets.
    """

    def __init__(self) -> None:
        self._text_models: list[ModelEntry] = []
        self._multimodal_models: list[ModelEntry] = []

    def register_model(self, entry: ModelEntry) -> None:
        """Register a model in the appropriate pool.

        Args:
            entry: Model entry to register.
        """
        if ModelCapability.IMAGE in entry.capabilities:
            self._multimodal_models.append(entry)
        else:
            self._text_models.append(entry)

        # Sort by priority
        self._text_models.sort(key=lambda x: x.priority)
        self._multimodal_models.sort(key=lambda x: x.priority)

    def get_text_models(self) -> list[ModelEntry]:
        """Get all text-capable models."""
        return self._text_models.copy()

    def get_multimodal_models(self) -> list[ModelEntry]:
        """Get all multimodal-capable models."""
        return self._multimodal_models.copy()

    def select_model(
        self,
        has_images: bool = False,
        preferred_model: str | None = None,
    ) -> ModelEntry | None:
        """Select appropriate model based on request content.

        Args:
            has_images: Whether the request contains images.
            preferred_model: Preferred model name (if capable).

        Returns:
            Selected model entry, or None if no capable model found.
        """
        if has_images:
            # Must use multimodal model
            pool = self._multimodal_models
            fallback_pool = self._text_models  # Fallback to text model if no multimodal
        else:
            # Prefer text-only model (usually cheaper/faster)
            pool = self._text_models
            fallback_pool = self._multimodal_models

        # Try to find preferred model in capable pool
        if preferred_model:
            for model in pool:
                if model.name == preferred_model:
                    return model

        # Return first model from capable pool
        if pool:
            return pool[0]

        # Fallback to other pool
        if fallback_pool:
            logger.warning(
                "model_gateway.fallback_pool",
                has_images=has_images,
                fallback_count=len(fallback_pool),
            )
            return fallback_pool[0]

        return None


class ModelGateway:
    """Model gateway with capability-aware routing.

    Integrates with LiteLLM Router for load balancing, failover, and retry.
    """

    def __init__(self) -> None:
        self._log = get_agent_logger()
        self._router: Router | None = None
        self._capability_router = CapabilityRouter()
        self._models: dict[str, BaseChatModel] = {}
        self._config = get_config_section(["models", "gateway"]) or {}
        self._model_pool_config = get_config_section(["models", "model_pool"]) or {}
        self._agent_modes_config = get_config_section(["models", "agent_modes"]) or {}
        self._init_model_pool()

    def _init_model_pool(self) -> None:
        """Initialize model pool from config."""
        # Register text models
        for model_cfg in self._model_pool_config.get("text_models", []):
            entry = ModelEntry(
                name=model_cfg["name"],
                model=model_cfg["model"],
                capabilities={ModelCapability.TEXT},
                api_key=model_cfg.get("api_key"),
                api_base=model_cfg.get("api_base"),
                weight=model_cfg.get("weight", 1.0),
                priority=model_cfg.get("priority", 1),
                temperature=model_cfg.get("temperature", 0.0),
                max_tokens=model_cfg.get("max_tokens", 8192),
                supports_structured_output=model_cfg.get(
                    "supports_structured_output", True
                ),
            )
            self._capability_router.register_model(entry)

        # Register multimodal models
        for model_cfg in self._model_pool_config.get("multimodal_models", []):
            caps = {ModelCapability.TEXT}
            if "image" in model_cfg.get("capabilities", []):
                caps.add(ModelCapability.IMAGE)
            entry = ModelEntry(
                name=model_cfg["name"],
                model=model_cfg["model"],
                capabilities=caps,
                api_key=model_cfg.get("api_key"),
                api_base=model_cfg.get("api_base"),
                weight=model_cfg.get("weight", 1.0),
                priority=model_cfg.get("priority", 1),
                temperature=model_cfg.get("temperature", 0.0),
                max_tokens=model_cfg.get("max_tokens", 8192),
                supports_structured_output=model_cfg.get(
                    "supports_structured_output", True
                ),
            )
            self._capability_router.register_model(entry)

        text_count = len(self._capability_router.get_text_models())
        multimodal_count = len(self._capability_router.get_multimodal_models())
        self._log.info(
            "model_gateway.pool_initialized",
            text_models=text_count,
            multimodal_models=multimodal_count,
        )

    def _build_router(self) -> Router:
        """Build LiteLLM Router from config.

        Returns:
            Configured LiteLLM Router instance.
        """
        model_list = []

        # Add all models to router
        for category in ["text_models", "multimodal_models"]:
            for model_cfg in self._model_pool_config.get(category, []):
                model_list.append({
                    "model_name": model_cfg["name"],
                    "litellm_params": {
                        "model": model_cfg["model"],
                        "api_key": model_cfg.get("api_key"),
                        "api_base": model_cfg.get("api_base"),
                        "temperature": model_cfg.get("temperature", 0.0),
                        "max_tokens": model_cfg.get("max_tokens", 8192),
                    },
                })

        strategy = self._config.get("strategy", "simple-shuffle")
        num_retries = self._config.get("retry_config", {}).get("max_retries", 3)
        timeout = self._config.get("timeout", 60)

        self._log.info(
            "model_gateway.router_created",
            strategy=strategy,
            model_count=len(model_list),
            num_retries=num_retries,
            timeout=timeout,
        )

        return Router(
            model_list=model_list,
            routing_strategy=strategy,
            num_retries=num_retries,
            timeout=timeout,
        )

    def get_model_for_request(
        self,
        agent_mode: str = "coding",
        has_images: bool = False,
    ) -> BaseChatModel:
        """Get appropriate model based on request content.

        Args:
            agent_mode: Current agent mode (coding, debugger, tester, manager).
            has_images: Whether request contains images.

        Returns:
            Appropriate chat model instance.
        """
        mode_config = self._agent_modes_config.get(agent_mode, {})

        # Select model based on capability
        if has_images:
            preferred = mode_config.get("multimodal_fallback")
        else:
            preferred = mode_config.get("primary_model")

        selected = self._capability_router.select_model(
            has_images=has_images,
            preferred_model=preferred,
        )

        if selected is None:
            raise ValueError(
                f"No capable model found for agent_mode={agent_mode}, has_images={has_images}"
            )

        # Get or create model instance
        cache_key = f"{agent_mode}:{has_images}:{selected.name}"
        if cache_key not in self._models:
            if self._router is None:
                self._router = self._build_router()

            temperature = mode_config.get("temperature", selected.temperature)

            self._models[cache_key] = ChatLiteLLMRouter(
                router=self._router,
                model_name=selected.name,
                temperature=temperature,
            )

            self._log.info(
                "model_gateway.model_created",
                agent_mode=agent_mode,
                has_images=has_images,
                selected_model=selected.name,
                temperature=temperature,
            )

        return self._models[cache_key]

    def get_model_info(self, agent_mode: str = "coding", has_images: bool = False) -> dict[str, Any]:
        """Get information about the model that would be selected.

        Args:
            agent_mode: Current agent mode.
            has_images: Whether request contains images.

        Returns:
            Dictionary with model information.
        """
        mode_config = self._agent_modes_config.get(agent_mode, {})

        if has_images:
            preferred = mode_config.get("multimodal_fallback")
        else:
            preferred = mode_config.get("primary_model")

        selected = self._capability_router.select_model(
            has_images=has_images,
            preferred_model=preferred,
        )

        if selected is None:
            return {
                "model": "unknown",
                "capabilities": [],
                "has_images": has_images,
            }

        return {
            "model": selected.name,
            "model_id": selected.model,
            "capabilities": [cap.value for cap in selected.capabilities],
            "has_images": has_images,
            "agent_mode": agent_mode,
        }

    def clear_cache(self) -> None:
        """Clear cached model instances."""
        self._models.clear()
        self._router = None
        self._log.info("model_gateway.cache_cleared")


# ==================== Singleton Management ====================

_gateway: ModelGateway | None = None


def get_model_gateway() -> ModelGateway:
    """Get the global ModelGateway instance.

    Returns:
        The global ModelGateway instance.
    """
    global _gateway
    if _gateway is None:
        _gateway = ModelGateway()
    return _gateway


def reset_model_gateway() -> None:
    """Reset the global ModelGateway instance (for testing)."""
    global _gateway
    _gateway = None
