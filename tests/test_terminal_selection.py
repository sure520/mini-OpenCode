#!/usr/bin/env python
"""Test script for TerminalView mouse selection functionality"""

from textual.app import App, ComposeResult
from textual.widgets import Button, Static
from textual.containers import Horizontal

from mini_opencode.cli.components.terminal.terminal_view import TerminalView


class TestTerminalApp(App):
    """Test application for TerminalView selection"""

    CSS = """
    Screen {
        layout: vertical;
    }

    #controls {
        height: auto;
        padding: 1;
        background: $surface;
    }

    #terminal-view {
        height: 1fr;
    }
    """

    def compose(self) -> ComposeResult:
        yield Horizontal(
            Button("Write 10 lines", id="write-10"),
            Button("Write 50 lines", id="write-50"),
            Button("Write 100 lines", id="write-100"),
            Button("Clear", id="clear"),
            id="controls"
        )
        yield TerminalView(id="terminal-view")

    def on_mount(self) -> None:
        self.title = "TerminalView Selection Test"
        terminal = self.query_one("#terminal-view", TerminalView)
        terminal.write("=== TerminalView Mouse Selection Test ===")
        terminal.write("Click and drag to select lines")
        terminal.write("Try with different amounts of content")
        terminal.write("")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        terminal = self.query_one("#terminal-view", TerminalView)
        
        if event.button.id == "write-10":
            terminal.write("--- Writing 10 lines ---")
            for i in range(10):
                terminal.write(f"Line {i + 1}: This is test content")
        
        elif event.button.id == "write-50":
            terminal.write("--- Writing 50 lines ---")
            for i in range(50):
                terminal.write(f"Line {i + 1}: Test content for selection testing")
        
        elif event.button.id == "write-100":
            terminal.write("--- Writing 100 lines ---")
            for i in range(100):
                terminal.write(f"Line {i + 1}: Extended test content for scrolling selection")
        
        elif event.button.id == "clear":
            terminal.clear()
            terminal.write("Terminal cleared")


if __name__ == "__main__":
    app = TestTerminalApp()
    app.run()
