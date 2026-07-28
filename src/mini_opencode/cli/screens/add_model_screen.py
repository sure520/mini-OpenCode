"""Modal form to add a new model profile.

Returns a profile dict on save, or ``None`` on cancel. Keeps validation
lightweight (required fields + numeric coercion) since the config layer
performs its own structural validation before persisting.
"""

from __future__ import annotations

from typing import Any

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Select, Static


# Presets for the four supported provider types. Selecting one populates
# the api_base field so the user only needs to type name + api_key.
_TYPE_PRESETS: dict[str, dict[str, str]] = {
    "deepseek": {
        "api_base": "https://api.deepseek.com",
        "model": "deepseek-chat",
    },
    "kimi": {
        "api_base": "https://api.moonshot.cn/v1",
        "model": "kimi-k2.5",
    },
    "doubao": {
        "api_base": "https://ark.cn-beijing.volces.com/api/v3",
        "model": "doubao-seed-1-8-251228",
    },
    "openai": {
        "api_base": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen3.5-plus",
    },
}


class AddModelScreen(ModalScreen[dict[str, Any] | None]):
    """Form for adding a new chat model profile."""

    BINDINGS = [
        Binding("escape", "dismiss_screen", "Cancel", priority=True),
    ]

    DEFAULT_CSS = """
    AddModelScreen {
        align: center middle;
    }

    AddModelScreen > #add-model-box {
        width: 70;
        height: auto;
        max-height: 90%;
        border: thick $primary;
        background: $panel;
        padding: 1 2;
    }

    AddModelScreen .field-label {
        padding: 1 0 0 0;
        color: $text-muted;
    }

    AddModelScreen Input,
    AddModelScreen Select {
        width: 100%;
    }

    AddModelScreen #add-model-buttons {
        padding-top: 1;
        height: auto;
        align-horizontal: right;
    }

    AddModelScreen #add-model-buttons Button {
        margin-left: 2;
    }

    AddModelScreen #add-model-error {
        color: $error;
        padding-top: 1;
    }
    """

    def compose(self) -> ComposeResult:
        with Vertical(id="add-model-box"):
            yield Static("Add Chat Model", id="add-model-title")

            yield Label("Name (display only)", classes="field-label")
            yield Input(placeholder="e.g. DeepSeek Chat", id="input-name")

            yield Label("Type", classes="field-label")
            yield Select(
                [(t, t) for t in _TYPE_PRESETS],
                value="deepseek",
                id="select-type",
                allow_blank=False,
            )

            yield Label("Model", classes="field-label")
            yield Input(placeholder="deepseek-chat", id="input-model")

            yield Label("API Base URL", classes="field-label")
            yield Input(placeholder="https://api.deepseek.com", id="input-api-base")

            yield Label(
                "API Key (prefix with $ for env var, e.g. $DEEPSEEK_API_KEY)",
                classes="field-label",
            )
            yield Input(placeholder="$DEEPSEEK_API_KEY", id="input-api-key")

            yield Label("Temperature (optional)", classes="field-label")
            yield Input(placeholder="0.1", id="input-temperature")

            yield Label("Max Tokens (optional)", classes="field-label")
            yield Input(placeholder="8192", id="input-max-tokens")

            yield Label(
                "Context Window (optional, e.g. 200000 / 1000000)",
                classes="field-label",
            )
            yield Input(placeholder="auto-detect", id="input-context-window")

            yield Static("", id="add-model-error")

            with Horizontal(id="add-model-buttons"):
                yield Button("Cancel", id="btn-cancel", variant="default")
                yield Button("Save", id="btn-save", variant="primary")

    def on_mount(self) -> None:
        self._apply_preset("deepseek")
        self.query_one("#input-name", Input).focus()

    @on(Select.Changed, "#select-type")
    def _on_type_change(self, event: Select.Changed) -> None:
        if isinstance(event.value, str):
            self._apply_preset(event.value)

    def _apply_preset(self, type_name: str) -> None:
        preset = _TYPE_PRESETS.get(type_name)
        if not preset:
            return
        api_base_input = self.query_one("#input-api-base", Input)
        model_input = self.query_one("#input-model", Input)
        # Only fill if empty; don't overwrite user edits.
        if not api_base_input.value:
            api_base_input.value = preset["api_base"]
        if not model_input.value:
            model_input.value = preset["model"]

    @on(Button.Pressed, "#btn-cancel")
    def _on_cancel(self) -> None:
        self.dismiss(None)

    @on(Button.Pressed, "#btn-save")
    def _on_save(self) -> None:
        profile = self._collect()
        if profile is None:
            return
        self.dismiss(profile)

    def action_dismiss_screen(self) -> None:
        self.dismiss(None)

    def _collect(self) -> dict[str, Any] | None:
        def val(widget_id: str) -> str:
            return self.query_one(widget_id, Input).value.strip()

        name = val("#input-name")
        model = val("#input-model")
        api_base = val("#input-api-base")
        api_key = val("#input-api-key")
        temperature_raw = val("#input-temperature")
        max_tokens_raw = val("#input-max-tokens")
        context_window_raw = val("#input-context-window")
        type_value = self.query_one("#select-type", Select).value

        errors: list[str] = []
        if not name:
            errors.append("name")
        if not model:
            errors.append("model")
        if not api_key:
            errors.append("api_key")
        if not isinstance(type_value, str):
            errors.append("type")

        if errors:
            self._set_error(f"Required fields missing: {', '.join(errors)}")
            return None

        profile: dict[str, Any] = {
            "name": name,
            "type": type_value,
            "model": model,
            "api_key": api_key,
        }
        if api_base:
            profile["api_base"] = api_base

        if temperature_raw:
            try:
                profile["temperature"] = float(temperature_raw)
            except ValueError:
                self._set_error(f"Invalid temperature: {temperature_raw!r}")
                return None

        if max_tokens_raw:
            try:
                profile["max_tokens"] = int(max_tokens_raw)
            except ValueError:
                self._set_error(f"Invalid max_tokens: {max_tokens_raw!r}")
                return None

        if context_window_raw:
            try:
                profile["context_window"] = int(context_window_raw)
            except ValueError:
                self._set_error(f"Invalid context_window: {context_window_raw!r}")
                return None

        return profile

    def _set_error(self, message: str) -> None:
        self.query_one("#add-model-error", Static).update(message)
