"""Headless tests for ChatInput and ChatTextArea components.

Covers:
- Component mounting and initial state
- Button state transitions (empty → has-text → generating → stop)
- Enter key submits, Shift+Enter inserts newline
- StopRequested message when clicking button in generating mode
- parse_image_paths utility
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from textual.app import App, ComposeResult
from textual.containers import Vertical
from textual.message import Message

from mini_opencode.cli.components.chat.chat_input import (
    ChatInput,
    ChatTextArea,
    parse_image_paths,
)


# ===================================================================
# Unit tests for parse_image_paths
# ===================================================================


class TestParseImagePaths:
    """Pure function tests – no Textual app needed."""

    def test_no_images(self) -> None:
        text, paths = parse_image_paths("Hello world")
        assert text == "Hello world"
        assert paths == []

    def test_single_image_unquoted(self) -> None:
        text, paths = parse_image_paths("/image screenshot.png What is this?")
        assert paths == ["screenshot.png"]
        assert "What is this?" in text

    def test_double_quoted_path(self) -> None:
        text, paths = parse_image_paths('/image "my image.png" question')
        assert paths == ["my image.png"]

    def test_single_quoted_path(self) -> None:
        text, paths = parse_image_paths("/image 'my image.png' question")
        assert paths == ["my image.png"]

    def test_multiple_images(self) -> None:
        text, paths = parse_image_paths("Look at /image a.png and /image b.png")
        assert paths == ["a.png", "b.png"]

    def test_image_path_removed_from_text(self) -> None:
        """/image <path> is replaced with filename to preserve semantics."""
        text, paths = parse_image_paths("/image foo.png")
        # Filename stays in text so the LLM sees coherent natural language.
        assert text == "foo.png"
        assert paths == ["foo.png"]


# ===================================================================
# Component tests – require headless Textual App
# ===================================================================


class _ChatInputTestApp(App[None]):
    """Minimal app that mounts ChatInput."""

    CSS = """
    Screen { layout: vertical; }
    #wrapper { height: 1fr; }
    """

    def __init__(self) -> None:
        super().__init__()
        self.received_messages: list[Message] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="wrapper"):
            yield ChatInput(id="chat-input")

    def on_chat_input_submitted(self, event: ChatInput.Submitted) -> None:
        self.received_messages.append(event)

    def on_chat_input_stop_requested(self, event: ChatInput.StopRequested) -> None:
        self.received_messages.append(event)


@pytest.fixture
async def app_with_chat_input():
    """Headless app with ChatInput and message capture."""
    async with _ChatInputTestApp().run_test() as pilot:
        yield pilot


class TestChatInputMount:
    """Tests for initial mount state."""

    async def test_send_button_disabled_when_empty(
        self, app_with_chat_input: pytest.FixtureRequest
    ) -> None:
        pilot = app_with_chat_input
        btn = pilot.app.query_one("#send-button")
        assert btn.disabled is True
        assert "发送" in str(btn.label)

    async def test_text_area_exists_and_empty(
        self, app_with_chat_input: pytest.FixtureRequest
    ) -> None:
        pilot = app_with_chat_input
        ta = pilot.app.query_one("#chat-textarea", ChatTextArea)
        assert ta.text == ""


class TestChatInputTyping:
    """Tests for text input and button state transitions."""

    async def test_button_enabled_after_typing(
        self, app_with_chat_input: pytest.FixtureRequest
    ) -> None:
        pilot = app_with_chat_input
        ta = pilot.app.query_one("#chat-textarea", ChatTextArea)
        ta.text = "hello"
        await pilot.pause()
        btn = pilot.app.query_one("#send-button")
        assert btn.disabled is False

    async def test_button_disabled_after_clearing_text(
        self, app_with_chat_input: pytest.FixtureRequest
    ) -> None:
        pilot = app_with_chat_input
        ta = pilot.app.query_one("#chat-textarea", ChatTextArea)
        ta.text = "hello"
        await pilot.pause()
        ta.text = ""
        await pilot.pause()
        btn = pilot.app.query_one("#send-button")
        assert btn.disabled is True


class TestChatInputSubmit:
    """Tests for Enter key submission flow."""

    async def test_enter_submits_text(
        self, app_with_chat_input: pytest.FixtureRequest
    ) -> None:
        pilot = app_with_chat_input
        ta = pilot.app.query_one("#chat-textarea", ChatTextArea)
        ta.text = "hello world"
        await pilot.pause()

        # Focus the textarea and press Enter
        ta.focus()
        await pilot.press("enter")
        await pilot.pause()

        msgs = pilot.app.received_messages
        submitted = [m for m in msgs if isinstance(m, ChatInput.Submitted)]
        assert len(submitted) == 1
        assert submitted[0].value == "hello world"

    async def test_submit_clears_text(
        self, app_with_chat_input: pytest.FixtureRequest
    ) -> None:
        pilot = app_with_chat_input
        ta = pilot.app.query_one("#chat-textarea", ChatTextArea)
        ta.text = "test message"
        await pilot.pause()

        ta.focus()
        await pilot.press("enter")
        await pilot.pause()

        assert ta.text == ""

    async def test_empty_text_does_not_submit(
        self, app_with_chat_input: pytest.FixtureRequest
    ) -> None:
        pilot = app_with_chat_input
        ta = pilot.app.query_one("#chat-textarea", ChatTextArea)
        assert ta.text == ""

        ta.focus()
        await pilot.press("enter")
        await pilot.pause()

        submitted = [
            m for m in pilot.app.received_messages if isinstance(m, ChatInput.Submitted)
        ]
        assert len(submitted) == 0


class TestChatInputGenerating:
    """Tests for generating (stop) mode transitions."""

    async def test_stop_mode_shows_terminate_label(
        self, app_with_chat_input: pytest.FixtureRequest
    ) -> None:
        pilot = app_with_chat_input
        ci = pilot.app.query_one("#chat-input", ChatInput)
        ci.is_generating = True
        await pilot.pause()

        btn = pilot.app.query_one("#send-button")
        assert btn.disabled is False
        assert "终止" in str(btn.label)
        assert btn.has_class("stop-mode")

    async def test_clicking_stop_in_generating_mode_posts_stop_requested(
        self, app_with_chat_input: pytest.FixtureRequest
    ) -> None:
        pilot = app_with_chat_input
        ci = pilot.app.query_one("#chat-input", ChatInput)
        ci.is_generating = True
        await pilot.pause()

        btn = pilot.app.query_one("#send-button")
        await pilot.click(btn)
        await pilot.pause()

        stop_msgs = [
            m for m in pilot.app.received_messages if isinstance(m, ChatInput.StopRequested)
        ]
        assert len(stop_msgs) >= 1

    async def test_generating_false_restores_send_button(
        self, app_with_chat_input: pytest.FixtureRequest
    ) -> None:
        pilot = app_with_chat_input
        ci = pilot.app.query_one("#chat-input", ChatInput)
        ci.is_generating = True
        await pilot.pause()

        ci.is_generating = False
        await pilot.pause()

        btn = pilot.app.query_one("#send-button")
        assert not btn.has_class("stop-mode")
        assert btn.disabled is True  # empty text → disabled


class TestChatTextArea:
    """Tests for ChatTextArea custom key handling."""

    async def test_enter_pressed_message(
        self, app_with_chat_input: pytest.FixtureRequest
    ) -> None:
        pilot = app_with_chat_input
        ta = pilot.app.query_one("#chat-textarea", ChatTextArea)
        ta.focus()
        await pilot.pause()

        # Type some text first
        await pilot.press("h", "e", "l", "l", "o")
        await pilot.pause()

        # Press Enter – should fire EnterPressed, not insert newline
        await pilot.press("enter")
        await pilot.pause()

        # After Enter, text should be cleared (submitted)
        assert ta.text == ""

    async def test_shift_enter_inserts_newline(
        self, app_with_chat_input: pytest.FixtureRequest
    ) -> None:
        pilot = app_with_chat_input
        ta = pilot.app.query_one("#chat-textarea", ChatTextArea)
        ta.focus()
        await pilot.pause()

        await pilot.press("h", "i")
        await pilot.pause()

        await pilot.press("shift+enter")
        await pilot.pause()

        # Should have inserted a newline, not submitted
        assert "\n" in ta.text
