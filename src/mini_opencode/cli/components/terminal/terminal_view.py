import asyncio
import sys

from textual import events
from textual.containers import VerticalScroll
from textual.widgets import Static

from mini_opencode.services.shell import get_shared_shell


class TerminalView(VerticalScroll):
    """Terminal view component with mouse selection support.

    The view doubles as the visible end of the SharedShell:
    - shell output is broadcast here via add_output_listener()
    - keystrokes (when focused) are forwarded to the shell via write_input()
    """

    DEFAULT_CSS = """
    TerminalView {
        padding: 1 2;
        scrollbar-size: 1 1;
        scrollbar-background: $surface;
        scrollbar-color: $primary-darken-2;
        scrollbar-color-hover: $primary;
        scrollbar-color-active: $primary-lighten-1;
    }

    TerminalView Static {
        width: 1fr;
    }

    TerminalView Static.muted {
        color: $text-muted;
    }

    TerminalView Static.selected {
        background: $primary;
        color: $foreground;
    }
    """

    can_focus = True

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._selecting = False
        self._selection_start = None
        self._selection_end = None
        self._selected_items = []
        self._shell = None
        self._line_buffer: str = ""

    def on_mount(self) -> None:
        """Subscribe to the shared shell output stream."""
        try:
            self._shell = get_shared_shell()
            self._shell.add_output_listener(self._on_shell_output)
            asyncio.create_task(self._shell.start())
        except Exception as exc:
            self.write(f"[shell init error: {exc}]\n")

    def on_unmount(self) -> None:
        if self._shell is not None:
            try:
                self._shell.remove_output_listener(self._on_shell_output)
            except Exception:
                pass

    def _on_shell_output(self, text: str) -> None:
        """Receive output from the shared shell and render line by line."""
        if not text:
            return
        # The shell may emit partial chunks. Collect into a buffer and flush
        # whole lines as separate Static widgets so selection works per-line.
        self._line_buffer += text
        while "\n" in self._line_buffer:
            line, _, rest = self._line_buffer.partition("\n")
            self._line_buffer = rest
            if line:
                self.app.call_from_thread(self.write, line)
            else:
                self.app.call_from_thread(self.write, "")
        # Leave any trailing partial line in the buffer until a newline arrives.

    def write(self, text: str, muted: bool = False) -> None:
        """Add output to terminal"""
        if self._selecting:
            self._selecting = False
            self._clear_selection()
        item = Static(text, classes=f"{'muted' if muted else ''}")
        self.mount(item)
        self.scroll_end(animate=True)

    def clear(self) -> None:
        """Clear all output from terminal"""
        self._selected_items.clear()
        self._selection_start = None
        self._selection_end = None
        for child in list(self.children):
            child.remove()

    async def on_key(self, event: events.Key) -> None:
        """Forward focused key presses to the shared shell."""
        if self._shell is None:
            return
        # Don't intercept the global hotkeys (Ctrl+G/F1).
        if event.key in ("ctrl+g", "f1"):
            return
        # Ctrl+C: copy selected text to clipboard.
        if event.key == "ctrl+c":
            if self._selected_items:
                self._copy_selection()
            event.stop()
            return
        # Map Textual key names to raw characters/control codes.
        char = self._key_to_chars(event)
        if char is None:
            return
        try:
            await self._shell.write_input(char)
        except Exception as exc:
            self.write(f"[shell write error: {exc}]")
        event.stop()

    @staticmethod
    def _key_to_chars(event: events.Key) -> str | None:
        """Translate a Textual Key event to bytes the shell expects."""
        # Printable characters come through as event.character.
        if event.character and event.character.isprintable():
            return event.character
        # Special keys we care about for an interactive shell.
        mapping = {
            "enter": "\n",
            "tab": "\t",
            "space": " ",
            "backspace": "\x7f" if sys.platform != "win32" else "\b",
            "escape": "\x1b",
            "up": "\x1b[A",
            "down": "\x1b[B",
            "right": "\x1b[C",
            "left": "\x1b[D",
            "home": "\x1b[H",
            "end": "\x1b[F",
            "delete": "\x1b[3~",
        }
        return mapping.get(event.key)

    def _clear_selection(self) -> None:
        """Clear current selection"""
        for item in self._selected_items:
            item.remove_class("selected")
        self._selected_items.clear()
        self._selection_start = None
        self._selection_end = None

    def _update_selection(self) -> None:
        """Update selection highlighting"""
        # Reset only the highlight; _clear_selection would also wipe the
        # selection anchors that were just set by the mouse handlers.
        for item in self._selected_items:
            item.remove_class("selected")
        self._selected_items.clear()

        if self._selection_start is None or self._selection_end is None:
            return

        children = list(self.children)
        if not children:
            return

        start_idx = min(self._selection_start, self._selection_end)
        end_idx = max(self._selection_start, self._selection_end)

        start_idx = max(0, min(start_idx, len(children) - 1))
        end_idx = max(0, min(end_idx, len(children) - 1))

        for i in range(start_idx, end_idx + 1):
            if i < len(children):
                child = children[i]
                if isinstance(child, Static):
                    child.add_class("selected")
                    self._selected_items.append(child)

    def _copy_selection(self) -> None:
        """Copy selected text to clipboard."""
        if not self._selected_items:
            return
        parts: list[str] = []
        for item in self._selected_items:
            # Static.renderable was removed in newer Textual; fall back to .content.
            content = getattr(item, "renderable", None)
            if content is None:
                content = getattr(item, "content", None)
            if content is not None:
                parts.append(str(content))
        text = "\n".join(parts)
        if text:
            self.app.copy_to_clipboard(text)

    def _get_item_index_at_y(self, y: float) -> int:
        """Get the item index at a given y coordinate, accounting for scrolling"""
        scroll_offset = self.scroll_target_y
        absolute_y = y + scroll_offset
        children = list(self.children)
        if not children:
            return 0

        item_height = 1
        index = int(absolute_y / item_height)
        return max(0, min(index, len(children) - 1))

    def on_mouse_down(self, event: events.MouseDown) -> None:
        """Handle mouse button press - start selection"""
        self._selecting = True
        children = list(self.children)
        if children:
            item_index = self._get_item_index_at_y(event.y)
            self._selection_start = item_index
            self._selection_end = item_index
            self._update_selection()
        event.stop()

    def on_mouse_up(self, event: events.MouseUp) -> None:
        """Handle mouse button release - end selection"""
        self._selecting = False
        event.stop()

    def on_mouse_move(self, event: events.MouseMove) -> None:
        """Handle mouse movement - update selection"""
        if self._selecting:
            children = list(self.children)
            if children:
                item_index = self._get_item_index_at_y(event.y)
                self._selection_end = item_index
                self._update_selection()

                auto_scroll_margin = 3
                if event.y < auto_scroll_margin:
                    self.scroll_target_y = max(0, self.scroll_target_y - 2)
                elif event.y > self.size.height - auto_scroll_margin:
                    self.scroll_target_y = min(
                        self.max_scroll_y,
                        self.scroll_target_y + 2
                    )
            event.stop()

    def on_click(self, event: events.Click) -> None:
        """Handle click - clear selection if not dragging"""
        if not self._selecting:
            self._clear_selection()
        event.stop()
