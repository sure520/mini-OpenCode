"""Sessions screen: list, resume, or delete saved threads."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import DataTable, Footer, Header, Static

from mini_opencode.services.session_history import (
    SessionEntry,
    SessionHistoryReader,
)

if TYPE_CHECKING:
    pass


class SessionsScreen(ModalScreen[str | None]):
    """Modal that lets the user pick a saved session to resume."""

    BINDINGS = [
        Binding("escape", "dismiss_screen", "Back", priority=True),
        Binding("delete", "delete_thread", "Delete"),
        Binding("d", "delete_thread", "Delete", show=False),
        Binding("enter", "resume_thread", "Resume", priority=True),
    ]

    DEFAULT_CSS = """
    SessionsScreen {
        align: center middle;
    }

    SessionsScreen > #sessions-box {
        width: 90%;
        height: 80%;
        border: thick $primary;
        background: $panel;
    }

    SessionsScreen DataTable {
        height: 1fr;
    }

    SessionsScreen #sessions-empty {
        height: 1fr;
        padding: 4 2;
        content-align: center middle;
        color: $text-muted;
    }

    SessionsScreen #sessions-status {
        dock: bottom;
        height: 1;
        padding: 0 2;
        color: $text-muted;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self._reader: SessionHistoryReader | None = None
        self._entries: list[SessionEntry] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="sessions-box"):
            yield Header()
            yield DataTable(id="sessions-table", cursor_type="row")
            yield Static("", id="sessions-empty")
            yield Static("", id="sessions-status")
            yield Footer()

    def on_mount(self) -> None:
        self.title = "Sessions"
        controller = getattr(self.app, "agent_controller", None)
        checkpointer = getattr(controller, "_session", None)
        checkpointer = checkpointer.checkpointer if checkpointer else None
        if checkpointer is None:
            self._show_empty("No checkpointer available.")
            return

        self._reader = SessionHistoryReader(checkpointer)
        table = self.query_one("#sessions-table", DataTable)
        table.add_columns("Thread", "Created", "Preview")
        self.run_worker(self._areload())

    async def _areload(self) -> None:
        if self._reader is None:
            return
        table = self.query_one("#sessions-table", DataTable)
        table.clear()
        self._entries = await self._reader.alist_threads()
        if not self._entries:
            self._show_empty(
                "No saved sessions yet.\n"
                "Run a chat first, then return here."
            )
            return

        empty = self.query_one("#sessions-empty", Static)
        empty.update("")
        empty.styles.height = 0

        for entry in self._entries:
            table.add_row(
                entry.thread_id,
                entry.created_at,
                entry.preview,
                key=entry.thread_id,
            )
        table.focus()
        self._set_status(
            f"{len(self._entries)} session(s). "
            "Enter = resume, Delete = remove, Esc = back."
        )

    def _show_empty(self, message: str) -> None:
        empty = self.query_one("#sessions-empty", Static)
        empty.update(message)
        self._set_status("")

    def _set_status(self, text: str) -> None:
        self.query_one("#sessions-status", Static).update(text)

    def _selected_thread_id(self) -> str | None:
        if not self._entries:
            return None
        table = self.query_one("#sessions-table", DataTable)
        try:
            row_key = table.coordinate_to_cell_key(table.cursor_coordinate).row_key
        except Exception:
            return None
        return row_key.value if row_key is not None else None

    def action_dismiss_screen(self) -> None:
        self.dismiss(None)

    def action_resume_thread(self) -> None:
        thread_id = self._selected_thread_id()
        if thread_id:
            self.dismiss(thread_id)

    async def action_delete_thread(self) -> None:
        if self._reader is None:
            return
        thread_id = self._selected_thread_id()
        if not thread_id:
            return
        ok = await self._reader.adelete_thread(thread_id)
        if ok:
            self._set_status(f"Deleted {thread_id}.")
            self.run_worker(self._areload())
        else:
            self._set_status(
                f"Could not delete {thread_id} "
                "(checkpointer doesn't expose deletion)."
            )
