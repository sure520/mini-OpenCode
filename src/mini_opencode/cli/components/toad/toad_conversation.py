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
from textual.message import Message
from textual.reactive import var

from .toad_block import (
    AgentResponseBlock,
    DiffBlock,
    FileContentBlock,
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
    """

    can_focus = False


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
    """

    DEFAULT_CSS = """
    ToadConversation {
        height: 1fr;
    }

    ToadConversation ConversationWindow {
        layout: stream;
        margin: 0;
        scrollbar-size-vertical: 2;
        padding: 0 1 0 1;
        height: 1fr;
        align: left bottom;
    }
    """

    # Reactive state
    is_generating: var[bool] = var(False)

    class UserSubmitted(Message):
        """User submitted a prompt."""

        def __init__(self, text: str, image_paths: list[str] | None = None) -> None:
            self.text = text
            self.image_paths = image_paths or []
            super().__init__()

    class StopRequested(Message):
        """User requested to stop the agent."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._current_agent_block: AgentResponseBlock | None = None
        self._tool_call_blocks: dict[str, ToolCallBlock] = {}
        self._terminal_tool_ids: list[str] = []

    def compose(self) -> ComposeResult:
        yield Throbber(id="throbber")
        yield ConversationWindow(id="conversation-window")
        yield ToadPrompt(id="toad-prompt")

    # ------------------------------------------------------------------
    # Prompt event handling
    # ------------------------------------------------------------------

    @on(ToadPrompt.Submitted)
    def _on_prompt_submitted(self, event: ToadPrompt.Submitted) -> None:
        event.stop()
        self.add_user_message(event.text)
        self.post_message(self.UserSubmitted(event.text, event.image_paths))

    @on(ToadPrompt.StopRequested)
    def _on_prompt_stop(self, event: ToadPrompt.StopRequested) -> None:
        event.stop()
        self.post_message(self.StopRequested())

    # ------------------------------------------------------------------
    # Watchers
    # ------------------------------------------------------------------

    def watch_is_generating(self, generating: bool) -> None:
        """Propagate generating state to prompt and throbber."""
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

    def update_agent_response(self, text: str) -> None:
        """Update the current agent response block with new text."""
        if self._current_agent_block:
            self._current_agent_block.update_content(text)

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

    def add_shell_result(self, text: str) -> None:
        """Append a standalone shell result block."""
        block = ShellResultBlock(text)
        self._mount_block(block)

    def add_diff(self, path: str, before: str = "", after: str = "") -> None:
        """Append a standalone diff block."""
        block = DiffBlock(path, before, after)
        self._mount_block(block)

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
        """Scroll the conversation window to the bottom."""
        try:
            window = self.query_one("#conversation-window", ConversationWindow)
            window.scroll_end(animate=False)
        except Exception:
            pass
