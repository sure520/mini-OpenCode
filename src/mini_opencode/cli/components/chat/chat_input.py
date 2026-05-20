import re

from textual import events, on
from textual.containers import Container, Horizontal
from textual.message import Message
from textual.widgets import Button, TextArea

from mini_opencode.cli.components.terminal.terminal_view import TerminalView

# Common image file extensions used for lightweight validation.
_IMAGE_EXTENSIONS: frozenset[str] = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".ico", ".tiff", ".tif",
})


def parse_image_paths(text: str) -> tuple[str, list[str]]:
    r"""Parse image paths from user input text.

    Supports the ``/image <path>`` command syntax.
    Multiple ``/image`` commands can be used.

    The command is delimited by a lookbehind (``(?<!\S)``) so that
    ``some/image.png`` or ``/image_convert`` is not mistakenly treated
    as a command.

    **Semantic preservation**: Each ``/image <path>`` whose path has a
    recognised image extension is *replaced with just the filename* in
    the cleaned text (e.g. ``/image screenshot.png`` → ``screenshot.png``).
    This keeps the sentence grammatically coherent for the LLM.
    Non-image paths are left untouched.

    Args:
        text: The user input text.

    Returns:
        Tuple of ``(cleaned_text, image_paths)``.

    Examples:
        >>> parse_image_paths("/image screenshot.png What is this?")
        ('screenshot.png What is this?', ['screenshot.png'])
        >>> parse_image_paths("Look at /image a.png and /image b.png")
        ('Look at a.png and b.png', ['a.png', 'b.png'])
        >>> parse_image_paths("Check /image_not_a_command and /image pic.jpg")
        ('Check /image_not_a_command and pic.jpg', ['pic.jpg'])
        >>> parse_image_paths("/image data.csv")
        ('/image data.csv', [])
        >>> parse_image_paths('Use /image "my photo.png" now')
        ('Use my photo.png now', ['my photo.png'])
    """
    # Pattern uses (?<!\S) to ensure /image is preceded by whitespace
    # or start-of-string, preventing matches within other words.
    # Supports double-quoted, single-quoted, and unquoted paths.
    pattern = r'(?<!\S)/image\s+(?:"([^"]+)"|\'([^\']+)\'|([^"\'\s]+))'

    image_paths: list[str] = []

    def _replacer(match: re.Match[str]) -> str:
        """Replace /image <path> with filename if it's a valid image."""
        path = match.group(1) or match.group(2) or match.group(3)
        if any(path.lower().endswith(ext) for ext in _IMAGE_EXTENSIONS):
            image_paths.append(path)
            return path  # preserve semantic: "Look at /image a.png" → "Look at a.png"
        # Non-image path: keep the original /image command verbatim.
        return match.group(0)

    # Replace /image commands in one pass, then collapse whitespace.
    cleaned = re.sub(pattern, _replacer, text)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned, image_paths

class ChatTextArea(TextArea):
    """Custom TextArea that captures Enter and Shift+Enter keys.

    When ``slash_menu_active`` is ``True``, Tab / Up / Down / Escape
    are also intercepted so the ``SlashCommandMenu`` can be
    navigated without the TextArea consuming those keys.
    """

    class EnterPressed(Message):
        """Message sent when Enter is pressed (without Shift)."""
        pass

    class ShiftEnterPressed(Message):
        """Message sent when Shift+Enter is pressed."""
        pass

    class SlashMenuAction(Message):
        """Action triggered for slash command menu navigation."""

        def __init__(self, action: str) -> None:
            self.action = action  # "complete" | "up" | "down" | "dismiss"
            super().__init__()

    # Set by ToadPrompt when the SlashCommandMenu is visible.
    slash_menu_active: bool = False

    def on_key(self, event: events.Key) -> None:
        # When the slash command menu is visible, intercept navigation
        # keys so they go to the menu instead of the TextArea.
        if self.slash_menu_active:
            if event.key == "tab":
                self.post_message(self.SlashMenuAction("complete"))
                event.prevent_default()
                event.stop()
                return
            elif event.key == "up":
                self.post_message(self.SlashMenuAction("up"))
                event.prevent_default()
                event.stop()
                return
            elif event.key == "down":
                self.post_message(self.SlashMenuAction("down"))
                event.prevent_default()
                event.stop()
                return
            elif event.key == "escape":
                self.post_message(self.SlashMenuAction("dismiss"))
                event.prevent_default()
                event.stop()
                return

        if event.key == "shift+enter":
            self.post_message(self.ShiftEnterPressed())
            event.prevent_default()
            event.stop()
        elif event.key == "enter":
            self.post_message(self.EnterPressed())
            event.prevent_default()
            event.stop()


class ChatInput(Container):
    """Custom input for chat with multi-line support, send/stop button, and image support."""

    class Submitted(Message):
        def __init__(self, value: str, image_paths: list[str] | None = None) -> None:
            self.value = value
            self.image_paths = image_paths or []
            super().__init__()

    class StopRequested(Message):
        def __init__(self) -> None:
            super().__init__()

    class NavigateSuggestion(Message):
        def __init__(self, direction: int) -> None:
            self.direction = direction
            super().__init__()

    class SelectSuggestion(Message):
        def __init__(self) -> None:
            super().__init__()

    DEFAULT_CSS = """
    ChatInput {
        dock: bottom;
        margin: 1 2;
        padding: 0;
        background: $boost;
        border: none;
        width: 100%;
        height: auto;
    }

    ChatInput > #input-container {
        height: 3;
        background: $boost;
        border: none;
    }

    ChatInput ChatTextArea {
        width: 1fr;
        height: 100%;
        background: $boost;
        border: none;
        padding: 0;
    }

    ChatInput ChatTextArea:focus {
        border: none;
        background: $boost;
    }

    ChatInput #send-button {
        width: 10;
        height: 100%;
        background: $primary;
        color: $text;
        border: none;
        margin-left: 1;
    }

    ChatInput #send-button:hover {
        background: $accent;
    }

    ChatInput #send-button:disabled {
        background: $surface;
        color: $text-muted;
    }

    ChatInput #send-button.stop-mode {
        background: $error;
        color: $text;
    }

    ChatInput #send-button.stop-mode:hover {
        background: darkred;
    }
    """

    def __init__(self, *args, **kwargs):
        placeholder = kwargs.pop(
            "placeholder",
            "输入消息，Enter 发送，Shift+Enter 换行",
        )
        super().__init__(*args, **kwargs)
        self._placeholder = placeholder
        self._text_area: ChatTextArea | None = None
        self._send_button: Button | None = None
        self.suggestions_active = False
        self._is_generating = False

    def compose(self) -> None:
        with Horizontal(id="input-container"):
            yield ChatTextArea(
                id="chat-textarea",
                placeholder=self._placeholder,
                show_line_numbers=False,
                soft_wrap=True,
            )
            yield Button("发送", id="send-button", variant="primary")

    def on_mount(self) -> None:
        self._text_area = self.query_one("#chat-textarea", ChatTextArea)
        self._send_button = self.query_one("#send-button", Button)
        self._update_button_state()

    @property
    def text(self) -> str:
        if self._text_area:
            return self._text_area.text
        return ""

    @text.setter
    def text(self, value: str) -> None:
        if self._text_area:
            self._text_area.text = value
            self._update_button_state()

    @property
    def is_generating(self) -> bool:
        return self._is_generating

    @is_generating.setter
    def is_generating(self, value: bool) -> None:
        self._is_generating = value
        self._update_button_state()
        try:
            terminal_view = self.query_one("#terminal-view", TerminalView)
            button_label = self._send_button.label if self._send_button else "None"
            terminal_view.write(f"[DEBUG] ChatInput.is_generating={value}, button.label={button_label}\n")
        except Exception as e:
            try:
                terminal_view = self.query_one("#terminal-view", TerminalView)
                terminal_view.write(f"[DEBUG] ChatInput setter error: {e}\n")
            except Exception:
                pass

    def _update_button_state(self) -> None:
        if not self._send_button:
            return

        if self._is_generating:
            self._send_button.label = " 终止"
            self._send_button.variant = "error"
            self._send_button.disabled = False
            self._send_button.remove_class("stop-mode")
            self._send_button.add_class("stop-mode")
        elif self.text.strip():
            self._send_button.label = "➤ 发送"
            self._send_button.variant = "primary"
            self._send_button.disabled = False
            self._send_button.remove_class("stop-mode")
        else:
            self._send_button.label = "发送"
            self._send_button.variant = "primary"
            self._send_button.disabled = True
            self._send_button.remove_class("stop-mode")

    def focus(self) -> None:
        if self._text_area:
            self._text_area.focus()

    @on(ChatTextArea.Changed)
    def on_text_changed(self, event: ChatTextArea.Changed) -> None:
        self._update_button_state()
        self._maybe_open_file_picker(event.text_area.text)

    def _maybe_open_file_picker(self, text: str) -> None:
        """Pop up the fuzzy file picker when the user just typed `@`."""
        if not text or text[-1] != "@":
            return
        # Avoid retriggering while the picker is already open.
        if getattr(self, "_picker_open", False):
            return
        # Local import keeps Textual import graph small at module load.
        from mini_opencode.cli.screens import FuzzyFilePicker

        self._picker_open = True
        self.app.push_screen(FuzzyFilePicker(), self._on_file_picked)

    def _on_file_picked(self, path: str | None) -> None:
        self._picker_open = False
        if not self._text_area:
            self.focus()
            return
        if not path:
            self.focus()
            return
        # Replace the trailing `@` with `@<path> ` at cursor.
        current = self._text_area.text
        if current.endswith("@"):
            self._text_area.text = current[:-1] + f"@{path} "
        else:
            self._text_area.insert(f"@{path} ")
        self._update_button_state()
        self.focus()

    @on(ChatTextArea.EnterPressed)
    def on_enter_pressed(self, event: ChatTextArea.EnterPressed) -> None:
        if self.suggestions_active:
            self.post_message(self.SelectSuggestion())
        else:
            self.action_submit()

    @on(ChatTextArea.ShiftEnterPressed)
    def on_shift_enter_pressed(self, event: ChatTextArea.ShiftEnterPressed) -> None:
        self.action_newline()

    def action_submit(self) -> None:
        if self.text.strip() and not self._is_generating:
            # Parse image paths from input
            cleaned_text, image_paths = parse_image_paths(self.text)
            self.post_message(self.Submitted(cleaned_text or self.text, image_paths))
            self.text = ""

    def action_newline(self) -> None:
        if self._text_area:
            self._text_area.insert("\n")

    @on(Button.Pressed)
    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "send-button":
            try:
                terminal_view = self.query_one("#terminal-view", TerminalView)
                terminal_view.write(f"[DEBUG] Button pressed. _is_generating={self._is_generating}\n")
            except Exception:
                pass
            
            if self._is_generating:
                try:
                    terminal_view = self.query_one("#terminal-view", TerminalView)
                    terminal_view.write("[DEBUG] Posting StopRequested message\n")
                except Exception:
                    pass
                self.post_message(self.StopRequested())
            else:
                self.action_submit()
