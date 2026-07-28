"""mini-OpenCode TUI application shell.

ConsoleApp keeps cross-cutting concerns:
- controller wiring
- theme tracking
- top-level actions (quit, stop_agent)
- screen registration

The actual Toad-style layout (sidebar + conversation) lives in
``MainScreen``.
"""

from __future__ import annotations

import asyncio
import signal
import sys
from typing import Any

from textual.app import App
from textual.binding import Binding
from textual.css.query import NoMatches
from textual.worker import Worker

from mini_opencode import project
from mini_opencode.cli.controllers import (
    AgentController,
    CommandController,
    SuggestionController,
)
from mini_opencode.cli.screens import (
    MainScreen,
    SessionsScreen,
    SettingsScreen,
)
from mini_opencode.cli.theme import DARK_THEME, LIGHT_THEME, is_dark_mode
from mini_opencode.models.ids import SessionId


class ConsoleApp(App[Any]):
    """The main application for mini-OpenCode."""

    TITLE = "mini-OpenCode"
    ENABLE_COMMAND_PALETTE = False
    CSS_PATH = "app.tcss"
    BINDING_GROUP_TITLE = "System"
    BINDINGS = [
        Binding(
            "ctrl+q",
            "quit",
            "Quit",
            tooltip="Exit application",
            priority=True,
        ),
        Binding(
            "ctrl+g",
            "stop_agent",
            "Stop",
            tooltip="Cancel current agent task",
            priority=True,
        ),
        Binding(
            "ctrl+r",
            "open_sessions",
            "Sessions",
            tooltip="Resume a saved session",
            priority=True,
        ),
        Binding(
            "f1",
            "show_help_panel",
            "Help",
            tooltip="Show keyboard shortcuts",
            priority=True,
        ),
        Binding(
            "f2",
            "open_settings",
            "Settings",
            tooltip="Open settings",
            priority=True,
        ),
    ]

    SCREENS = {
        "main": MainScreen,
        "sessions": SessionsScreen,
        "settings": SettingsScreen,
    }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._is_generating = False
        self._current_worker: Worker | None = None
        self._main_screen: MainScreen | None = None
        self._shutdown_requested = False
        self._signal_count = 0  # Track repeated signals for force-quit

        # Initialize controllers (they hold a reference to the app).
        self.agent_controller = AgentController(self)
        self.command_controller = CommandController(self, self.agent_controller)
        self.suggestion_controller = SuggestionController(
            self, self.command_controller
        )

    # ------------------------------------------------------------------
    # Generating-state pass-through
    # ------------------------------------------------------------------

    @property
    def is_generating(self) -> bool:
        return self._is_generating

    @is_generating.setter
    def is_generating(self, value: bool) -> None:
        self._is_generating = value
        if self._main_screen is not None:
            self._main_screen.update_generating_state(value)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def on_mount(self) -> None:
        self.register_theme(DARK_THEME)
        self.register_theme(LIGHT_THEME)
        self.theme = "dark" if is_dark_mode() else "light"
        self.sub_title = str(project.root_dir)

        # Create and push the main screen, keep a reference for query routing.
        screen = MainScreen()
        self._main_screen = screen
        self.push_screen(screen)

        # Mark generating until the agent finishes its async init.
        self.is_generating = True

        asyncio.create_task(self.agent_controller.init_agent())
        self.set_interval(2.0, self._check_system_theme)

        # Register OS signal handlers for graceful shutdown
        self._register_signal_handlers()

    def _check_system_theme(self) -> None:
        new_theme = "dark" if is_dark_mode() else "light"
        if self.theme != new_theme:
            self.theme = new_theme

    # ------------------------------------------------------------------
    # Signal handling for graceful shutdown
    # ------------------------------------------------------------------

    def _register_signal_handlers(self) -> None:
        """Register SIGINT/SIGTERM handlers for graceful shutdown.

        Uses ``loop.add_signal_handler`` (asyncio-safe) instead of
        ``signal.signal`` to avoid threading issues.
        Not available on Windows — falls back to Textual's default.
        """
        if sys.platform == "win32":
            # Windows: add_signal_handler is not supported.
            # Textual's built-in Ctrl+C handling is sufficient.
            return
        try:
            loop = asyncio.get_running_loop()
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(sig, self._on_shutdown_signal, sig)
        except (NotImplementedError, RuntimeError):
            pass  # Platform doesn't support it

    def _on_shutdown_signal(self, sig: signal.Signals) -> None:
        """Handle OS shutdown signals.

        First signal: request graceful cancel of current agent work.
        Second signal: force exit immediately.
        """
        self._signal_count += 1

        if self._signal_count >= 2:
            # Force quit on repeated signal
            self.exit()
            return

        if self._is_generating:
            # Cancel the running agent gracefully
            self._shutdown_requested = True
            self.agent_controller._cancelled = True
            if self._current_worker and not self._current_worker.is_finished:
                self._current_worker.cancel()
        else:
            # Not generating — exit immediately with cleanup
            self.run_worker(self._graceful_exit())

    async def _graceful_exit(self) -> None:
        """Save state and clean up before exiting.

        Ensures the checkpoint is persisted so the session can be
        resumed on next launch.
        """
        try:
            await self.agent_controller.save_current_history()
        except Exception:
            pass
        try:
            await self.agent_controller.cleanup()
        except Exception:
            pass
        self.exit()

    # ------------------------------------------------------------------
    # Query routing: prefer MainScreen so controllers keep working even
    # when a modal screen (Sessions/Settings) is on top.
    # ------------------------------------------------------------------

    def query_one(self, *args: Any, **kwargs: Any) -> Any:
        if self._main_screen is not None:
            try:
                return self._main_screen.query_one(*args, **kwargs)
            except NoMatches:
                pass
        return super().query_one(*args, **kwargs)

    def query(self, *args: Any, **kwargs: Any) -> Any:
        if self._main_screen is not None:
            return self._main_screen.query(*args, **kwargs)
        return super().query(*args, **kwargs)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    async def action_quit(self) -> None:
        await self.command_controller.action_quit()

    async def action_stop_agent(self) -> None:
        if self._current_worker and not self._current_worker.is_finished:
            self.is_generating = False
            self.agent_controller._cancelled = True
            self._current_worker.cancel()
            self._current_worker = None
            try:
                from mini_opencode.cli.components.toad import ToadConversation
                conv = self.query_one("#toad-conversation", ToadConversation)
                conv.add_agent_response("**Operation cancelled by user.**")
                conv.focus_prompt()
            except Exception:
                pass

    async def action_open_sessions(self) -> None:
        await self.push_screen("sessions", self._on_session_selected)

    async def action_open_settings(self) -> None:
        await self.push_screen("settings")

    async def _on_session_selected(self, thread_id: SessionId | None) -> None:
        if not thread_id:
            return
        from mini_opencode.services.session_history import SessionHistoryReader

        session = getattr(self.agent_controller, "_session", None)
        checkpointer = session.checkpointer if session else None
        if checkpointer is None:
            return
        reader = SessionHistoryReader(checkpointer)
        messages = await reader.aget_messages(thread_id)
        if not messages:
            return

        await self.agent_controller.save_current_history()
        await self.agent_controller.load_session(thread_id, messages)

    async def action_show_help_panel(self) -> None:
        """Toggle the help panel on/off.

        Textual's default implementation only mounts the panel but
        never removes it, leaving the user stuck with no way to
        dismiss it.  We override to make F1 a proper toggle and
        also allow Escape to close the panel.
        """
        from textual.widgets import HelpPanel

        try:
            panel = self.screen.query_one(HelpPanel)
        except NoMatches:
            panel = None

        if panel is not None:
            panel.remove()
            self.focus_input()
        else:
            self.screen.mount(HelpPanel())

    # ------------------------------------------------------------------
    # Focus helper
    # ------------------------------------------------------------------

    def focus_input(self) -> None:
        """Focus the prompt input in the conversation."""
        if self._main_screen is not None:
            self._main_screen.focus_prompt()

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------

    def on_unmount(self) -> None:
        """Safety-net cleanup: ensure resources are released on unexpected exits.

        Under normal operation ("/quit" or "Ctrl+Q"), ``action_quit`` already
        performs full cleanup before calling ``app.exit()``.  This fallback
        catches edge-cases where the app is torn down via a different path.
        """
        if hasattr(self, "agent_controller"):
            asyncio.ensure_future(self.agent_controller.cleanup())
