#!/usr/bin/env python
"""Simple test for resize functionality"""

from textual.app import App, ComposeResult
from textual.widgets import Static
from textual.containers import Vertical

from mini_opencode.cli.components.terminal.resize_grip import ResizeGrip
from mini_opencode.cli.components.terminal.terminal_view import TerminalView


class SimpleTestApp(App):
    CSS = """
    Screen {
        layout: vertical;
    }

    #top {
        height: 1fr;
        background: $surface;
    }

    #bottom {
        height: 30%;
        background: $panel;
    }
    """

    def compose(self) -> ComposeResult:
        yield Static("Top Area", id="top")
        yield ResizeGrip(id="resize-grip")
        with Vertical(id="bottom"):
            yield TerminalView(id="terminal")

    def on_mount(self) -> None:
        terminal = self.query_one("#terminal", TerminalView)
        for i in range(20):
            terminal.write(f"Line {i}")


if __name__ == "__main__":
    app = SimpleTestApp()
    app.run()
