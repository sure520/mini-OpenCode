"""Plan panel widget for the Toad sidebar.

Shows the agent's plan / todo items as a grid layout.
Inspired by Toad's Plan widget.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from textual.app import ComposeResult
from textual.containers import Grid
from textual.message import Message
from textual.widgets import Static


@dataclass
class PlanEntry:
    """A single plan entry."""

    content: str
    priority: str = "medium"  # low / medium / high
    status: str = "pending"  # pending / in_progress / complete


class PlanView(Grid):
    """Grid-based plan view for the sidebar.

    Displays plan entries with status indicators and priority colors.
    """

    DEFAULT_CSS = """
    PlanView {
        color: $primary;
        border: none;
        background: transparent;
        padding: 0 1 0 0;
        height: auto;
        grid-size: 2;
        grid-columns: auto 1fr;
        grid-rows: auto;
    }

    PlanView .status {
        padding: 0 0 0 0;
        color: $text-primary;
    }

    PlanView .status-pending {
        opacity: 0.6;
    }

    PlanView .priority-high {
        color: $error;
    }

    PlanView .priority-medium {
        color: $warning;
    }

    PlanView .priority-low {
        color: $success;
    }

    PlanView .plan-text {
        color: $text-primary;
    }

    PlanView .no-plan {
        text-style: dim italic;
        color: $text-muted;
    }
    """

    def __init__(self, entries: list[PlanEntry] | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._entries = entries or []

    def compose(self) -> ComposeResult:
        if not self._entries:
            yield Static("No active plan", classes="no-plan")
            return
        for entry in self._entries:
            icon = self._status_icon(entry.status)
            yield Static(icon, classes=f"status status-{entry.status}")
            yield Static(
                entry.content,
                classes=f"plan-text priority-{entry.priority}",
            )

    @property
    def entries(self) -> list[PlanEntry]:
        return self._entries

    @entries.setter
    def entries(self, new_entries: list[PlanEntry]) -> None:
        self._entries = new_entries
        self._refresh()

    def update_from_todos(self, todos: list[dict[str, Any]]) -> None:
        """Update from the todo_write tool format."""
        entries = []
        for todo in todos:
            entries.append(
                PlanEntry(
                    content=todo.get("content", ""),
                    priority=todo.get("priority", "medium"),
                    status=todo.get("status", "pending"),
                )
            )
        self.entries = entries

    def _refresh(self) -> None:
        """Rebuild the widget children."""
        for child in list(self.children):
            child.remove()
        for item in self.compose():
            self.mount(item)

    @staticmethod
    def _status_icon(status: str) -> str:
        match status:
            case "complete":
                return "✓"
            case "in_progress":
                return "◉"
            case _:
                return "○"
