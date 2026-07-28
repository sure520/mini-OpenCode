#!/usr/bin/env python
"""Test script for TerminalView resize functionality"""

from textual.app import App, ComposeResult
from textual.widgets import Button, Static
from textual.containers import Horizontal, Vertical

from mini_opencode.cli.components.terminal.resize_grip import ResizeGrip
from mini_opencode.cli.components.terminal.terminal_view import TerminalView


class TestResizeApp(App):
    """Test application for TerminalView resize"""

    CSS = """
    Screen {
        layout: vertical;
    }

    #top-panel {
        height: 1fr;
        background: $surface;
        padding: 1;
    }

    #resize-grip {
        height: 3;
        width: 1fr;
        background: $surface;
        cursor: ns-resize;
    }

    #resize-grip:hover {
        background: $primary;
    }

    #resize-grip.dragging {
        background: $primary-darken-1;
    }

    #bottom-panel {
        height: 30%;
        min-height: 10;
        max-height: 80%;
        background: $panel;
    }
    """

    def compose(self) -> ComposeResult:
        yield Static("Top Panel - Editor Area", id="top-panel")
        yield ResizeGrip(id="resize-grip")
        with Vertical(id="bottom-panel"):
            yield TerminalView(id="terminal-view")

    def on_mount(self) -> None:
        self.title = "TerminalView Resize Test"
        terminal = self.query_one("#terminal-view", TerminalView)
        terminal.write("=== TerminalView Resize Test ===")
        terminal.write("Drag the gray bar above to resize this area")
        terminal.write("")
        
        for i in range(20):
            terminal.write(f"Line {i + 1}: Test content")


if __name__ == "__main__":
    app = TestResizeApp()
    app.run()
