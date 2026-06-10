"""Toad-style conversation container.

Holds the full conversation stream (ConversationWindow) and the
bottom-anchored prompt input.  All blocks (user input, agent response,
tool calls) are mounted inside the scrollable window.

Key fix: ConversationWindow has can_focus=False so it never steals
keyboard focus from the prompt TextArea.
"""

from __future__ import annotations

from typing import Any

from textual import on
from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.reactive import var

from .toad_block import (
    AgentResponseBlock,
    DiffBlock,
    FileContentBlock,
    InvalidToolCallBlock,
    QuestionCard,
    ShellResultBlock,
    ToolCallBlock,
    UserInputBlock,
)
from .toad_prompt import ToadPrompt
from .toad_throbber import Throbber


class ConversationWindow(VerticalScroll):
    """Scrollable container for conversation blocks.

    can_focus=False ensures key events always go to the prompt,
    never to this scroll container.

    Monitors scroll_y changes to detect when the user scrolls
    away from the bottom, which disables auto-scroll during
    streaming.  When the user scrolls back near the bottom,
    auto-scroll is re-enabled.
    """

    can_focus = False

    def watch_scroll_y(self, old_value: float, new_value: float) -> None:
        """Track scroll position to enable/disable auto-scroll during streaming.

        Must call super() to preserve Textual's internal scroll handling
        (scrollbar position update, scroll refresh, anchor check).
        Only updates the auto-scroll flag for user-initiated scrolls,
        not for programmatic scrolls (via scroll_end).
        """
        # Preserve Textual's internal scroll handling
        super().watch_scroll_y(old_value, new_value)
        # Only update flag for user-initiated scrolls
        try:
            parent = self.parent
            if not isinstance(parent, ToadConversation):
                return
            if parent._programmatic_scroll:
                # This scroll was triggered by our code, not the user
                return
            # Determine if we're near the bottom (within 5 lines)
            if self.max_scroll_y <= 0:
                near_bottom = True
            else:
                near_bottom = new_value >= self.max_scroll_y - 5
            parent._auto_scroll_during_stream = near_bottom
        except Exception:
            pass


class ToadConversation(Vertical):
    """Main conversation area: scrollable window + bottom prompt.

    Public API (called by AgentController):
    - add_user_message(text)
    - add_agent_response(text) -> AgentResponseBlock
    - update_agent_response(text)
    - add_tool_call(name, args, tool_call_id) -> ToolCallBlock
    - add_tool_result(tool_call_id, content)
    - add_shell_result(text)
    - add_diff(path, before, after)
    - add_question_card(question, options) -> QuestionCard
    """

    DEFAULT_CSS = """
    ToadConversation {
        height: 1fr;
    }

    ToadConversation ConversationWindow {
        layout: stream;
        margin: 0;
        scrollbar-size-vertical: 1;
        padding: 0 1 0 1;
        height: 1fr;
        align: left bottom;
    }
    """

    # Reactive state
    is_generating: var[bool] = var(False)

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._current_agent_block: AgentResponseBlock | None = None
        self._tool_call_blocks: dict[str, ToolCallBlock] = {}
        self._terminal_tool_ids: list[str] = []
        # Auto-scroll flag: True = follow streaming output,
        # False = user scrolled up and wants to read earlier content.
        # Reset to True when a new generation starts.
        self._auto_scroll_during_stream: bool = True
        # Guard flag: True while a programmatic scroll is in progress,
        # so watch_scroll_y doesn't update _auto_scroll_during_stream
        # for our own scroll_end() calls.
        self._programmatic_scroll: bool = False

    def compose(self) -> ComposeResult:
        yield Throbber(id="throbber")
        yield ConversationWindow(id="conversation-window")
        yield ToadPrompt(id="toad-prompt")

    # ------------------------------------------------------------------
    # Prompt event handling
    # ------------------------------------------------------------------

    @on(ToadPrompt.Submitted)
    def _on_prompt_submitted(self, event: ToadPrompt.Submitted) -> None:
        """Add user message to the conversation view.

        Does NOT stop the event — it continues bubbling to MainScreen
        so the agent controller can start processing.
        """
        self.add_user_message(event.text)

    # ------------------------------------------------------------------
    # Watchers
    # ------------------------------------------------------------------

    def watch_is_generating(self, generating: bool) -> None:
        """Propagate generating state to prompt and throbber."""
        # Reset auto-scroll when a new generation starts
        if generating:
            self._auto_scroll_during_stream = True
        try:
            prompt = self.query_one("#toad-prompt", ToadPrompt)
            prompt.is_generating = generating
        except Exception:
            pass
        try:
            throbber = self.query_one("#throbber", Throbber)
            throbber.set_busy(generating)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Public API – called by AgentController
    # ------------------------------------------------------------------

    def add_user_message(self, text: str) -> None:
        """Append a user input block."""
        block = UserInputBlock(text)
        self._mount_block(block)

    def add_agent_response(self, text: str = "") -> AgentResponseBlock:
        """Append an agent response block and return it for streaming updates."""
        block = AgentResponseBlock(text)
        self._current_agent_block = block
        self._mount_block(block)
        return block

    async def stream_agent_chunk(self, chunk: str) -> None:
        """Stream an incremental chunk to the current agent response block.

        Uses MarkdownStream for flicker-free incremental rendering.
        Auto-scrolls to bottom if the user hasn't scrolled up.
        """
        if self._current_agent_block:
            await self._current_agent_block.stream_chunk(chunk)
            # Auto-scroll to follow streaming output
            if self._auto_scroll_during_stream:
                self.call_after_refresh(self._scroll_to_end)

    def update_agent_response(self, text: str) -> None:
        """Replace the full text of the current agent response block.

        Non-streaming fallback – uses md.update() internally.
        """
        if self._current_agent_block:
            self._current_agent_block.update_content(text)
            if self._auto_scroll_during_stream:
                self.call_after_refresh(self._scroll_to_end)
    
    async def finalize_agent_response(self) -> None:
        """Finalize the current agent response block after streaming completes.
        
        This cleans up the MarkdownStream and ensures the widget is stable.
        """
        if self._current_agent_block:
            await self._current_agent_block.finalize_streaming()

    def add_tool_call(
        self,
        name: str,
        args: dict[str, Any],
        tool_call_id: str | None = None,
    ) -> ToolCallBlock:
        """Append a tool call block.  Track by tool_call_id for later results."""
        block = ToolCallBlock(name, args, tool_call_id)
        if tool_call_id:
            self._tool_call_blocks[tool_call_id] = block
        self._mount_block(block)
        return block

    async def update_tool_call_partial(
        self, tool_call_id: str, partial_args: dict[str, Any]
    ) -> None:
        """Update a tool call block's args in real-time during streaming.

        If the block doesn't exist yet (e.g. the tool_call_id changed between
        streaming and the updates phase), this is a no-op.
        """
        block = self._tool_call_blocks.get(tool_call_id)
        if block is None:
            return
        block.update_args(partial_args)

    def update_tool_call_final(
        self, tool_call_id: str, name: str, args: dict[str, Any]
    ) -> None:
        """Finalize a streamed tool call with complete args.

        Called during the ``updates`` phase to fill in the definitive args
        on a ``ToolCallBlock`` that was created during streaming.
        """
        block = self._tool_call_blocks.get(tool_call_id)
        if block is None:
            # Block wasn't created during streaming — create it now
            self.add_tool_call(name, args, tool_call_id)
            return
        block.tool_name = name
        block.update_args(args)
        block.finalize_streaming()

    def add_tool_result(self, tool_call_id: str, content: str) -> None:
        """Attach a result to a previously created ToolCallBlock."""
        block = self._tool_call_blocks.pop(tool_call_id, None)
        if block is None:
            return

        tool_name = block.tool_name

        # Route result to the appropriate block type
        if tool_name in ("bash", "tree", "grep", "ls"):
            shell_block = ShellResultBlock(content)
            block.mount_result(shell_block)
            self._terminal_tool_ids.append(tool_call_id)
        elif tool_name in ("write", "edit"):
            # Show diff for file modifications
            path = block.tool_args.get("path", "?")
            after_content = block.tool_args.get("content", "")
            diff_block = DiffBlock(path, after=after_content)
            block.mount_result(diff_block)
        elif tool_name == "read":
            path = block.tool_args.get("path", "?")
            # Use FileContentBlock with border-title for visual clarity
            file_block = FileContentBlock(path, content)
            block.mount_result(file_block)
        else:
            # Generic result
            result_block = ShellResultBlock(content)
            block.mount_result(result_block)

        # Auto-scroll after adding tool result (if user is following)
        if self._auto_scroll_during_stream:
            self.call_after_refresh(self._scroll_to_end)

    def add_invalid_tool_call(
        self,
        tool_name: str,
        raw_args: str,
        error: str | None = None,
    ) -> None:
        """Append an invalid tool call error block."""
        block = InvalidToolCallBlock(tool_name, raw_args, error)
        self._mount_block(block)

    def add_shell_result(self, text: str) -> None:
        """Append a standalone shell result block."""
        block = ShellResultBlock(text)
        self._mount_block(block)

    def add_diff(self, path: str, before: str = "", after: str = "") -> None:
        """Append a standalone diff block."""
        block = DiffBlock(path, before, after)
        self._mount_block(block)

    def add_question_card(
        self,
        question: str,
        options: list[str] | None = None,
    ) -> QuestionCard:
        """Append an interactive HITL question card.

        The card presents a numbered option list and a custom-input
        row.  When the user confirms an answer, the card posts a
        ``QuestionCard.Answered`` message that the controller
        listens for to resume the interrupted workflow.

        Args:
            question: The question text to display.
            options: Optional list of predefined choices.

        Returns:
            The mounted QuestionCard widget for reference.
        """
        card = QuestionCard(question, options)
        self._mount_block(card)
        # Auto-scroll so the user sees the question immediately
        if self._auto_scroll_during_stream:
            self.call_after_refresh(self._scroll_to_end)
        return card

    def clear_conversation(self) -> None:
        """Remove all blocks from the conversation."""
        try:
            window = self.query_one("#conversation-window", ConversationWindow)
            for child in list(window.children):
                child.remove()
        except Exception:
            pass
        self._current_agent_block = None
        self._tool_call_blocks.clear()
        self._terminal_tool_ids.clear()

    def focus_prompt(self) -> None:
        """Focus the prompt input."""
        try:
            prompt = self.query_one("#toad-prompt", ToadPrompt)
            prompt.focus()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _mount_block(self, block: Any) -> None:
        """Mount a block into the conversation window and auto-scroll."""
        try:
            window = self.query_one("#conversation-window", ConversationWindow)
            window.mount(block)
            self.call_after_refresh(self._scroll_to_end)
        except Exception:
            pass

    def _scroll_to_end(self) -> None:
        """Scroll the conversation window to the bottom.

        Uses _programmatic_scroll guard to prevent watch_scroll_y
        from re-enabling _auto_scroll_during_stream after the user
        has intentionally scrolled up.
        """
        try:
            window = self.query_one("#conversation-window", ConversationWindow)
            self._programmatic_scroll = True
            window.scroll_end(animate=False)
        except Exception:
            pass
        finally:
            self._programmatic_scroll = False
