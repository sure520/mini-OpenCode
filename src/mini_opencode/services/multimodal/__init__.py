"""Multi-modal input processing service for mini-OpenCode.

This module provides:
1. ImageProcessor - Image validation, resizing, and encoding
2. MultiModalProcessor - High-level multi-modal content handling
3. VLM model detection and content adaptation

Architecture:
    User Input (text + images)
        ↓
    MultiModalProcessor
        ├── ImageProcessor (validate, resize, encode)
        ├── VLM Capability Detection
        └── Content Block Builder (LangChain format)
        ↓
    Agent (LangGraph - native multi-modal support)

Usage:
    from mini_opencode.services.multimodal import get_multimodal_processor

    processor = get_multimodal_processor()

    # Process image from file path
    content_blocks = await processor.process_input(
        text="What's in this image?",
        image_paths=["/path/to/image.png"],
    )

    # Process image from base64
    content_blocks = await processor.process_input(
        text="Describe this",
        image_base64_list=[("screenshot.png", base64_str)],
    )

    # Build HumanMessage with multi-modal content
    from langchain_core.messages import HumanMessage
    msg = HumanMessage(content=content_blocks)
"""

from __future__ import annotations

import base64
import io
import mimetypes
import os
from pathlib import Path
from typing import Any

import structlog

logger = structlog.get_logger()

# ==================== Constants ====================

# Supported image MIME types
SUPPORTED_IMAGE_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}

# Maximum image dimensions for processing
MAX_IMAGE_WIDTH = 2048
MAX_IMAGE_HEIGHT = 2048
MAX_IMAGE_SIZE_BYTES = 20 * 1024 * 1024  # 20MB

# Image quality for JPEG compression
JPEG_QUALITY = 85

# VLM model identifiers - models that support vision
VLM_MODEL_PATTERNS: list[str] = [
    # OpenAI
    "gpt-4o",
    "gpt-4-turbo",
    "gpt-4-vision",
    "o1-",
    "o3-",
    "o4-",
    # DeepSeek
    "deepseek-vl",
    # Kimi / Moonshot
    "kimi-vl",
    "moonshot-v1-8k-vision",
    # Doubao
    "doubao-vision",
    "doubao-1.5-vision",
    # Qwen
    "qwen-vl",
    "qwen2-vl",
    "qwen2.5-vl",
    "qvq-",
    "qwen3.5-plus",
    "qwen3.6-plus",
    # Claude
    "claude-3",
    "claude-4",
    # Gemini
    "gemini-",
    # GLM
    "glm-4v",
]


class ImageProcessingError(Exception):
    """Error raised when image processing fails."""

    def __init__(self, message: str, image_source: str = "") -> None:
        self.image_source = image_source
        super().__init__(f"{message}" + (f" (source: {image_source})" if image_source else ""))


class ImageProcessor:
    """Image validation, resizing, and encoding processor.

    Handles:
    - Image format validation
    - Image resizing (maintain aspect ratio)
    - Base64 encoding for API transmission
    - Image data URL generation
    """

    def __init__(
        self,
        max_width: int = MAX_IMAGE_WIDTH,
        max_height: int = MAX_IMAGE_HEIGHT,
        max_size_bytes: int = MAX_IMAGE_SIZE_BYTES,
        jpeg_quality: int = JPEG_QUALITY,
    ) -> None:
        """Initialize the image processor.

        Args:
            max_width: Maximum image width in pixels.
            max_height: Maximum image height in pixels.
            max_size_bytes: Maximum image file size in bytes.
            jpeg_quality: JPEG compression quality (1-100).
        """
        self.max_width = max_width
        self.max_height = max_height
        self.max_size_bytes = max_size_bytes
        self.jpeg_quality = jpeg_quality

    def validate_image_path(self, image_path: str | Path) -> Path:
        """Validate an image file path.

        Args:
            image_path: Path to the image file.

        Returns:
            Validated absolute Path object.

        Raises:
            ImageProcessingError: If the path is invalid or file doesn't exist.
        """
        path = Path(image_path)

        if not path.is_absolute():
            path = Path.cwd() / path

        if not path.exists():
            raise ImageProcessingError(
                f"Image file not found: {path}",
                image_source=str(path),
            )

        if not path.is_file():
            raise ImageProcessingError(
                f"Path is not a file: {path}",
                image_source=str(path),
            )

        suffix = path.suffix.lower()
        if suffix not in SUPPORTED_IMAGE_TYPES:
            supported = ", ".join(SUPPORTED_IMAGE_TYPES.keys())
            raise ImageProcessingError(
                f"Unsupported image format: {suffix}. Supported: {supported}",
                image_source=str(path),
            )

        file_size = path.stat().st_size
        if file_size > self.max_size_bytes:
            max_mb = self.max_size_bytes / (1024 * 1024)
            actual_mb = file_size / (1024 * 1024)
            raise ImageProcessingError(
                f"Image too large: {actual_mb:.1f}MB (max: {max_mb:.0f}MB)",
                image_source=str(path),
            )

        return path

    def encode_image_to_base64(self, image_path: str | Path) -> tuple[str, str]:
        """Encode an image file to base64.

        Args:
            image_path: Path to the image file.

        Returns:
            Tuple of (mime_type, base64_string).

        Raises:
            ImageProcessingError: If encoding fails.
        """
        path = self.validate_image_path(image_path)
        mime_type = SUPPORTED_IMAGE_TYPES.get(path.suffix.lower(), "image/png")

        try:
            with open(path, "rb") as f:
                image_data = f.read()
            b64_str = base64.b64encode(image_data).decode("utf-8")
            return mime_type, b64_str
        except Exception as e:
            raise ImageProcessingError(
                f"Failed to encode image: {e}",
                image_source=str(path),
            )

    def encode_base64_data(
        self,
        base64_str: str,
        mime_type: str | None = None,
        filename: str = "image",
    ) -> tuple[str, str]:
        """Validate and process base64 image data.

        Args:
            base64_str: Base64-encoded image data.
            mime_type: Optional MIME type override.
            filename: Original filename for type detection.

        Returns:
            Tuple of (mime_type, validated_base64_string).

        Raises:
            ImageProcessingError: If the data is invalid.
        """
        if not base64_str.strip():
            raise ImageProcessingError("Empty base64 data", image_source=filename)

        # Strip data URL prefix if present
        data = base64_str
        if data.startswith("data:"):
            parts = data.split(",", 1)
            if len(parts) == 2:
                header = parts[0]
                data = parts[1]
                # Extract mime type from data URL
                if not mime_type and ";base64" in header:
                    mime_type = header.split(":")[1].split(";")[0]

        # Detect mime type from filename if not provided
        if not mime_type:
            suffix = Path(filename).suffix.lower() if "." in filename else ".png"
            mime_type = SUPPORTED_IMAGE_TYPES.get(suffix, "image/png")

        # Validate base64 data
        try:
            decoded = base64.b64decode(data)
            if len(decoded) > self.max_size_bytes:
                max_mb = self.max_size_bytes / (1024 * 1024)
                actual_mb = len(decoded) / (1024 * 1024)
                raise ImageProcessingError(
                    f"Image data too large: {actual_mb:.1f}MB (max: {max_mb:.0f}MB)",
                    image_source=filename,
                )
        except (ValueError, Exception) as e:
            if isinstance(e, ImageProcessingError):
                raise
            raise ImageProcessingError(
                f"Invalid base64 data: {e}",
                image_source=filename,
            )

        return mime_type, data

    def resize_image_if_needed(
        self,
        image_path: str | Path,
    ) -> tuple[str, str]:
        """Resize image if it exceeds max dimensions, then encode.

        Args:
            image_path: Path to the image file.

        Returns:
            Tuple of (mime_type, base64_string).

        Raises:
            ImageProcessingError: If resizing fails.
        """
        path = self.validate_image_path(image_path)
        mime_type = SUPPORTED_IMAGE_TYPES.get(path.suffix.lower(), "image/png")

        try:
            from PIL import Image

            with Image.open(path) as img:
                width, height = img.size
                needs_resize = (
                    width > self.max_width or height > self.max_height
                )

                if needs_resize:
                    # Calculate new dimensions maintaining aspect ratio
                    ratio = min(
                        self.max_width / width,
                        self.max_height / height,
                    )
                    new_width = int(width * ratio)
                    new_height = int(height * ratio)
                    img = img.resize(
                        (new_width, new_height),
                        Image.Resampling.LANCZOS,
                    )

                # Convert to RGB if necessary (for JPEG output)
                if img.mode in ("RGBA", "P", "LA"):
                    # For PNG with transparency, keep as PNG
                    if mime_type == "image/png":
                        buffer = io.BytesIO()
                        img.save(buffer, format="PNG", optimize=True)
                    else:
                        background = Image.new("RGB", img.size, (255, 255, 255))
                        if img.mode == "RGBA":
                            background.paste(img, mask=img.split()[3])
                        elif img.mode == "LA":
                            background.paste(img, mask=img.split()[1])
                        else:
                            background.paste(img)
                        buffer = io.BytesIO()
                        background.save(
                            buffer,
                            format="JPEG",
                            quality=self.jpeg_quality,
                            optimize=True,
                        )
                        mime_type = "image/jpeg"
                else:
                    buffer = io.BytesIO()
                    if mime_type == "image/png":
                        img.save(buffer, format="PNG", optimize=True)
                    else:
                        img.save(
                            buffer,
                            format="JPEG",
                            quality=self.jpeg_quality,
                            optimize=True,
                        )
                        mime_type = "image/jpeg"

                image_data = buffer.getvalue()
                b64_str = base64.b64encode(image_data).decode("utf-8")
                return mime_type, b64_str

        except ImportError:
            # PIL not available, fall back to simple encoding
            logger.warning("PIL not available, skipping resize")
            return self.encode_image_to_base64(path)
        except Exception as e:
            if isinstance(e, ImageProcessingError):
                raise
            raise ImageProcessingError(
                f"Failed to resize image: {e}",
                image_source=str(path),
            )


class MultiModalProcessor:
    """High-level multi-modal content processor.

    Orchestrates image processing and content block building
    for LangChain message construction.
    """

    def __init__(
        self,
        image_processor: ImageProcessor | None = None,
        vlm_model_name: str | None = None,
    ) -> None:
        """Initialize the multi-modal processor.

        Args:
            image_processor: Custom ImageProcessor instance.
            vlm_model_name: Name of the VLM model for capability detection.
        """
        self._image_processor = image_processor or ImageProcessor()
        self._vlm_model_name = vlm_model_name
        self._is_vlm = self._detect_vlm_capability(vlm_model_name)

    def _detect_vlm_capability(self, model_name: str | None) -> bool:
        """Detect if the model supports vision/multi-modal input.

        Args:
            model_name: The model name to check.

        Returns:
            True if the model supports vision input.
        """
        if not model_name:
            return False

        model_lower = model_name.lower()
        return any(pattern in model_lower for pattern in VLM_MODEL_PATTERNS)

    @property
    def is_vlm(self) -> bool:
        """Check if the current model supports vision."""
        return self._is_vlm

    @property
    def vlm_model_name(self) -> str | None:
        """Get the current VLM model name."""
        return self._vlm_model_name

    @vlm_model_name.setter
    def vlm_model_name(self, value: str | None) -> None:
        """Set the VLM model name and update capability detection."""
        self._vlm_model_name = value
        self._is_vlm = self._detect_vlm_capability(value)

    def build_text_content(self, text: str) -> list[dict[str, Any]]:
        """Build content blocks for text-only input.

        Args:
            text: The text content.

        Returns:
            List of content block dictionaries.
        """
        return [{"type": "text", "text": text}]

    def build_image_content(
        self,
        mime_type: str,
        base64_data: str,
    ) -> dict[str, Any]:
        """Build a single image content block.

        Args:
            mime_type: The image MIME type.
            base64_data: The base64-encoded image data.

        Returns:
            Image content block dictionary.
        """
        data_url = f"data:{mime_type};base64,{base64_data}"
        return {
            "type": "image_url",
            "image_url": {"url": data_url},
        }

    def build_multimodal_content(
        self,
        text: str,
        image_blocks: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Build combined text + image content blocks.

        Args:
            text: The text prompt.
            image_blocks: Pre-built image content blocks.

        Returns:
            List of content block dictionaries for HumanMessage.
        """
        content: list[dict[str, Any]] = []

        # Add text content first
        if text.strip():
            content.append({"type": "text", "text": text})

        # Add image content
        content.extend(image_blocks)

        return content

    async def process_image_path(
        self,
        image_path: str | Path,
    ) -> dict[str, Any]:
        """Process an image from a file path.

        Args:
            image_path: Path to the image file.

        Returns:
            Image content block dictionary.

        Raises:
            ImageProcessingError: If processing fails.
        """
        mime_type, b64_data = self._image_processor.resize_image_if_needed(
            image_path
        )
        return self.build_image_content(mime_type, b64_data)

    async def process_image_base64(
        self,
        base64_str: str,
        mime_type: str | None = None,
        filename: str = "image",
    ) -> dict[str, Any]:
        """Process an image from base64 data.

        Args:
            base64_str: Base64-encoded image data.
            mime_type: Optional MIME type override.
            filename: Original filename for type detection.

        Returns:
            Image content block dictionary.

        Raises:
            ImageProcessingError: If processing fails.
        """
        validated_mime, validated_b64 = self._image_processor.encode_base64_data(
            base64_str, mime_type, filename
        )
        return self.build_image_content(validated_mime, validated_b64)

    async def process_input(
        self,
        text: str = "",
        image_paths: list[str | Path] | None = None,
        image_base64_list: list[tuple[str, str]] | None = None,
    ) -> str | list[dict[str, Any]]:
        """Process multi-modal input and build content for HumanMessage.

        If no images are provided, returns plain text string.
        If images are provided, returns content blocks list.

        Args:
            text: The text prompt.
            image_paths: List of image file paths.
            image_base64_list: List of (filename, base64_data) tuples.

        Returns:
            Either a plain text string or a list of content blocks.

        Raises:
            ImageProcessingError: If any image processing fails.
        """
        image_blocks: list[dict[str, Any]] = []

        # Process image file paths
        if image_paths:
            for path in image_paths:
                block = await self.process_image_path(path)
                image_blocks.append(block)

        # Process base64 image data
        if image_base64_list:
            for filename, b64_data in image_base64_list:
                block = await self.process_image_base64(
                    b64_data, filename=filename
                )
                image_blocks.append(block)

        # If no images, return plain text
        if not image_blocks:
            return text

        # If model doesn't support VLM, warn and degrade gracefully
        if not self._is_vlm:
            logger.warning(
                "multimodal.images_without_vlm",
                model=self._vlm_model_name,
                image_count=len(image_blocks),
            )
            # Fallback: describe images as text placeholders
            image_descriptions = []
            for i, _ in enumerate(image_blocks):
                image_descriptions.append(f"[Image {i + 1}]")
            combined_text = text
            if image_descriptions:
                combined_text += "\n\n" + "\n".join(image_descriptions)
            return combined_text

        # Build multi-modal content blocks
        return self.build_multimodal_content(text, image_blocks)

    def extract_text_from_content(
        self,
        content: str | list[dict[str, Any]],
    ) -> str:
        """Extract text from possibly multi-modal content.

        Args:
            content: Either a plain text string or content blocks list.

        Returns:
            Extracted text content.
        """
        if isinstance(content, str):
            return content

        texts: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                texts.append(block.get("text", ""))
        return "\n".join(texts)

    def extract_image_count(
        self,
        content: str | list[dict[str, Any]],
    ) -> int:
        """Count images in multi-modal content.

        Args:
            content: Either a plain text string or content blocks list.

        Returns:
            Number of image blocks.
        """
        if isinstance(content, str):
            return 0

        return sum(
            1
            for block in content
            if isinstance(block, dict) and block.get("type") == "image_url"
        )

    def is_multimodal_content(
        self,
        content: str | list[dict[str, Any]],
    ) -> bool:
        """Check if content is multi-modal (contains images).

        Args:
            content: Content to check.

        Returns:
            True if content contains image blocks.
        """
        return isinstance(content, list) and any(
            isinstance(block, dict) and block.get("type") == "image_url"
            for block in content
        )

    def has_images(
        self,
        image_paths: list[str | Path] | None = None,
        image_base64_list: list[tuple[str, str]] | None = None,
    ) -> bool:
        """Check if request contains images based on input parameters.

        Args:
            image_paths: List of image file paths.
            image_base64_list: List of (filename, base64_data) tuples.

        Returns:
            True if any images are provided.
        """
        return bool(image_paths or image_base64_list)

    def get_required_capability(
        self,
        text: str = "",
        image_paths: list[str | Path] | None = None,
        image_base64_list: list[tuple[str, str]] | None = None,
    ) -> str:
        """Determine required model capability based on input.

        Args:
            text: Input text.
            image_paths: List of image file paths.
            image_base64_list: List of (filename, base64_data) tuples.

        Returns:
            "text" or "multimodal" indicating required capability.
        """
        if image_paths or image_base64_list:
            return "multimodal"
        return "text"


# ==================== Singleton Management ====================

_instance: MultiModalProcessor | None = None


def get_multimodal_processor(
    model_name: str | None = None,
) -> MultiModalProcessor:
    """Get the global MultiModalProcessor instance.

    Args:
        model_name: Optional model name to update VLM detection.

    Returns:
        The global MultiModalProcessor instance.
    """
    global _instance
    if _instance is None:
        _instance = MultiModalProcessor(vlm_model_name=model_name)
    elif model_name is not None and model_name != _instance.vlm_model_name:
        _instance.vlm_model_name = model_name
    return _instance


def reset_multimodal_processor() -> None:
    """Reset the global MultiModalProcessor instance (for testing)."""
    global _instance
    _instance = None
