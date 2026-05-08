"""Floating dropdown menu for slash command suggestions.

Appears above the prompt input when the user types ``/`` and
disappears when the menu is dismissed, the input no longer starts
with ``/``, or a space is typed.

Interaction:
- Type more characters to filter the list.
- Up / Down arrows navigate the selection.
- Tab or Enter fills the selected command into the input.
- Escape dismisses the menu.
"""

from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.message import Message
from textual.widgets import Static


class SlashCommandMenu(Vertical):
    """Floating dropdown showing slash command suggestions."""

    DEFAULT_CSS = """
    SlashCommandMenu {
        dock: bottom;
        height: auto;
        max-height: 12;
        background: $surface;
        border: tall $primary 60%;
        margin: 0 2 0 2;
        padding: 0 1;
        display: none;
        overflow-y: auto;
    }

    SlashCommandMenu.visible {
        display: block;
    }

    SlashCommandMenu .slash-cmd-row {
        height: 1;
        padding: 0 1;
        width: 1fr;
        content-align: left middle;
    }

    SlashCommandMenu .slash-cmd-row.selected {
        background: $accent 30%;
    }

    SlashCommandMenu .slash-cmd-name {
        color: $text-accent;
        text-style: bold;
    }

    SlashCommandMenu .slash-cmd-desc {
        color: $text-muted;
    }
    """

    class CommandSelected(Message):
        """Posted when the user selects a command (Tab / Enter / click)."""

        def __init__(self, command: str) -> None:
            self.command = command
            super().__init__()

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._matches: list[tuple[str, str]] = []  # (command, description)
        self._selected_index: int = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def show_commands(self, matches: list[tuple[str, str]]) -> None:
        """Show matching commands.

        Args:
            matches: List of (command, description) tuples.
        """
        self._matches = matches
        self._selected_index = 0
        self._rebuild()
        self.add_class("visible")

    def hide(self) -> None:
        """Hide the menu."""
        self.remove_class("visible")
        self._matches = []
        self._selected_index = 0

    @property
    def is_visible(self) -> bool:
        """Whether the menu is currently visible."""
        return self.has_class("visible")

    @property
    def selected_command(self) -> str | None:
        """Return the currently selected command text, or ``None``."""
        if self._matches and 0 <= self._selected_index < len(self._matches):
            return self._matches[self._selected_index][0]
        return None

    def move_selection(self, direction: int) -> None:
        """Move the selection up (*direction* = -1) or down (+1)."""
        if not self._matches:
            return
        self._selected_index = (self._selected_index + direction) % len(self._matches)
        self._rebuild()

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _rebuild(self) -> None:
        """Rebuild the command list display."""
        # Remove existing children.
        for child in list(self.children):
            child.remove()

        for i, (cmd, desc) in enumerate(self._matches):
            classes = "slash-cmd-row"
            if i == self._selected_index:
                classes += " selected"
            row = Static(
                f"[slash-cmd-name]{cmd}[/]  [slash-cmd-desc]{desc}[/]",
                classes=classes,
            )
            self.mount(row)
