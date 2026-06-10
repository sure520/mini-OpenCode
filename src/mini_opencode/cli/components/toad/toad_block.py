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

import asyncio
import difflib
from typing import Any

from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.message import Message
from textual.widget import Widget
from textual.widgets import Markdown, Static, TextArea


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
        self._is_streaming = False

    def compose(self) -> ComposeResult:
        yield ToolCallHeader(self._header_text)
        with Vertical(id="tool-content"):
            pass  # Content added dynamically via mount_result

    def on_click(self) -> None:
        self.action_toggle()

    def action_toggle(self) -> None:
        self.toggle_class("-expanded")

    def start_streaming(self) -> None:
        """Mark this block as receiving streaming arg updates."""
        self._is_streaming = True

    def update_args(self, args: dict[str, Any]) -> None:
        """Update the displayed tool arguments during streaming.

        Rebuilds the header text from the latest partial arguments.
        """
        self.tool_args = args
        self._header_text = self._format_header(self.tool_name, args)
        try:
            header = self.query_one(ToolCallHeader)
            header.update(self._header_text)
        except Exception:
            pass

    def finalize_streaming(self) -> None:
        """Called when streaming tool call args are complete."""
        self._is_streaming = False

    @property
    def is_streaming(self) -> bool:
        return self._is_streaming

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


# ---------------------------------------------------------------------------
# QuestionTextArea  – custom TextArea for HITL free-text input
# ---------------------------------------------------------------------------


class QuestionTextArea(TextArea):
    """Custom TextArea for QuestionCard that submits on Enter.

    Plain Enter submits the answer; Shift+Enter inserts a newline
    (standard chat UX).
    """

    class SubmitRequested(Message):
        """Posted when the user presses Enter to submit."""
        pass

    def on_key(self, event: events.Key) -> None:
        if event.key == "enter":
            event.prevent_default()
            event.stop()
            self.post_message(self.SubmitRequested())


# ---------------------------------------------------------------------------
# QuestionCard  (HITL interactive card)
# ---------------------------------------------------------------------------


class QuestionCard(Widget):
    """Interactive question card for human-in-the-loop (HITL) interaction.

    Displays a question with numbered options and a custom-input row.
    The user can:
    1. Press a number key (1-N) to select an option
    2. Press Enter to confirm the selection
    3. Select the last row "Type your own answer" to switch to
       free-text input mode
    4. In free-text mode, type an answer and press Enter to submit

    After submission, posts an ``Answered`` message with the user's
    answer string.  The controller (agent_controller) listens for
    this message and resumes the interrupted workflow.

    Visual design mimics the reference screenshot: purple accent
    bar on the left, numbered option rows, and a highlighted
    custom-input row at the bottom.
    """

    can_focus = True

    DEFAULT_CSS = """
    QuestionCard {
        border-left: tall $accent;
        background: $accent 10%;
        padding: 1 2;
        margin: 1 1 1 0;
        height: auto;
    }

    QuestionCard .question-title {
        color: $text-primary;
        text-style: bold;
        margin: 0 0 1 0;
    }

    QuestionCard .option-list {
        margin: 0 0 1 0;
    }

    QuestionCard .option-item {
        color: $text-secondary;
        padding: 0 1 0 2;
    }

    QuestionCard .option-item.-selected {
        color: $accent;
        text-style: bold;
        background: $accent 20%;
    }

    QuestionCard .custom-row {
        color: $accent;
        text-style: bold underline;
        padding: 0 1 0 2;
    }

    QuestionCard .custom-row.-selected {
        background: $accent 25%;
    }

    QuestionCard .custom-input {
        display: none;
        margin: 0 1 0 2;
    }

    QuestionCard .custom-input.-active {
        display: block;
    }

    QuestionCard #custom-text {
        width: 1fr;
    }
    """

    class Answered(Message):
        """User answered the HITL question."""

        def __init__(self, answer: str) -> None:
            self.answer = answer
            super().__init__()

    BINDINGS = [
        Binding("1", "select_1", "Option 1", show=False),
        Binding("2", "select_2", "Option 2", show=False),
        Binding("3", "select_3", "Option 3", show=False),
        Binding("4", "select_4", "Option 4", show=False),
        Binding("5", "select_5", "Option 5", show=False),
        Binding("6", "select_6", "Option 6", show=False),
        Binding("7", "select_7", "Option 7", show=False),
        Binding("8", "select_8", "Option 8", show=False),
        Binding("9", "select_9", "Option 9", show=False),
        Binding("up", "select_prev", "Previous", show=False),
        Binding("down", "select_next", "Next", show=False),
        Binding("enter", "confirm", "Confirm", show=False),
        Binding("escape", "cancel", "Cancel", show=False),
    ]

    def __init__(
        self,
        question: str,
        options: list[str] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._question = question
        self._options = options or []
        self._selected_index: int = -1  # -1 = nothing selected
        self._custom_mode: bool = False  # True = free-text input
        self._total_items: int = len(self._options) + 1  # options + custom row
        self._answer_future: asyncio.Future[str] = asyncio.Future()

    def compose(self) -> ComposeResult:
        yield Static(self._question, classes="question-title", markup=False)
        yield Vertical(classes="option-list")

    def on_mount(self) -> None:
        """Populate the option list after mounting."""
        option_list = self.query_one(".option-list", Vertical)

        for i, option_text in enumerate(self._options):
            item = Static(
                f"{i + 1}. {option_text}",
                classes="option-item",
                markup=False,
            )
            option_list.mount(item)

        # Add the custom-input row at the bottom
        custom_idx = len(self._options) + 1
        custom_row = Static(
            f"{custom_idx}. Type your own answer",
            classes="custom-row",
            markup=False,
        )
        option_list.mount(custom_row)

        # Text input for custom mode (multi-line TextArea; Enter submits,
        # Shift+Enter inserts a newline – standard chat UX).
        custom_input = Vertical(classes="custom-input")
        self.mount(custom_input)
        custom_input.mount(
            QuestionTextArea(
                id="custom-text",
                classes="custom-textarea",
            )
        )

        # Start with first option selected if available
        if self._options:
            self._selected_index = 0
            self._update_selection_highlight()

    # ------------------------------------------------------------------
    # Selection helpers
    # ------------------------------------------------------------------

    def _select(self, index: int) -> None:
        """Set the selected item index and update highlight."""
        if 0 <= index < self._total_items:
            self._selected_index = index
            self._custom_mode = (index == len(self._options))  # last item = custom
            self._update_selection_highlight()

    def _update_selection_highlight(self) -> None:
        """Update the visual highlight on option items."""
        items = self.query(".option-item")
        for i, item in enumerate(items):
            item.set_class(i == self._selected_index, "-selected")

        custom_row = self.query_one(".custom-row", Static)
        custom_row.set_class(self._custom_mode, "-selected")

        # Show/hide custom input area
        custom_input = self.query_one(".custom-input", Vertical)
        custom_input.set_class(self._custom_mode, "-active")

        if self._custom_mode:
            try:
                text_area = self.query_one("#custom-text", TextArea)
                text_area.focus()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Keyboard actions
    # ------------------------------------------------------------------

    def action_select_prev(self) -> None:
        """Move selection to previous item."""
        if self._selected_index > 0:
            self._select(self._selected_index - 1)

    def action_select_next(self) -> None:
        """Move selection to next item."""
        if self._selected_index < self._total_items - 1:
            self._select(self._selected_index + 1)

    def action_select_1(self) -> None:
        self._select_by_key(1)
    def action_select_2(self) -> None:
        self._select_by_key(2)
    def action_select_3(self) -> None:
        self._select_by_key(3)
    def action_select_4(self) -> None:
        self._select_by_key(4)
    def action_select_5(self) -> None:
        self._select_by_key(5)
    def action_select_6(self) -> None:
        self._select_by_key(6)
    def action_select_7(self) -> None:
        self._select_by_key(7)
    def action_select_8(self) -> None:
        self._select_by_key(8)
    def action_select_9(self) -> None:
        self._select_by_key(9)

    def _select_by_key(self, num: int) -> None:
        """Select an item by its number key."""
        if num <= self._total_items:
            self._select(num - 1)  # 0-based index

    def action_confirm(self) -> None:
        """Confirm the current selection and post Answered message."""
        if self._selected_index < 0:
            return  # Nothing selected

        if self._custom_mode:
            # Get the custom text from the multi-line TextArea
            try:
                text_area = self.query_one("#custom-text", TextArea)
                answer = text_area.text.strip()
                if not answer:
                    return  # Empty input, don't submit
            except Exception:
                answer = ""
        else:
            answer = self._options[self._selected_index]

        self.post_message(self.Answered(answer))
        # Resolve the internal future so callers awaiting the answer
        # can proceed without relying on Textual's removed ``on()`` API.
        if not self._answer_future.done():
            self._answer_future.set_result(answer)

    def on_question_text_area_submit_requested(self, event: QuestionTextArea.SubmitRequested) -> None:
        """Handle Enter press in the custom TextArea – submit the answer."""
        event.stop()
        self.action_confirm()

    def action_cancel(self) -> None:
        """Cancel the question and submit an empty answer."""
        self.post_message(self.Answered("(cancelled)"))
        if not self._answer_future.done():
            self._answer_future.set_result("(cancelled)")

    @property
    def answer_future(self) -> asyncio.Future[str]:
        """Future that resolves when the user answers or cancels."""
        return self._answer_future
