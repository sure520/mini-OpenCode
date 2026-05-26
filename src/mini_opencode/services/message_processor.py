"""Unified message processing service for TUI.

This module provides a single entry point for processing user input,
building LangChain messages, and selecting appropriate models based
on message content (text-only vs multimodal).

Architecture:
    User Input (text + image_paths)
        ↓
    MessageProcessor.process_input()
        ├── MultiModalProcessor (validate, resize, encode images)
        ├── Capability Detection (text-only / multimodal)
        └── Model Selection (via ModelGateway or legacy)
        ↓
    (HumanMessage, BaseChatModel) - ready for agent invocation
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import structlog
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage

from mini_opencode.models import get_model_for_request, is_gateway_enabled
from mini_opencode.services.multimodal import get_multimodal_processor

logger = structlog.get_logger()


class MessageProcessingResult:
    """Result of message processing containing the message and selected model."""

    def __init__(
        self,
        message: HumanMessage,
        model: BaseChatModel,
        has_images: bool = False,
        model_name: str = "",
    ) -> None:
        self.message = message
        self.model = model
        self.has_images = has_images
        self.model_name = model_name

    def __repr__(self) -> str:
        return (
            f"MessageProcessingResult("
            f"has_images={self.has_images}, "
            f"model={self.model_name})"
        )


class MessageProcessor:
    """Unified message processor for TUI.

    Handles:
    1. Multi-modal content processing (images)
    2. Capability detection (text vs multimodal)
    3. Model selection based on content and agent mode
    4. HumanMessage construction
    """

    def __init__(self) -> None:
        self._multimodal = get_multimodal_processor()

    async def process_input(
        self,
        text: str = "",
        image_paths: list[str | Path] | None = None,
        agent_mode: str = "coding",
    ) -> MessageProcessingResult:
        """Process user input and return message with appropriate model.

        This is the main entry point for TUI message processing.

        Args:
            text: User input text.
            image_paths: Optional list of image file paths.
            agent_mode: Current agent mode (coding, debugger, tester, manager).

        Returns:
            MessageProcessingResult with message and selected model.

        Raises:
            Exception: If message processing fails.
        """
        # 1. Detect required capability
        has_images = self._multimodal.has_images(
            image_paths=image_paths,
        )

        # 2. Process multi-modal content
        content = await self._multimodal.process_input(
            text=text,
            image_paths=image_paths,
        )

        # 3. Create message
        message = HumanMessage(content=content)

        # 4. Select appropriate model
        model = get_model_for_request(
            agent_mode=agent_mode,
            has_images=has_images,
        )

        # 5. Get model name for logging
        model_name = (
            getattr(model, 'model_name', None)
            or getattr(model, 'model', None)
            or str(type(model).__name__)
        )

        logger.info(
            "message_processed",
            has_images=has_images,
            model=str(model_name),
            agent_mode=agent_mode,
            content_length=len(text) if isinstance(text, str) else 0,
            image_count=len(image_paths) if image_paths else 0,
        )

        return MessageProcessingResult(
            message=message,
            model=model,
            has_images=has_images,
            model_name=str(model_name),
        )

    def get_capability_info(
        self,
        text: str = "",
        image_paths: list[str | Path] | None = None,
    ) -> dict[str, Any]:
        """Get information about required capabilities.

        Args:
            text: Input text.
            image_paths: Optional image paths.

        Returns:
            Dictionary with capability information.
        """
        has_images = self._multimodal.has_images(image_paths=image_paths)
        required_capability = self._multimodal.get_required_capability(
            text=text,
            image_paths=image_paths,
        )

        return {
            "has_images": has_images,
            "required_capability": required_capability,
            "gateway_enabled": is_gateway_enabled(),
        }


# ==================== Singleton Management ====================

_instance: MessageProcessor | None = None


def get_message_processor() -> MessageProcessor:
    """Get the global MessageProcessor instance.

    Returns:
        The global MessageProcessor instance.
    """
    global _instance
    if _instance is None:
        _instance = MessageProcessor()
    return _instance


def reset_message_processor() -> None:
    """Reset the global MessageProcessor instance (for testing)."""
    global _instance
    _instance = None
