"""Pilot tests for ConsoleApp/MainScreen interaction flows and TerminalView shell wiring.

The full ConsoleApp boots headless with the agent init mocked out; TerminalView
gets a fake SharedShell so keystroke forwarding and output buffering can be
asserted without a real subprocess.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import HumanMessage
from textual.app import App, ComposeResult
from textual.widgets import Static

from mini_opencode.services.message_processor import MessageProcessingResult


@pytest.fixture
async def console_pilot():
    from mini_opencode.cli.app import ConsoleApp

    ac = "mini_opencode.cli.controllers.agent_controller.AgentController"
    with (
        patch(f"{ac}.init_agent", new_callable=AsyncMock),
        patch(f"{ac}.start_config_watch", new_callable=AsyncMock),
        patch(f"{ac}.stop_config_watch", new_callable=AsyncMock),
        patch(f"{ac}.cleanup_sandbox", new_callable=AsyncMock),
        patch(f"{ac}.cleanup", new_callable=AsyncMock),
        patch("mini_opencode.services.shell.reset_shared_shell", new_callable=AsyncMock, return_value=None),
        patch("mini_opencode.cli.app.is_dark_mode", return_value=True),
    ):
        async with ConsoleApp().run_test() as pilot:
            await pilot.pause()
            yield pilot


class TestConsoleAppFlows:
    async def test_main_screen_mounted_and_generating(self, console_pilot) -> None:
        app = console_pilot.app
        assert app._main_screen is not None
        assert app.is_generating is True

    async def test_sidebar_toggle_binding(self, console_pilot) -> None:
        app = console_pilot.app
        screen = app._main_screen
        sidebar = screen.query_one("#sidebar")
        assert sidebar.display is False
        await console_pilot.press("ctrl+b")
        assert sidebar.display is True
        await console_pilot.press("ctrl+b")
        assert sidebar.display is False

    async def test_help_panel_toggle_and_escape(self, console_pilot) -> None:
        from textual.widgets import HelpPanel

        app = console_pilot.app
        await app.action_show_help_panel()
        await console_pilot.pause()
        assert len(app.screen.query(HelpPanel)) == 1
        # Second invocation removes it
        await app.action_show_help_panel()
        await console_pilot.pause()
        assert len(app.screen.query(HelpPanel)) == 0
        # Escape path via MainScreen.on_key
        await app.action_show_help_panel()
        await console_pilot.pause()
        await console_pilot.press("escape")
        await console_pilot.pause()
        assert len(app.screen.query(HelpPanel)) == 0

    async def test_generating_state_propagates(self, console_pilot) -> None:
        app = console_pilot.app
        conv = app.query_one("#toad-conversation")
        app.is_generating = False
        assert conv.is_generating is False
        app.is_generating = True
        assert conv.is_generating is True

    async def test_theme_follows_system(self, console_pilot) -> None:
        app = console_pilot.app
        assert app.theme == "dark"
        with patch("mini_opencode.cli.app.is_dark_mode", return_value=False):
            app._check_system_theme()
        assert app.theme == "light"

    async def test_stop_agent_cancels_worker(self, console_pilot) -> None:
        app = console_pilot.app
        cancel = MagicMock()
        app._current_worker = SimpleNamespace(is_finished=False, cancel=cancel)
        await app.action_stop_agent()
        cancel.assert_called_once()
        assert app._current_worker is None
        assert app.is_generating is False
        assert app.agent_controller._cancelled is True

    async def test_stop_agent_noop_without_worker(self, console_pilot) -> None:
        app = console_pilot.app
        app._current_worker = None
        await app.action_stop_agent()  # must not raise

    async def test_session_selected_none_is_noop(self, console_pilot) -> None:
        await console_pilot.app._on_session_selected(None)

    async def test_session_selected_without_checkpointer(self, console_pilot) -> None:
        app = console_pilot.app
        app.agent_controller._session = None
        await app._on_session_selected("t1")  # returns early, no crash


class TestMainScreenSubmit:
    async def test_slash_command_routed_to_controller(self, console_pilot) -> None:
        app = console_pilot.app
        app.is_generating = False
        app.command_controller = MagicMock()
        event = SimpleNamespace(text="/help", image_paths=[])
        await app._main_screen._on_user_submitted(event)
        app.command_controller.handle_slash_command.assert_called_once_with("/help")

    async def test_submit_blocked_while_generating(self, console_pilot) -> None:
        app = console_pilot.app
        app.is_generating = True
        app.command_controller = MagicMock()
        await app._main_screen._on_user_submitted(SimpleNamespace(text="/help", image_paths=[]))
        app.command_controller.handle_slash_command.assert_not_called()

    async def test_empty_input_ignored(self, console_pilot) -> None:
        app = console_pilot.app
        app.is_generating = False
        await app._main_screen._on_user_submitted(SimpleNamespace(text="   ", image_paths=[]))
        assert app.is_generating is False

    async def test_normal_input_starts_worker(self, console_pilot, monkeypatch) -> None:
        app = console_pilot.app
        app.is_generating = False
        screen = app._main_screen
        result = MessageProcessingResult(
            message=HumanMessage(content="hi"),
            model=None,
            has_images=False,
            model_name="test",
        )
        monkeypatch.setattr(screen, "_process_user_input", AsyncMock(return_value=result))
        handle = AsyncMock()
        monkeypatch.setattr(app.agent_controller, "handle_user_input", handle)
        await screen._on_user_submitted(SimpleNamespace(text="hi", image_paths=[]))
        await console_pilot.pause()
        assert app.is_generating is True
        assert app._current_worker is not None
        handle.assert_called_once()

    async def test_stop_requested_cancels_and_notifies(self, console_pilot) -> None:
        app = console_pilot.app
        cancel = MagicMock()
        app._current_worker = SimpleNamespace(is_finished=False, cancel=cancel)
        app._main_screen._on_stop_requested(SimpleNamespace())
        await console_pilot.pause()
        cancel.assert_called_once()
        assert app._current_worker is None
        assert app.agent_controller._cancelled is True

    async def test_process_input_fallback_on_error(self, console_pilot) -> None:
        app = console_pilot.app
        with patch(
            "mini_opencode.services.message_processor.get_message_processor",
            side_effect=RuntimeError("boom"),
        ):
            result = await app._main_screen._process_user_input("plain text", [])
        assert result is not None
        assert result.model_name == "fallback"
        assert result.message.content == "plain text"

    async def test_file_selected_inserts_path(self, console_pilot) -> None:
        app = console_pilot.app
        screen = app._main_screen
        event = SimpleNamespace(node=SimpleNamespace(data=SimpleNamespace(path="src/x.py")))
        screen._on_file_selected(event)
        await console_pilot.pause()
        ta = app.query_one("#prompt-textarea")
        assert "@src/x.py " in ta.text


class _FakeShell:
    def __init__(self) -> None:
        self.listeners: list = []
        self.inputs: list[str] = []
        self.started = False

    def add_output_listener(self, cb) -> None:  # noqa: ANN001
        self.listeners.append(cb)

    def remove_output_listener(self, cb) -> None:  # noqa: ANN001
        self.listeners.remove(cb)

    async def start(self) -> None:
        self.started = True

    async def write_input(self, char: str) -> None:
        self.inputs.append(char)


class _TerminalApp(App[None]):
    def compose(self) -> ComposeResult:
        from mini_opencode.cli.components.terminal.terminal_view import TerminalView

        yield TerminalView(id="terminal")


@pytest.fixture
async def terminal_pilot():
    shell = _FakeShell()
    with patch(
        "mini_opencode.cli.components.terminal.terminal_view.get_shared_shell",
        return_value=shell,
    ):
        async with _TerminalApp().run_test() as pilot:
            await pilot.pause()
            yield pilot, shell


def _key(key: str, character: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(key=key, character=character, stop=lambda: None)


class TestTerminalShellWiring:
    async def test_mount_subscribes_and_starts(self, terminal_pilot) -> None:
        pilot, shell = terminal_pilot
        view = pilot.app.query_one("#terminal")
        assert view._on_shell_output in shell.listeners
        assert shell.started is True

    async def test_output_buffered_per_line(self, terminal_pilot) -> None:
        pilot, shell = terminal_pilot
        view = pilot.app.query_one("#terminal")
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, view._on_shell_output, "par")
        await pilot.pause()
        assert len(list(view.children)) == 0  # partial line stays buffered
        await loop.run_in_executor(None, view._on_shell_output, "tial\nnext\n")
        await pilot.pause()
        texts = [str(c.render()) for c in view.children]
        assert texts == ["partial", "next"]

    async def test_key_forwarding_printable_and_special(self, terminal_pilot) -> None:
        pilot, shell = terminal_pilot
        view = pilot.app.query_one("#terminal")
        await view.on_key(_key("a", "a"))
        await view.on_key(_key("enter"))
        await view.on_key(_key("up"))
        assert shell.inputs == ["a", "\n", "\x1b[A"]

    async def test_global_hotkeys_not_forwarded(self, terminal_pilot) -> None:
        pilot, shell = terminal_pilot
        view = pilot.app.query_one("#terminal")
        await view.on_key(_key("ctrl+g"))
        await view.on_key(_key("f1"))
        assert shell.inputs == []

    async def test_unknown_key_ignored(self, terminal_pilot) -> None:
        pilot, shell = terminal_pilot
        view = pilot.app.query_one("#terminal")
        await view.on_key(_key("f5"))
        assert shell.inputs == []

    async def test_ctrl_c_copies_selection(self, terminal_pilot, monkeypatch) -> None:
        pilot, shell = terminal_pilot
        view = pilot.app.query_one("#terminal")
        view.write("line1")
        view.write("line2")
        await pilot.pause()
        copied: list[str] = []
        monkeypatch.setattr(pilot.app, "copy_to_clipboard", copied.append)
        view._selected_items = [c for c in view.children if isinstance(c, Static)]
        await view.on_key(_key("ctrl+c"))
        assert copied == ["line1\nline2"]
        assert shell.inputs == []

    async def test_mouse_drag_selects_range(self, terminal_pilot) -> None:
        pilot, shell = terminal_pilot
        view = pilot.app.query_one("#terminal")
        for i in range(3):
            view.write(f"row{i}")
        await pilot.pause()
        view.on_mouse_down(SimpleNamespace(y=0, stop=lambda: None))
        view.on_mouse_move(SimpleNamespace(y=2, stop=lambda: None))
        view.on_mouse_up(SimpleNamespace(stop=lambda: None))
        assert len(view._selected_items) == 3
        assert all(c.has_class("selected") for c in view._selected_items)

    async def test_click_clears_selection(self, terminal_pilot) -> None:
        pilot, shell = terminal_pilot
        view = pilot.app.query_one("#terminal")
        view.write("row")
        await pilot.pause()
        view.on_mouse_down(SimpleNamespace(y=0, stop=lambda: None))
        view.on_mouse_up(SimpleNamespace(stop=lambda: None))
        assert view._selected_items
        view.on_click(SimpleNamespace(stop=lambda: None))
        assert view._selected_items == []

    async def test_write_during_selection_clears_it(self, terminal_pilot) -> None:
        pilot, shell = terminal_pilot
        view = pilot.app.query_one("#terminal")
        view.write("row")
        await pilot.pause()
        view.on_mouse_down(SimpleNamespace(y=0, stop=lambda: None))
        assert view._selecting is True
        view.write("more")
        assert view._selecting is False
        assert view._selected_items == []

    async def test_index_clamped_to_children(self, terminal_pilot) -> None:
        pilot, shell = terminal_pilot
        view = pilot.app.query_one("#terminal")
        view.write("only")
        await pilot.pause()
        assert view._get_item_index_at_y(999.0) == 0
