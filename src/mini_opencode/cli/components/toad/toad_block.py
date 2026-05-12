"""Conversation block widgets for the Toad-style UI.

Each block represents a discrete unit in the conversation stream:
- ``UserInputBlock`` – what the user typed
- ``AgentResponseBlock`` – AI reply (streaming Markdown)
- ``ToolCallBlock`` – tool invocation (collapsible)
- ``ShellResultBlock`` – shell command output
- ``FileContentBlock`` – file read result (bordered, with file path title)
- ``DiffBlock`` – file change diff preview
"""

from __future__ import annotations

import difflib
from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.message import Message
from textual.widget import Widget
from textual.widgets import Markdown, Static


# ---------------------------------------------------------------------------
# UserInputBlock
# ---------------------------------------------------------------------------


class UserInputBlock(Static):
    """A block showing the user's input text."""

    DEFAULT_CSS = """
    UserInputBlock {
        border-left: blank $secondary;
        background: $secondary 15%;
        padding: 1 1 1 0;
        margin: 1 1 1 0;
    }

    UserInputBlock .block-text {
        margin: 0 1 0 0;
        color: $text-secondary;
    }
    """

    def __init__(self, text: str, **kwargs: Any) -> None:
        kwargs.setdefault("markup", False)
        super().__init__(**kwargs)
        self._text = text

    def compose(self) -> ComposeResult:
        yield Static(self._text, classes="block-text", markup=False)


# ---------------------------------------------------------------------------
# AgentResponseBlock
# ---------------------------------------------------------------------------


class AgentResponseBlock(Static):
    """A block showing the AI agent's response with streaming Markdown.

    Streaming strategy (two paths):
    1. **stream_chunk(chunk)** – async, called during streaming with the
       *incremental* token text.  Uses ``MarkdownStream`` which only
       re-parses the last Markdown block and buffers rapid updates.
    2. **update_content(text)** – sync fallback for non-streaming updates
       (e.g. loading history).  Replaces the entire document via
       ``md.update()``.
    """

    DEFAULT_CSS = """
    AgentResponseBlock {
        min-height: 1;
        padding: 0 0 0 0;
        overflow-x: auto;
        scrollbar-size-horizontal: 0;
        layout: stream;
    }
    """

    def __init__(self, text: str = "", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._text = text
        self._stream: Markdown | None = None
        self._is_streaming = False

    def compose(self) -> ComposeResult:
        yield Markdown(self._text or " ", id="response-markdown")

    # ------------------------------------------------------------------
    # Streaming path (incremental chunks via MarkdownStream)
    # ------------------------------------------------------------------

    async def stream_chunk(self, chunk: str) -> None:
        """Append an *incremental* markdown chunk via MarkdownStream.

        MarkdownStream is designed for token-by-token input: it only
        re-parses the last block and buffers writes that arrive faster
        than the widget can render.

        Must be called from an async context (e.g. inside a Worker).
        """
        if not chunk:
            return
        self._text += chunk
        try:
            md = self.query_one("#response-markdown", Markdown)
            if self._stream is None:
                self._stream = Markdown.get_stream(md)
                self._is_streaming = True
            await self._stream.write(chunk)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Non-streaming fallback (full-text replace via md.update)
    # ------------------------------------------------------------------

    def update_content(self, text: str) -> None:
        """Replace the full markdown content (non-streaming fallback).

        Used when loading history or setting content that was not
        streamed token-by-token.
        """
        self._text = text
        try:
            md = self.query_one("#response-markdown", Markdown)
            md.update(text or " ")
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def finalize_streaming(self) -> None:
        """Stop the MarkdownStream after streaming completes."""
        if self._stream is not None:
            try:
                await self._stream.stop()
            except Exception:
                pass
            finally:
                self._stream = None
                self._is_streaming = False

    def on_remove(self) -> None:
        """Clean up stream when widget is removed."""
        if self._stream is not None:
            # Best-effort sync cleanup; stream will be GC'd anyway
            self._stream = None
            self._is_streaming = False


# ---------------------------------------------------------------------------
# ToolCallBlock
# ---------------------------------------------------------------------------


class ToolCallBlock(Static):
    """A collapsible block showing a tool call and its result.

    Click the header or press Enter to expand/collapse.
    """

    DEFAULT_CSS = """
    ToolCallBlock {
        margin: 0 0 0 1;
        width: 1fr;
        layout: stream;
        height: auto;
    }

    ToolCallBlock ToolCallHeader {
        color: $text-secondary;
        width: auto;
        max-width: 1fr;
        margin: 0 1 0 0;
        text-wrap: nowrap;
        text-overflow: ellipsis;
        padding: 0 0 0 1;
    }

    ToolCallBlock #tool-content {
        display: none;
        margin: 1 1 1 0;
    }

    ToolCallBlock.-expanded #tool-content {
        display: block;
    }

    ToolCallBlock.-expanded ToolCallHeader {
        text-wrap: wrap;
        text-overflow: fold;
    }
    """

    class Toggle(Message):
        """Sent when the tool call block is toggled."""

        def __init__(self, block: ToolCallBlock) -> None:
            self.block = block
            super().__init__()

    BINDINGS = [
        Binding("enter", "toggle", "Toggle", show=False),
    ]

    def __init__(
        self,
        tool_name: str,
        tool_args: dict[str, Any],
        tool_call_id: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.tool_name = tool_name
        self.tool_args = tool_args
        self.tool_call_id = tool_call_id
        self._header_text = self._format_header(tool_name, tool_args)
        self._result_widgets: list[Widget] = []

    def compose(self) -> ComposeResult:
        yield ToolCallHeader(self._header_text)
        with Vertical(id="tool-content"):
            pass  # Content added dynamically via mount_result

    def on_click(self) -> None:
        self.action_toggle()

    def action_toggle(self) -> None:
        self.toggle_class("-expanded")

    def _format_header(self, name: str, args: dict[str, Any]) -> str:
        """Format a concise tool call header."""
        match name:
            case "bash":
                return f"$ {args.get('command', name)}"
            case "read":
                return f"Read {args.get('path', '?')}"
            case "write":
                return f"Write {args.get('path', '?')}"
            case "edit":
                return f"Edit {args.get('path', '?')}"
            case "grep":
                return f"Search {args.get('pattern', '')} in {args.get('path', '.')}"
            case "ls":
                return f"List {args.get('path', '.')}"
            case "tree":
                return f"Tree {args.get('path', '.')}"
            case "todo_write":
                return "Update to-do list"
            case "web_search":
                return f"Web search: {args.get('query', '')}"
            case "web_crawl":
                return f"Web crawl: {args.get('url', '')}"
            case _:
                return f"Tool: {name}"

    def mount_result(self, widget: Widget) -> None:
        """Add a result widget inside the collapsible content area.

        Results are mounted but the block stays COLLAPSED by default.
        The user can click the header or press Enter to expand.
        """
        try:
            content = self.query_one("#tool-content", Vertical)
            content.mount(widget)
            self._result_widgets.append(widget)
        except Exception:
            pass


class ToolCallHeader(Static):
    """Header line for a ToolCallBlock."""

    DEFAULT_CSS = """
    ToolCallHeader {
        height: auto;
    }
    """

    def __init__(self, text: str = "", **kwargs: Any) -> None:
        kwargs.setdefault("markup", False)
        super().__init__(text, **kwargs)


# ---------------------------------------------------------------------------
# InvalidToolCallBlock
# ---------------------------------------------------------------------------


class InvalidToolCallBlock(Static):
    """Error block for tool calls that failed JSON parsing / schema validation.

    Unlike ``ToolCallBlock``, this is NOT collapsible and uses error styling
    to immediately draw the user's attention to the failure.
    """

    DEFAULT_CSS = """
    InvalidToolCallBlock {
        border-left: blank $error;
        background: $error 15%;
        padding: 1 1 1 0;
        margin: 1 1 1 1;
        height: auto;
    }

    InvalidToolCallBlock .invalid-tool-name {
        color: $text-error;
        text-style: bold;
    }

    InvalidToolCallBlock .invalid-tool-detail {
        color: $text-muted;
        margin-left: 2;
    }
    """

    def __init__(
        self,
        tool_name: str,
        raw_args: str,
        error: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._tool_name = tool_name
        self._raw_args = raw_args[:200]  # Truncate for display
        self._error = error or "Invalid tool call arguments"

    def compose(self) -> ComposeResult:
        yield Static(
            f"Tool call failed: {self._tool_name}",
            classes="invalid-tool-name",
        )
        yield Static(
            f"Args: {self._raw_args}",
            classes="invalid-tool-detail",
        )
        yield Static(
            f"Error: {self._error}",
            classes="invalid-tool-detail",
        )


# ---------------------------------------------------------------------------
# ShellResultBlock
# ---------------------------------------------------------------------------


class ShellResultBlock(Static):
    """A block showing shell command output."""

    DEFAULT_CSS = """
    ShellResultBlock {
        border-left: blank $primary;
        background: $foreground 4%;
        padding: 1 0;
        margin: 1 1 1 0;
    }

    ShellResultBlock .block-text {
        margin: 0 1 0 0;
        color: $text-primary;
    }
    """

    def __init__(self, text: str, **kwargs: Any) -> None:
        kwargs.setdefault("markup", False)
        super().__init__(**kwargs)
        self._text = text

    def compose(self) -> ComposeResult:
        yield Static(self._text, classes="block-text", markup=False)

    def append_output(self, text: str) -> None:
        """Append more output to this block."""
        self._text += text
        try:
            block_text = self.query_one(".block-text", Static)
            block_text.update(self._text)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# FileContentBlock
# ---------------------------------------------------------------------------


class FileContentBlock(VerticalScroll):
    """A block showing file content from a ``read`` tool call.

    Visually distinct from ShellResultBlock: uses a bordered panel
    with the file path as the border title, so the user can
    immediately tell this is file content, not agent output.
    """

    DEFAULT_CSS = """
    FileContentBlock {
        height: auto;
        max-height: 20;
        border: round $secondary 50%;
        border-title-color: $text-secondary;
        background: $surface 30%;
        padding: 1 1 0 1;
        border-title-style: italic;
        margin: 0 1 1 0;
    }

    FileContentBlock .block-text {
        color: $text-muted;
        margin: 0;
    }
    """

    def __init__(self, path: str, content: str, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._path = path
        self._content = content
        self.border_title = path

    def compose(self) -> ComposeResult:
        yield Static(self._content, classes="block-text", markup=False)


# ---------------------------------------------------------------------------
# DiffBlock
# ---------------------------------------------------------------------------


class DiffBlock(VerticalScroll):
    """A block showing a unified diff for a file edit."""

    DEFAULT_CSS = """
    DiffBlock {
        height: auto;
        max-height: 20;
        border: panel $primary 50%;
        border-title-color: $text-primary;
        background: $primary 10%;
        padding: 1 1 0 1;
        border-title-style: bold;
        margin: 1 1 1 0;
    }

    DiffBlock.-success {
        border: panel $success-muted;
        border-title-color: $text-success;
        background: $success 7%;
    }

    DiffBlock.-error {
        border: panel $error-muted;
        border-title-color: $text-error;
        background: $error 7%;
    }

    DiffBlock .diff-line-add {
        color: $text-success;
    }

    DiffBlock .diff-line-del {
        color: $text-error;
    }

    DiffBlock .diff-line-ctx {
        color: $text-muted;
    }

    DiffBlock .diff-header {
        color: $text-secondary;
        text-style: bold;
    }
    """

    def __init__(
        self,
        path: str,
        before: str = "",
        after: str = "",
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._path = path
        self._before = before
        self._after = after
        self.border_title = path

    def compose(self) -> ComposeResult:
        diff_text = self._make_diff(self._before, self._after)
        yield Static(diff_text, markup=False)

    def _make_diff(self, before: str, after: str) -> str:
        """Generate a unified diff string."""
        before_lines = before.splitlines(keepends=True)
        after_lines = after.splitlines(keepends=True)
        diff = difflib.unified_diff(
            before_lines,
            after_lines,
            fromfile=f"a/{self._path}",
            tofile=f"b/{self._path}",
        )
        return "".join(diff) or "(no changes)"
