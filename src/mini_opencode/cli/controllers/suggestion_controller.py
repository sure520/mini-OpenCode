from datetime import datetime
from typing import Any

from textual.app import App

from mini_opencode import project
from mini_opencode.cli.components.toad import ToadConversation
from mini_opencode.cli.components.toad.slash_command_menu import SlashCommandMenu

from .command_controller import CommandController


class SuggestionController:
    """Controller for handling input suggestions.

    In the Toad-style UI, slash command suggestions are shown in a
    ``SlashCommandMenu`` dropdown that appears above the prompt input.
    The menu is managed by ``ToadPrompt`` which handles key events
    for navigation and completion.

    This controller provides the matching logic that can be called
    from any component that needs slash command completions.
    """

    def __init__(self, app: "App[Any]", command_controller: "CommandController"):
        self.app = app
        self.command_controller = command_controller

    def _conv(self) -> ToadConversation:
        return self.app.query_one("#toad-conversation", ToadConversation)

    def get_matching_commands(self, text: str) -> list[tuple[str, str]]:
        """Return matching slash commands for the given input text.

        Args:
            text: The current input text (should start with ``/``).

        Returns:
            List of (command, description) tuples.
        """
        if not text.startswith("/") or " " in text:
            return []
        query = text.lower()
        return [
            (cmd, self.command_controller.COMMAND_DESCRIPTIONS.get(cmd, ""))
            for cmd in self.command_controller.SLASH_COMMANDS
            if cmd.startswith(query)
        ]

    def update_suggestions(self, text: str) -> None:
        """Update suggestions based on input text.

        This method is kept for backward compatibility.  The primary
        slash menu logic is now handled directly by ``ToadPrompt``
        via ``_update_slash_menu``.
        """
        # Only show suggestions if text starts with / and has no spaces
        if text.startswith("/") and " " not in text:
            matches = self.get_matching_commands(text)
            # The actual menu display is handled by ToadPrompt.
            # This method can be used as an alternative entry point
            # for external callers that need to trigger suggestions.
        elif text.startswith("/resume "):
            sessions = self.command_controller.history_manager.list_sessions(
                project_root=project.root_dir
            )
            if not sessions and text == "/resume ":
                self._conv().add_shell_result("No sessions available to resume.")

    def navigate_suggestions(self, direction: int) -> None:
        """Move selection in suggestions list.

        Delegates to the ``SlashCommandMenu`` if visible.
        """
        try:
            menu = self.app.query_one("#slash-menu", SlashCommandMenu)
            if menu.is_visible:
                menu.move_selection(direction)
        except Exception:
            pass

    def select_suggestion(self) -> None:
        """Handle suggestion selection.

        Delegates to the ``SlashCommandMenu`` if visible.
        """
        try:
            menu = self.app.query_one("#slash-menu", SlashCommandMenu)
            if menu.is_visible:
                cmd = menu.selected_command
                if cmd:
                    menu.hide()
                    return cmd
        except Exception:
            pass
        return None
