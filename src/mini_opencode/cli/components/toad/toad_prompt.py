"""Toad-style prompt input widget.

Reuses ChatTextArea (proven to work with text input) instead of a
custom TextArea subclass.  Enter sends, Shift+Enter inserts a newline.

When the user types ``/`` the ``SlashCommandMenu`` appears above the
input, allowing quick discovery and completion of slash commands.
"""

from __future__ import annotations


from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Button

from mini_opencode.cli.components.chat.chat_input import ChatTextArea, parse_image_paths

from .slash_command_menu import SlashCommandMenu


class ToadPrompt(Vertical):
    """Bottom-anchored prompt input with send/stop button.

    Messages:
    - Submitted(text, image_paths) – user sent a prompt
    - StopRequested() – user clicked stop
    """

    DEFAULT_CSS = """
    ToadPrompt {
        dock: bottom;
        padding: 0 0 0 0;
        height: auto;
    }

    ToadPrompt #prompt-container {
        border: tall $primary 30%;
        background: $boost;
        padding: 0 1;
        height: 3;
    }

    ToadPrompt #prompt-container:focus-within {
        border: tall $primary;
    }

    ToadPrompt ChatTextArea {
        width: 1fr;
        height: 100%;
        background: transparent;
        border: none;
        padding: 0;
    }

    ToadPrompt ChatTextArea:focus {
        border: none;
        background: transparent;
    }

    ToadPrompt #send-button {
        width: auto;
        min-width: 10;
        height: 100%;
        background: $primary;
        color: $text;
        border: none;
        margin-left: 1;
    }

    ToadPrompt #send-button:hover {
        background: $accent;
    }

    ToadPrompt #send-button:disabled {
        background: $surface;
        color: $text-muted;
    }

    ToadPrompt #send-button.stop-mode {
        background: $error;
        color: $text;
    }

    ToadPrompt #send-button.stop-mode:hover {
        background: darkred;
    }

    ToadPrompt SlashCommandMenu {
        margin: 0 0 0 0;
    }
    """

    class Submitted(Message):
        def __init__(self, text: str, image_paths: list[str] | None = None) -> None:
            self.text = text
            self.image_paths = image_paths or []
            super().__init__()

    class StopRequested(Message):
        pass

    _is_generating: bool = False

    @property
    def is_generating(self) -> bool:
        return self._is_generating

    @is_generating.setter
    def is_generating(self, value: bool) -> None:
        self._is_generating = value
        self._update_button_state()

    def compose(self) -> ComposeResult:
        yield SlashCommandMenu(id="slash-menu")
        with Horizontal(id="prompt-container"):
            yield ChatTextArea(
                id="prompt-textarea",
                placeholder="输入消息 (Enter 发送, Shift+Enter 换行)",
                show_line_numbers=False,
                soft_wrap=True,
            )
            yield Button("发送", id="send-button", variant="primary")

    def on_mount(self) -> None:
        self._text_area = self.query_one("#prompt-textarea", ChatTextArea)
        self._send_button = self.query_one("#send-button", Button)
        self._update_button_state()

    @property
    def text(self) -> str:
        try:
            return self._text_area.text
        except Exception:
            return ""

    @text.setter
    def text(self, value: str) -> None:
        try:
            self._text_area.text = value
            self._update_button_state()
        except Exception:
            pass

    def focus(self) -> None:
        try:
            self._text_area.focus()
        except Exception:
            pass

    def set_hitl_mode(self, active: bool) -> None:
        """Enable or disable HITL (human-in-the-loop) question mode.

        When active, the prompt input is disabled so the user
        interacts with the QuestionCard instead of the chat input.
        When deactivated, the prompt is re-enabled and focused.

        Args:
            active: True to enter HITL mode, False to leave it.
        """
        try:
            self._text_area.disabled = active
            self._send_button.disabled = active
            if not active:
                # Restore prompt focus after HITL interaction
                self._text_area.focus()
        except Exception:
            pass

    def _update_button_state(self) -> None:
        try:
            btn = self._send_button
        except Exception:
            return

        if self._is_generating:
            btn.label = "终止"
            btn.variant = "error"
            btn.disabled = False
            btn.remove_class("stop-mode")
            btn.add_class("stop-mode")
        elif self.text.strip():
            btn.label = "发送"
            btn.variant = "primary"
            btn.disabled = False
            btn.remove_class("stop-mode")
        else:
            btn.label = "发送"
            btn.variant = "primary"
            btn.disabled = True
            btn.remove_class("stop-mode")

    @on(ChatTextArea.Changed)
    def _on_text_changed(self, event: ChatTextArea.Changed) -> None:
        self._update_button_state()
        self._maybe_open_file_picker(event.text_area.text)
        self._update_slash_menu(event.text_area.text)

    # ------------------------------------------------------------------
    # Slash command menu
    # ------------------------------------------------------------------

    def _update_slash_menu(self, text: str) -> None:
        """Show or hide the slash command menu based on the current input."""
        try:
            menu = self.query_one("#slash-menu", SlashCommandMenu)
        except Exception:
            return

        if text.startswith("/") and " " not in text:
            query = text.lower()
            cmd_ctrl = getattr(self.app, "command_controller", None)
            if cmd_ctrl is None:
                return
            matches = [
                (cmd, cmd_ctrl.COMMAND_DESCRIPTIONS.get(cmd, ""))
                for cmd in cmd_ctrl.SLASH_COMMANDS
                if cmd.startswith(query)
            ]
            if matches:
                menu.show_commands(matches)
                self._text_area.slash_menu_active = True
            else:
                menu.hide()
                self._text_area.slash_menu_active = False
        else:
            if menu.is_visible:
                menu.hide()
                self._text_area.slash_menu_active = False

    @on(ChatTextArea.SlashMenuAction)
    def _on_slash_menu_action(self, event: ChatTextArea.SlashMenuAction) -> None:
        """Handle navigation actions from the slash command menu."""
        event.stop()
        try:
            menu = self.query_one("#slash-menu", SlashCommandMenu)
        except Exception:
            return

        if event.action == "complete":
            cmd = menu.selected_command
            if cmd:
                self._text_area.text = cmd + " "
                self._text_area.move_cursor(self._text_area.document.end)
            menu.hide()
            self._text_area.slash_menu_active = False
        elif event.action == "up":
            menu.move_selection(-1)
        elif event.action == "down":
            menu.move_selection(1)
        elif event.action == "dismiss":
            menu.hide()
            self._text_area.slash_menu_active = False

    @on(ChatTextArea.EnterPressed)
    def _on_enter(self, event: ChatTextArea.EnterPressed) -> None:
        event.stop()
        # If slash menu is visible, complete the command instead of submitting.
        if self._text_area.slash_menu_active:
            try:
                menu = self.query_one("#slash-menu", SlashCommandMenu)
                cmd = menu.selected_command
                if cmd:
                    self._text_area.text = cmd + " "
                    self._text_area.move_cursor(self._text_area.document.end)
                menu.hide()
                self._text_area.slash_menu_active = False
            except Exception:
                pass
            return
        if self._is_generating:
            return
        self.action_submit()

    @on(ChatTextArea.ShiftEnterPressed)
    def _on_shift_enter(self, event: ChatTextArea.ShiftEnterPressed) -> None:
        event.stop()
        try:
            self._text_area.insert("\n")
        except Exception:
            pass

    @on(Button.Pressed, "#send-button")
    def _on_button(self, event: Button.Pressed) -> None:
        if self._is_generating:
            self.post_message(self.StopRequested())
        else:
            self.action_submit()

    def action_submit(self) -> None:
        text = self.text.strip()
        if not text or self._is_generating:
            return
        cleaned, image_paths = parse_image_paths(text)
        self.post_message(self.Submitted(cleaned or text, image_paths))
        self.text = ""

    def _maybe_open_file_picker(self, text: str) -> None:
        """Pop up the fuzzy file picker when the user just typed `@`."""
        if not text or text[-1] != "@":
            return
        if getattr(self, "_picker_open", False):
            return

        from mini_opencode.cli.screens import FuzzyFilePicker

        self._picker_open = True
        self.app.push_screen(FuzzyFilePicker(), self._on_file_picked)

    def _on_file_picked(self, path: str | None) -> None:
        self._picker_open = False
        if not path:
            self.focus()
            return
        current = self._text_area.text
        if current.endswith("@"):
            self._text_area.text = current[:-1] + f"@{path} "
        else:
            self._text_area.insert(f"@{path} ")
        self._update_button_state()
        self.focus()
