"""Pilot tests for ToadPrompt slash-menu, HITL mode, and file-picker glue."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from textual.app import App, ComposeResult

from mini_opencode.cli.components.chat.chat_input import ChatTextArea
from mini_opencode.cli.components.toad.slash_command_menu import SlashCommandMenu
from mini_opencode.cli.components.toad.toad_prompt import ToadPrompt


class _PromptApp(App[None]):
    def compose(self) -> ComposeResult:
        yield ToadPrompt(id="toad-prompt")


@pytest.fixture
async def prompt_pilot():
    async with _PromptApp().run_test() as pilot:
        cc = MagicMock()
        cc.SLASH_COMMANDS = ["/clear", "/new", "/model"]
        cc.COMMAND_DESCRIPTIONS = {
            "/clear": "Clear",
            "/new": "New session",
            "/model": "Switch model",
        }
        pilot.app.command_controller = cc
        await pilot.pause()
        yield pilot


def _prompt(pilot) -> ToadPrompt:
    return pilot.app.query_one("#toad-prompt", ToadPrompt)


def _menu(pilot) -> SlashCommandMenu:
    return pilot.app.query_one("#slash-menu", SlashCommandMenu)


def _ta(pilot) -> ChatTextArea:
    return pilot.app.query_one("#prompt-textarea", ChatTextArea)


class TestTextProperty:
    async def test_set_get_roundtrip(self, prompt_pilot) -> None:
        prompt = _prompt(prompt_pilot)
        prompt.text = "hello"
        await prompt_pilot.pause()
        assert prompt.text == "hello"

    async def test_focus_moves_to_textarea(self, prompt_pilot) -> None:
        _prompt(prompt_pilot).focus()
        await prompt_pilot.pause()
        assert prompt_pilot.app.focused is _ta(prompt_pilot)


class TestHitlMode:
    async def test_hitl_disables_and_reenables(self, prompt_pilot) -> None:
        prompt = _prompt(prompt_pilot)
        prompt.set_hitl_mode(True)
        assert _ta(prompt_pilot).disabled is True
        assert prompt_pilot.app.query_one("#send-button").disabled is True
        prompt.set_hitl_mode(False)
        assert _ta(prompt_pilot).disabled is False


class TestSlashMenu:
    async def test_slash_opens_menu_with_matches(self, prompt_pilot) -> None:
        _prompt(prompt_pilot).text = "/m"
        await prompt_pilot.pause()
        menu = _menu(prompt_pilot)
        assert menu.is_visible
        assert _ta(prompt_pilot).slash_menu_active is True

    async def test_no_match_hides_menu(self, prompt_pilot) -> None:
        prompt = _prompt(prompt_pilot)
        prompt.text = "/m"
        await prompt_pilot.pause()
        prompt.text = "/zzz"
        await prompt_pilot.pause()
        assert _ta(prompt_pilot).slash_menu_active is False

    async def test_space_closes_menu(self, prompt_pilot) -> None:
        prompt = _prompt(prompt_pilot)
        prompt.text = "/m"
        await prompt_pilot.pause()
        prompt.text = "/model list"
        await prompt_pilot.pause()
        assert not _menu(prompt_pilot).is_visible

    async def test_enter_completes_selected_command(self, prompt_pilot) -> None:
        prompt = _prompt(prompt_pilot)
        prompt.text = "/mo"
        await prompt_pilot.pause()
        _ta(prompt_pilot).post_message(ChatTextArea.EnterPressed())
        await prompt_pilot.pause()
        assert prompt.text.startswith("/model")
        assert _ta(prompt_pilot).slash_menu_active is False

    async def test_menu_navigation_actions(self, prompt_pilot) -> None:
        prompt = _prompt(prompt_pilot)
        prompt.text = "/"
        await prompt_pilot.pause()
        ta = _ta(prompt_pilot)
        ta.post_message(ChatTextArea.SlashMenuAction("down"))
        ta.post_message(ChatTextArea.SlashMenuAction("up"))
        await prompt_pilot.pause()
        ta.post_message(ChatTextArea.SlashMenuAction("complete"))
        await prompt_pilot.pause()
        assert prompt.text.endswith(" ")
        assert prompt.text.startswith("/")

    async def test_dismiss_action_hides(self, prompt_pilot) -> None:
        prompt = _prompt(prompt_pilot)
        prompt.text = "/"
        await prompt_pilot.pause()
        _ta(prompt_pilot).post_message(ChatTextArea.SlashMenuAction("dismiss"))
        await prompt_pilot.pause()
        assert not _menu(prompt_pilot).is_visible


class TestSubmitPaths:
    async def test_enter_while_generating_no_submit(self, prompt_pilot) -> None:
        received: list = []
        prompt_pilot.app.on_toad_prompt_submitted = received.append
        prompt = _prompt(prompt_pilot)
        prompt.is_generating = True
        prompt.text = "task"
        await prompt_pilot.pause()
        _ta(prompt_pilot).post_message(ChatTextArea.EnterPressed())
        await prompt_pilot.pause()
        assert received == []

    async def test_shift_enter_inserts_newline(self, prompt_pilot) -> None:
        prompt = _prompt(prompt_pilot)
        prompt.text = "line1"
        await prompt_pilot.pause()
        _ta(prompt_pilot).post_message(ChatTextArea.ShiftEnterPressed())
        await prompt_pilot.pause()
        assert "\n" in prompt.text


class TestFilePickerGlue:
    async def test_on_file_picked_replaces_trailing_at(self, prompt_pilot) -> None:
        prompt = _prompt(prompt_pilot)
        _ta(prompt_pilot).text = "see @"
        prompt._picker_open = True
        prompt._on_file_picked("src/x.py")
        await prompt_pilot.pause()
        assert prompt.text == "see @src/x.py "
        assert prompt._picker_open is False

    async def test_on_file_picked_cancel_refocuses(self, prompt_pilot) -> None:
        prompt = _prompt(prompt_pilot)
        prompt._picker_open = True
        prompt._on_file_picked(None)
        await prompt_pilot.pause()
        assert prompt._picker_open is False
        assert prompt_pilot.app.focused is _ta(prompt_pilot)
