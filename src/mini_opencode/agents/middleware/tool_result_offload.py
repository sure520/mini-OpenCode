"""Large tool-result offload middleware.

Intercepts every tool call via :meth:`AgentMiddleware.awrap_tool_call` and,
when a result exceeds a token threshold, offloads the full content to disk and
replaces the in-context message with a compact head/tail preview plus a pointer
to the saved file. This keeps large tool outputs (file dumps, verbose shell
logs, crawl results) from bloating the context window while remaining fully
recoverable by the LLM via the ``read`` tool.

Two per-result paths mirror the mainstream deep-agent design:

- ``read`` results: the full content already lives at the file the tool read,
    so no new file is written — the message is sliced to a head preview with a
    notice pointing back to the original path.
- Any other result: the full content is written under
    ``.mini-opencode/large_tool_results/{tool_call_id}.txt`` and the message is
    replaced by a preview stub referencing that path.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, override

import structlog
from langchain_core.messages import ToolMessage

from langchain.agents.middleware.types import AgentMiddleware, ToolCallRequest

from mini_opencode import project
from mini_opencode.config import get_config_section
from mini_opencode.services.context_window import TokenCounter

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

logger = structlog.get_logger()

_DEFAULT_THRESHOLD_TOKENS = 4000
_OFFLOAD_SUBDIR = "large_tool_results"
_PREVIEW_HEAD_LINES = 8
_PREVIEW_TAIL_LINES = 8
_READ_SLICE_CHARS = 4000

_OFFLOAD_MSG = """[Tool result too large — offloaded to disk]
The full result of tool call {tool_call_id} was saved to:
  {file_path}
Use the `read` tool to inspect it in parts, e.g. read(path="{file_path}", read_range=[1, 200]).

Preview (head + tail of the full result):
{preview}
"""

_READ_TRUNCATION_MSG = (
    "{preview}\n\n"
    "[Output truncated due to context window size limits. "
    "The full content is at {original_path}. "
    "Use the `read` tool with read_range to retrieve specific portions, "
    "e.g. read(path=\"{original_path}\", read_range=[1, 200]).]"
)


def is_offload_enabled() -> bool:
    """Check whether large tool-result offloading is enabled (default: True)."""
    cfg = get_config_section(["workflow", "tool_result_offload"])
    if isinstance(cfg, dict):
        return bool(cfg.get("enabled", True))
    return True


def get_offload_threshold_tokens() -> int:
    """Return the token threshold above which a result is offloaded."""
    cfg = get_config_section(["workflow", "tool_result_offload"])
    if isinstance(cfg, dict):
        value = cfg.get("threshold_tokens", _DEFAULT_THRESHOLD_TOKENS)
        if isinstance(value, int) and value > 0:
            return value
    return _DEFAULT_THRESHOLD_TOKENS


def _sanitize_id(tool_call_id: str) -> str:
    """Make a tool-call id safe to use as a file name."""
    return re.sub(r"[^A-Za-z0-9_.-]", "_", tool_call_id) or "unknown"


def _create_preview(
    content: str,
    *,
    head_lines: int = _PREVIEW_HEAD_LINES,
    tail_lines: int = _PREVIEW_TAIL_LINES,
) -> str:
    """Build a head+tail preview with a truncation marker for the omitted middle."""
    lines = content.splitlines()
    if len(lines) <= head_lines + tail_lines:
        return content
    head = "\n".join(lines[:head_lines])
    tail = "\n".join(lines[-tail_lines:])
    omitted = len(lines) - head_lines - tail_lines
    return f"{head}\n... [{omitted} lines truncated] ...\n{tail}"


class ToolResultOffloadMiddleware(AgentMiddleware):
    """Offload oversized tool results to disk, leaving a recoverable preview."""

    def __init__(
        self,
        *,
        threshold_tokens: int | None = None,
        offload_dir: Path | None = None,
        token_counter: TokenCounter | None = None,
        enabled: bool = True,
    ) -> None:
        """Initialise the middleware.

        Args:
            threshold_tokens: Token count above which a result is offloaded.
                Falls back to the configured value when omitted.
            offload_dir: Directory for offloaded files. Defaults to
                ``<project_root>/.mini-opencode/large_tool_results``.
            token_counter: Counter used to size results (a default is built
                when omitted).
            enabled: Whether the middleware performs any offloading.
        """
        self.threshold_tokens: int = threshold_tokens or get_offload_threshold_tokens()
        self.offload_dir: Path = offload_dir or (
            Path(project.root_dir) / ".mini-opencode" / _OFFLOAD_SUBDIR
        )
        self.token_counter: TokenCounter = token_counter or TokenCounter()
        self.enabled: bool = enabled

    @property
    @override
    def name(self) -> str:
        return "ToolResultOffloadMiddleware"

    @override
    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: "Callable[[ToolCallRequest], Awaitable[ToolMessage | Any]]",
    ) -> ToolMessage | Any:
        """Run the tool, then offload its result when it is too large.

        Args:
            request: The tool-call request (``tool_call`` carries name/args/id).
            handler: The downstream handler that actually runs the tool.

        Returns:
            The original result, or a preview :class:`ToolMessage` when the
            result was offloaded.
        """
        result = await handler(request)
        if not self.enabled or not isinstance(result, ToolMessage):
            return result
        if not isinstance(result.content, str):
            return result

        content = result.content
        if self.token_counter.count(content) < self.threshold_tokens:
            return result

        tc = request.tool_call
        tool_name = tc.get("name", "") or ""
        args = tc.get("args", {}) or {}

        if tool_name == "read":
            original_path = args.get("path")
            if isinstance(original_path, str) and original_path:
                return self._slice_read_result(result, content, original_path)

        return self._offload_result(result, content)

    def _slice_read_result(
        self, message: ToolMessage, content: str, original_path: str
    ) -> ToolMessage:
        """Slice a ``read`` result to a head preview pointing back to the file."""
        preview = content[:_READ_SLICE_CHARS]
        new_content = _READ_TRUNCATION_MSG.format(
            preview=preview, original_path=original_path
        )
        logger.info(
            "tool_result_sliced",
            tool="read",
            original_path=original_path,
            original_chars=len(content),
        )
        return self._rebuild(message, new_content)

    def _offload_result(self, message: ToolMessage, content: str) -> ToolMessage:
        """Write the full result to disk and return a preview stub.

        Falls back to the original message when the disk write fails, so a
        storage error never drops the tool result.
        """
        tc_id = message.tool_call_id or "unknown"
        file_path = self.offload_dir / f"{_sanitize_id(tc_id)}.txt"
        try:
            self.offload_dir.mkdir(parents=True, exist_ok=True)
            _ = file_path.write_text(content, encoding="utf-8")
        except OSError as exc:
            logger.warning("tool_result_offload_failed", error=str(exc))
            return message

        new_content = _OFFLOAD_MSG.format(
            tool_call_id=tc_id,
            file_path=str(file_path),
            preview=_create_preview(content),
        )
        logger.info(
            "tool_result_offloaded",
            tool=message.name,
            file_path=str(file_path),
            original_chars=len(content),
        )
        return self._rebuild(message, new_content)

    @staticmethod
    def _rebuild(message: ToolMessage, new_content: str) -> ToolMessage:
        """Rebuild a ToolMessage with new content, preserving identity fields."""
        return ToolMessage(
            content=new_content,
            tool_call_id=message.tool_call_id,
            name=message.name,
            id=message.id,
            status=message.status,
            artifact=message.artifact,
        )
