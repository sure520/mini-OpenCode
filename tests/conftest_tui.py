"""Shared fixtures for Textual TUI headless tests.

Provides lightweight, mock-free App instances so that each component
can be tested in isolation without needing a real terminal, LLM
backend, or Docker sandbox.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from textual.app import App, ComposeResult
from textual.containers import Vertical
from textual.widgets import Static

# ---------------------------------------------------------------------------
# Lightweight stub App classes – one per component under test
# ---------------------------------------------------------------------------


class _TerminalViewApp(App[None]):
    """Minimal app that mounts a single TerminalView."""

    CSS = """
    Screen { layout: vertical; }
    #terminal { height: 1fr; }
    """

    def compose(self) -> ComposeResult:
        from mini_opencode.cli.components.terminal.terminal_view import TerminalView

        yield TerminalView(id="terminal")


class _ChatInputApp(App[None]):
    """Minimal app that mounts ChatInput inside a vertical container."""

    CSS = """
    Screen { layout: vertical; }
    #wrapper { height: 1fr; }
    """

    def compose(self) -> ComposeResult:
        from mini_opencode.cli.components.chat.chat_input import ChatInput

        with Vertical(id="wrapper"):
            yield ChatInput(id="chat-input")


class _ToadPromptApp(App[None]):
    """Minimal app that mounts ToadPrompt."""

    CSS = """
    Screen { layout: vertical; }
    """

    def compose(self) -> ComposeResult:
        from mini_opencode.cli.components.toad.toad_prompt import ToadPrompt

        yield ToadPrompt(id="toad-prompt")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
async def terminal_view_app():
    """Yield a headless App with a TerminalView, with shell auto-start patched out."""
    with patch(
        "mini_opencode.cli.components.terminal.terminal_view.get_shared_shell",
        return_value=None,
    ):
        async with _TerminalViewApp().run_test() as pilot:
            yield pilot


@pytest.fixture
async def chat_input_app():
    """Yield a headless App with a ChatInput."""
    async with _ChatInputApp().run_test() as pilot:
        yield pilot


@pytest.fixture
async def toad_prompt_app():
    """Yield a headless App with a ToadPrompt (no CommandController)."""
    # ToadPrompt._update_slash_menu accesses app.command_controller,
    # so we provide a stub.
    async with _ToadPromptApp().run_test() as pilot:
        pilot.app.command_controller = MagicMock()
        pilot.app.command_controller.SLASH_COMMANDS = ["/help", "/mode", "/clear"]
        pilot.app.command_controller.COMMAND_DESCRIPTIONS = {
            "/help": "Show help",
            "/mode": "Switch mode",
            "/clear": "Clear conversation",
        }
        yield pilot


@pytest.fixture
async def main_screen_app():
    """Yield a headless ConsoleApp with heavy dependencies mocked.

    This patches away:
    - AgentController.init_agent (LLM / memory / Docker)
    - CommandController init (no real slash commands)
    - project.root_dir (avoid FileNotFoundError in DirectoryTree)
    """
    from mini_opencode.cli.app import ConsoleApp

    with (
        patch("mini_opencode.cli.controllers.agent_controller.AgentController.init_agent", new_callable=AsyncMock),
        patch("mini_opencode.cli.controllers.agent_controller.AgentController.start_config_watch", new_callable=AsyncMock),
        patch("mini_opencode.cli.controllers.agent_controller.AgentController.cleanup_sandbox", new_callable=AsyncMock),
        patch("mini_opencode.cli.controllers.agent_controller.AgentController.stop_config_watch", new_callable=AsyncMock),
        patch("mini_opencode.services.shell.reset_shared_shell", new_callable=AsyncMock, return_value=None),
        patch("mini_opencode.cli.app.is_dark_mode", return_value=True),
    ):
        async with ConsoleApp().run_test() as pilot:
            # init_agent is scheduled via create_task in on_mount;
            # give the event loop a tick so the mock can be awaited.
            await pilot.pause()
            yield pilot
