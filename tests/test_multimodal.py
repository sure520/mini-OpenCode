"""多模态输入处理单元测试。

This module tests:
1. ImageProcessor - 图片验证、编码、调整大小
2. MultiModalProcessor - 多模态内容构建
3. VLM capability detection
4. Chat model VLM support
5. ChatInput image path parsing
6. MultiModalMetrics - 多模态指标收集
"""

import base64
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from mini_opencode.services.multimodal import (
    SUPPORTED_IMAGE_TYPES,
    ImageProcessingError,
    ImageProcessor,
    MultiModalProcessor,
    get_multimodal_processor,
    reset_multimodal_processor,
)
from mini_opencode.models.chat_model import is_vlm_model, get_model_info


# ==================== Helper Fixtures ====================

def _create_test_image(
    tmp_path: Path,
    name: str = "test.png",
    width: int = 100,
    height: int = 100,
) -> Path:
    """Create a minimal valid PNG file for testing."""
    try:
        from PIL import Image as PILImage
        img = PILImage.new("RGB", (width, height), color="red")
        path = tmp_path / name
        img.save(path)
        return path
    except ImportError:
        # PIL not available, create minimal PNG manually
        # Minimal valid 1x1 PNG
        import struct
        import zlib

        def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
            chunk_len = struct.pack(">I", len(data))
            crc = struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)
            return chunk_len + chunk_type + data + crc

        signature = b"\x89PNG\r\n\x1a\n"
        ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
        ihdr = _png_chunk(b"IHDR", ihdr_data)

        raw_data = b""
        for y in range(height):
            raw_data += b"\x00"  # filter byte
            raw_data += b"\xff\x00\x00" * width  # red pixels

        compressed = zlib.compress(raw_data)
        idat = _png_chunk(b"IDAT", compressed)
        iend = _png_chunk(b"IEND", b"")

        path = tmp_path / name
        path.write_bytes(signature + ihdr + idat + iend)
        return path


def _get_test_base64(tmp_path: Path) -> str:
    """Get base64 string of a test image."""
    path = _create_test_image(tmp_path)
    return base64.b64encode(path.read_bytes()).decode("utf-8")


# ==================== ImageProcessor Tests ====================

class TestImageProcessor:
    """测试图片处理器。"""

    def test_validate_valid_image(self, tmp_path):
        """测试验证有效图片路径。"""
        processor = ImageProcessor()
        path = _create_test_image(tmp_path)
        result = processor.validate_image_path(path)
        assert result == path

    def test_validate_nonexistent_path(self, tmp_path):
        """测试验证不存在的路径。"""
        processor = ImageProcessor()
        with pytest.raises(ImageProcessingError, match="not found"):
            processor.validate_image_path(tmp_path / "nonexistent.png")

    def test_validate_unsupported_format(self, tmp_path):
        """测试验证不支持的格式。"""
        processor = ImageProcessor()
        txt_file = tmp_path / "test.txt"
        txt_file.write_text("hello")
        with pytest.raises(ImageProcessingError, match="Unsupported"):
            processor.validate_image_path(txt_file)

    def test_validate_relative_path(self, tmp_path):
        """测试验证相对路径会被转为绝对路径。"""
        processor = ImageProcessor()
        path = _create_test_image(tmp_path)
        # The path should be converted to absolute
        result = processor.validate_image_path(path)
        assert result.is_absolute()

    def test_encode_image_to_base64(self, tmp_path):
        """测试图片编码为base64。"""
        processor = ImageProcessor()
        path = _create_test_image(tmp_path)
        mime_type, b64_str = processor.encode_image_to_base64(path)
        assert mime_type == "image/png"
        assert len(b64_str) > 0
        # Verify it's valid base64
        decoded = base64.b64decode(b64_str)
        assert len(decoded) > 0

    def test_encode_base64_data(self, tmp_path):
        """测试处理base64数据。"""
        processor = ImageProcessor()
        b64_str = _get_test_base64(tmp_path)
        mime_type, validated = processor.encode_base64_data(
            b64_str, mime_type="image/png"
        )
        assert mime_type == "image/png"
        assert validated == b64_str

    def test_encode_base64_data_with_data_url(self, tmp_path):
        """测试处理带data URL前缀的base64数据。"""
        processor = ImageProcessor()
        b64_str = _get_test_base64(tmp_path)
        data_url = f"data:image/png;base64,{b64_str}"
        mime_type, validated = processor.encode_base64_data(data_url)
        assert mime_type == "image/png"
        assert validated == b64_str

    def test_encode_base64_data_empty(self):
        """测试空base64数据。"""
        processor = ImageProcessor()
        with pytest.raises(ImageProcessingError, match="Empty"):
            processor.encode_base64_data("")

    def test_supported_types(self):
        """测试支持的图片类型。"""
        assert ".png" in SUPPORTED_IMAGE_TYPES
        assert ".jpg" in SUPPORTED_IMAGE_TYPES
        assert ".jpeg" in SUPPORTED_IMAGE_TYPES
        assert ".gif" in SUPPORTED_IMAGE_TYPES
        assert ".webp" in SUPPORTED_IMAGE_TYPES


# ==================== MultiModalProcessor Tests ====================

class TestMultiModalProcessor:
    """测试多模态处理器。"""

    def test_vlm_detection(self):
        """测试VLM模型检测。"""
        # VLM models
        assert MultiModalProcessor(vlm_model_name="gpt-4o").is_vlm is True
        assert MultiModalProcessor(vlm_model_name="deepseek-vl-chat").is_vlm is True
        assert MultiModalProcessor(vlm_model_name="qwen2.5-vl-72b").is_vlm is True
        assert MultiModalProcessor(vlm_model_name="claude-3-5-sonnet").is_vlm is True

        # Non-VLM models
        assert MultiModalProcessor(vlm_model_name="deepseek-chat").is_vlm is False
        assert MultiModalProcessor(vlm_model_name="gpt-3.5-turbo").is_vlm is False

    def test_vlm_detection_none(self):
        """测试无模型名称时的VLM检测。"""
        processor = MultiModalProcessor()
        assert processor.is_vlm is False

    def test_vlm_model_name_setter(self):
        """测试VLM模型名称设置器。"""
        processor = MultiModalProcessor()
        assert processor.is_vlm is False

        processor.vlm_model_name = "gpt-4o"
        assert processor.is_vlm is True

        processor.vlm_model_name = "deepseek-chat"
        assert processor.is_vlm is False

    def test_build_text_content(self):
        """测试构建文本内容。"""
        processor = MultiModalProcessor()
        blocks = processor.build_text_content("Hello world")
        assert len(blocks) == 1
        assert blocks[0]["type"] == "text"
        assert blocks[0]["text"] == "Hello world"

    def test_build_image_content(self):
        """测试构建图片内容。"""
        processor = MultiModalProcessor()
        block = processor.build_image_content("image/png", "abc123")
        assert block["type"] == "image_url"
        assert "data:image/png;base64,abc123" in block["image_url"]["url"]

    def test_build_multimodal_content(self):
        """测试构建多模态内容。"""
        processor = MultiModalProcessor()
        image_block = processor.build_image_content("image/png", "abc123")
        blocks = processor.build_multimodal_content(
            text="Describe this image",
            image_blocks=[image_block],
        )
        assert len(blocks) == 2
        assert blocks[0]["type"] == "text"
        assert blocks[1]["type"] == "image_url"

    def test_build_multimodal_content_no_text(self):
        """测试无文本时构建多模态内容。"""
        processor = MultiModalProcessor()
        image_block = processor.build_image_content("image/png", "abc123")
        blocks = processor.build_multimodal_content(
            text="",
            image_blocks=[image_block],
        )
        assert len(blocks) == 1
        assert blocks[0]["type"] == "image_url"

    @pytest.mark.asyncio
    async def test_process_input_text_only(self):
        """测试纯文本输入处理。"""
        processor = MultiModalProcessor(vlm_model_name="gpt-4o")
        result = await processor.process_input(text="Hello world")
        assert isinstance(result, str)
        assert result == "Hello world"

    @pytest.mark.asyncio
    async def test_process_input_with_images_vlm(self, tmp_path):
        """测试有VLM时带图片的输入处理。"""
        processor = MultiModalProcessor(vlm_model_name="gpt-4o")
        path = _create_test_image(tmp_path)
        result = await processor.process_input(
            text="What's in this image?",
            image_paths=[path],
        )
        assert isinstance(result, list)
        assert len(result) == 2  # text + image
        assert result[0]["type"] == "text"
        assert result[1]["type"] == "image_url"

    @pytest.mark.asyncio
    async def test_process_input_with_images_no_vlm(self, tmp_path):
        """测试无VLM时带图片的输入处理(应降级为文本)。"""
        processor = MultiModalProcessor(vlm_model_name="deepseek-chat")
        path = _create_test_image(tmp_path)
        result = await processor.process_input(
            text="What's in this image?",
            image_paths=[path],
        )
        # Should degrade to text with image placeholder
        assert isinstance(result, str)
        assert "What's in this image?" in result
        assert "[Image" in result

    @pytest.mark.asyncio
    async def test_process_input_base64(self, tmp_path):
        """测试base64图片输入处理。"""
        processor = MultiModalProcessor(vlm_model_name="gpt-4o")
        b64_str = _get_test_base64(tmp_path)
        result = await processor.process_input(
            text="Describe this",
            image_base64_list=[("test.png", b64_str)],
        )
        assert isinstance(result, list)
        assert len(result) == 2

    def test_extract_text_from_string(self):
        """测试从字符串提取文本。"""
        processor = MultiModalProcessor()
        assert processor.extract_text_from_content("hello") == "hello"

    def test_extract_text_from_blocks(self):
        """测试从内容块提取文本。"""
        processor = MultiModalProcessor()
        blocks = [
            {"type": "text", "text": "Hello"},
            {"type": "image_url", "image_url": {"url": "data:..."}},
            {"type": "text", "text": "World"},
        ]
        assert processor.extract_text_from_content(blocks) == "Hello\nWorld"

    def test_extract_image_count_string(self):
        """测试字符串内容的图片计数。"""
        processor = MultiModalProcessor()
        assert processor.extract_image_count("hello") == 0

    def test_extract_image_count_blocks(self):
        """测试内容块的图片计数。"""
        processor = MultiModalProcessor()
        blocks = [
            {"type": "text", "text": "Hello"},
            {"type": "image_url", "image_url": {"url": "data:..."}},
            {"type": "image_url", "image_url": {"url": "data:..."}},
        ]
        assert processor.extract_image_count(blocks) == 2

    def test_is_multimodal_content(self):
        """测试多模态内容检测。"""
        processor = MultiModalProcessor()
        assert processor.is_multimodal_content("hello") is False
        assert processor.is_multimodal_content([{"type": "text", "text": "hi"}]) is False
        assert processor.is_multimodal_content([
            {"type": "text", "text": "hi"},
            {"type": "image_url", "image_url": {"url": "data:..."}},
        ]) is True


# ==================== VLM Model Detection Tests ====================

class TestVLMDetection:
    """测试VLM模型检测功能。"""

    def test_is_vlm_model_openai(self):
        """测试OpenAI VLM模型检测。"""
        assert is_vlm_model("gpt-4o") is True
        assert is_vlm_model("gpt-4o-mini") is True
        assert is_vlm_model("gpt-4-turbo") is True
        assert is_vlm_model("gpt-4-vision-preview") is True

    def test_is_vlm_model_deepseek(self):
        """测试DeepSeek VLM模型检测。"""
        assert is_vlm_model("deepseek-vl-chat") is True
        assert is_vlm_model("deepseek-chat") is False

    def test_is_vlm_model_qwen(self):
        """测试Qwen VLM模型检测。"""
        assert is_vlm_model("qwen2.5-vl-72b-instruct") is True
        assert is_vlm_model("qwen3.5-plus") is True

    def test_is_vlm_model_claude(self):
        """测试Claude VLM模型检测。"""
        assert is_vlm_model("claude-3-5-sonnet-20241022") is True
        assert is_vlm_model("claude-4-opus") is True

    def test_is_vlm_model_kimi(self):
        """测试Kimi VLM模型检测。"""
        assert is_vlm_model("kimi-vl-audio") is True
        assert is_vlm_model("kimi-k2.5") is False


# ==================== ChatInput Image Path Parsing Tests ====================

class TestChatInputParsing:
    """测试聊天输入图片路径解析。"""

    def test_parse_single_image_path(self):
        """测试解析单个图片路径。"""
        from mini_opencode.cli.components.chat.chat_input import parse_image_paths
        text, paths = parse_image_paths("/image screenshot.png What is this?")
        assert "screenshot.png" in paths
        assert "What is this?" in text

    def test_parse_multiple_image_paths(self):
        """测试解析多个图片路径。"""
        from mini_opencode.cli.components.chat.chat_input import parse_image_paths
        text, paths = parse_image_paths(
            "Look at /image a.png and /image b.png"
        )
        assert len(paths) == 2
        assert "a.png" in paths
        assert "b.png" in paths

    def test_parse_no_image_paths(self):
        """测试无图片路径的解析。"""
        from mini_opencode.cli.components.chat.chat_input import parse_image_paths
        text, paths = parse_image_paths("Hello world")
        assert text == "Hello world"
        assert len(paths) == 0

    def test_parse_quoted_image_path(self):
        """测试带引号的图片路径解析。"""
        from mini_opencode.cli.components.chat.chat_input import parse_image_paths
        text, paths = parse_image_paths('/image "my screenshot.png" What is this?')
        assert "my screenshot.png" in paths


# ==================== MultiModalMetrics Tests ====================

class TestMultiModalMetrics:
    """测试多模态指标收集。"""

    def test_record_text_input(self):
        """测试记录文本输入。"""
        from mini_opencode.services.evaluation import MetricsCollector
        collector = MetricsCollector()
        collector.record_multimodal_input(
            input_type="text",
            image_count=0,
            processing_latency_ms=10,
            success=True,
        )
        stats = collector.multimodal.get_stats(hours=1)
        assert stats["total_inputs"] == 1
        assert stats["multimodal_inputs"] == 0

    def test_record_image_input(self):
        """测试记录图片输入。"""
        from mini_opencode.services.evaluation import MetricsCollector
        collector = MetricsCollector()
        collector.record_multimodal_input(
            input_type="multimodal",
            image_count=2,
            processing_latency_ms=150,
            success=True,
            model_used="gpt-4o",
        )
        stats = collector.multimodal.get_stats(hours=1)
        assert stats["total_inputs"] == 1
        assert stats["multimodal_inputs"] == 1
        assert stats["total_images_processed"] == 2
        assert stats["vlm_model_used"] == "gpt-4o"

    def test_multimodal_ratio(self):
        """测试多模态比率计算。"""
        from mini_opencode.services.evaluation import MetricsCollector
        collector = MetricsCollector()
        # 3 text inputs
        for _ in range(3):
            collector.record_multimodal_input(
                input_type="text", image_count=0,
                processing_latency_ms=10, success=True,
            )
        # 1 multimodal input
        collector.record_multimodal_input(
            input_type="multimodal", image_count=1,
            processing_latency_ms=100, success=True,
        )
        stats = collector.multimodal.get_stats(hours=1)
        assert stats["multimodal_ratio"] == 0.25


# ==================== Singleton Tests ====================

class TestSingleton:
    """测试单例管理。"""

    def test_get_multimodal_processor(self):
        """测试获取多模态处理器。"""
        reset_multimodal_processor()
        processor = get_multimodal_processor()
        assert processor is not None

        # Same instance
        processor2 = get_multimodal_processor()
        assert processor is processor2

    def test_get_with_model_name(self):
        """测试带模型名称获取。"""
        reset_multimodal_processor()
        processor = get_multimodal_processor(model_name="gpt-4o")
        assert processor.is_vlm is True

        # Update model name
        processor2 = get_multimodal_processor(model_name="deepseek-chat")
        assert processor2.is_vlm is False

    def test_reset(self):
        """测试重置。"""
        processor1 = get_multimodal_processor()
        reset_multimodal_processor()
        processor2 = get_multimodal_processor()
        assert processor1 is not processor2
