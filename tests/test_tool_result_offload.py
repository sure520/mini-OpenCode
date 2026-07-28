"""Tests for the large tool-result offload middleware."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.messages import ToolMessage

from mini_opencode.agents.middleware.tool_result_offload import (
    ToolResultOffloadMiddleware,
    _create_preview,
    _sanitize_id,
)
from mini_opencode.services.context_window import TokenCounter


def _request(name: str, args: dict, tc_id: str = "call_1") -> SimpleNamespace:
    return SimpleNamespace(
        tool_call={"name": name, "args": args, "id": tc_id},
        tool=None,
        state={},
        runtime=None,
    )


def _handler_returning(content: str, tc_id: str = "call_1", name: str = "bash"):
    async def _handler(request: SimpleNamespace) -> ToolMessage:
        return ToolMessage(content=content, tool_call_id=tc_id, name=name)

    return _handler


def _middleware(tmp_path: Path, threshold: int = 50) -> ToolResultOffloadMiddleware:
    return ToolResultOffloadMiddleware(
        threshold_tokens=threshold,
        offload_dir=tmp_path / "large_tool_results",
        token_counter=TokenCounter(),
        enabled=True,
    )


@pytest.mark.asyncio
async def test_small_result_passes_through(tmp_path: Path) -> None:
    """A result below the threshold is returned unchanged."""
    mw = _middleware(tmp_path, threshold=1000)
    result = await mw.awrap_tool_call(
        _request("bash", {"command": "echo hi"}), _handler_returning("hi")
    )
    assert result.content == "hi"
    assert not (tmp_path / "large_tool_results").exists()


@pytest.mark.asyncio
async def test_large_result_offloaded_to_disk(tmp_path: Path) -> None:
    """A large non-read result is written to disk and replaced by a preview."""
    big = "\n".join(f"line {i}" for i in range(500))
    mw = _middleware(tmp_path, threshold=50)
    result = await mw.awrap_tool_call(
        _request("bash", {"command": "cat big"}, tc_id="call_big"),
        _handler_returning(big, tc_id="call_big"),
    )
    offloaded = tmp_path / "large_tool_results" / "call_big.txt"
    assert offloaded.exists()
    assert offloaded.read_text(encoding="utf-8") == big
    assert "offloaded to disk" in result.content
    assert str(offloaded) in result.content
    # Identity fields preserved.
    assert result.tool_call_id == "call_big"


@pytest.mark.asyncio
async def test_read_result_points_back_to_original_path(tmp_path: Path) -> None:
    """A large read result is sliced and points back to its file, not re-written."""
    big = "\n".join(f"content {i}" for i in range(500))
    mw = _middleware(tmp_path, threshold=50)
    result = await mw.awrap_tool_call(
        _request("read", {"path": "/proj/some_file.py"}, tc_id="call_read"),
        _handler_returning(big, tc_id="call_read", name="read"),
    )
    # No new offload file for read results.
    assert not (tmp_path / "large_tool_results" / "call_read.txt").exists()
    assert "/proj/some_file.py" in result.content
    assert "read_range" in result.content


@pytest.mark.asyncio
async def test_disabled_middleware_is_noop(tmp_path: Path) -> None:
    """When disabled, even a large result is returned unchanged."""
    big = "x\n" * 5000
    mw = _middleware(tmp_path, threshold=10)
    mw.enabled = False
    result = await mw.awrap_tool_call(
        _request("bash", {"command": "cat big"}), _handler_returning(big)
    )
    assert result.content == big


@pytest.mark.asyncio
async def test_non_tool_message_passes_through(tmp_path: Path) -> None:
    """A non-ToolMessage result is returned unchanged."""
    mw = _middleware(tmp_path, threshold=10)

    async def _handler(request: SimpleNamespace) -> str:
        return "raw string result"

    result = await mw.awrap_tool_call(_request("bash", {}), _handler)
    assert result == "raw string result"


def test_create_preview_head_and_tail() -> None:
    """Preview keeps head + tail and marks the truncated middle."""
    content = "\n".join(str(i) for i in range(100))
    preview = _create_preview(content, head_lines=3, tail_lines=3)
    assert preview.startswith("0\n1\n2")
    assert preview.endswith("97\n98\n99")
    assert "lines truncated" in preview


def test_sanitize_id_strips_unsafe_chars() -> None:
    """Unsafe filename characters are replaced; dots/dashes are kept."""
    assert _sanitize_id("call/x:y") == "call_x_y"
    assert _sanitize_id("") == "unknown"
