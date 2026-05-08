"""Loading throbber for the Toad-style conversation."""

from __future__ import annotations

from textual.reactive import var
from textual.widgets import Static


class Throbber(Static):
    """A small loading indicator that appears when the agent is busy."""

    DEFAULT_CSS = """
    Throbber {
        width: 100%;
        height: 1;
        layer: base;
        visibility: hidden;
        color: $primary;
    }

    Throbber.-busy {
        visibility: visible;
    }
    """

    _busy: var[bool] = var(False)

    def watch__busy(self, busy: bool) -> None:
        self.set_class(busy, "-busy")
        self.update("⠋ Thinking..." if busy else "")

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
