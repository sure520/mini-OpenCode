"""Toad-style settings screen.

Right-side slide-out panel (50% width) with search and grouped settings.
Agent mode and model selection are at the top.  Each setting has a
title, help text, and input widget.  Changes are applied immediately.
"""

from __future__ import annotations

from typing import Any

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalGroup, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import (
    Button,
    Checkbox,
    Collapsible,
    DataTable,
    Footer,
    Input,
    Label,
    RadioButton,
    RadioSet,
    Select,
    Static,
)

from mini_opencode.config import (
    add_model_profile,
    get_agent_mode,
    get_config_path,
    get_config_section,
    list_model_profiles,
    remove_model_profile,
)

from .add_model_screen import AddModelScreen


class SettingsScreen(ModalScreen[None]):
    """Toad-style settings panel."""

    BINDINGS = [
        Binding("escape", "dismiss_settings", "Close", priority=True),
        Binding("ctrl+s", "focus_search", "Search"),
    ]

    DEFAULT_CSS = """
    SettingsScreen {
        overflow: hidden;
        background: $background 60%;
        align-horizontal: right;
    }

    SettingsScreen #contents {
        width: 50%;
        padding: 0 1;
        background: $panel;
        height: 100%;
    }

    SettingsScreen #settings-container {
        layout: stream;
        overflow-y: auto;
        height: 1fr;
    }

    SettingsScreen .search-container {
        dock: top;
        padding: 1 0;
    }

    SettingsScreen .setting-object {
        border: tall $secondary-muted;
        padding: 0 1;
        margin-bottom: 1;
    }

    SettingsScreen .setting-object .heading .title {
        color: $primary;
        text-style: bold;
    }

    SettingsScreen .title {
        margin: 0;
        padding: 0 0 0 1;
        text-style: bold;
    }

    SettingsScreen .help {
        color: $text-muted;
        padding: 0 0 0 1;
    }

    SettingsScreen Input,
    SettingsScreen Select SelectCurrent,
    SettingsScreen Checkbox {
        border: tall black 20%;
        margin: 1 0;
    }

    SettingsScreen Input:focus,
    SettingsScreen Select:focus > SelectCurrent {
        border: tall $primary;
    }

    SettingsScreen .input {
        margin: 1 0;
    }

    SettingsScreen #mode-radio {
        height: auto;
        border: tall $primary-darken-2;
        padding: 0 1;
    }

    SettingsScreen #models-table {
        height: 10;
        border: tall $primary-darken-2;
    }

    SettingsScreen #settings-buttons {
        height: auto;
        align-horizontal: right;
        padding-top: 1;
    }

    SettingsScreen #settings-buttons Button {
        margin-left: 2;
    }

    SettingsScreen #settings-status {
        color: $success;
        padding-top: 1;
    }
    """

    def compose(self) -> ComposeResult:
        with Vertical(id="contents"):
            with VerticalGroup(classes="search-container"):
                yield Input(
                    id="search",
                    placeholder="Search settings...",
                )
            with VerticalScroll(
                id="settings-container",
                can_focus=False,
            ):
                # --- Agent Mode ---
                with Collapsible(title="Agent Mode", id="mode-section"):
                    yield Static(
                        "Choose how the coding agent plans and executes tasks.",
                        classes="help",
                    )
                    current_mode = get_agent_mode()
                    with RadioSet(id="mode-radio"):
                        yield RadioButton(
                            "single  -- Fast single-agent loop (default)",
                            value=current_mode == "single",
                            id="mode-single",
                        )
                        yield RadioButton(
                            "workflow  -- Plan / Code / Test / Fix DAG",
                            value=current_mode == "workflow",
                            id="mode-workflow",
                        )
                        yield RadioButton(
                            "subagents -- Supervisor orchestrates specialist subagents",
                            value=current_mode == "subagents",
                            id="mode-subagents",
                        )

                # --- Chat Models ---
                with Collapsible(title="Chat Models", id="models-section"):
                    yield Static(
                        "Select a profile and press Enter (or click Activate) to switch at runtime.",
                        classes="help",
                    )
                    yield DataTable(
                        id="models-table",
                        cursor_type="row",
                        zebra_stripes=True,
                    )
                    with Vertical(id="settings-buttons"):
                        yield Button("Add Model", id="btn-add", variant="primary")
                        yield Button("Delete", id="btn-delete", variant="warning")
                        yield Button("Activate", id="btn-activate", variant="success")
                    yield Label("", id="settings-status")

                # --- Config Info ---
                with Collapsible(title="Config", id="config-section"):
                    yield Static(
                        f"Config file: {get_config_path()}",
                        classes="help",
                    )
                    workflow_enabled = get_config_section(["workflow", "enabled"])
                    max_iter = get_config_section(["workflow", "max_fix_iterations"])
                    yield Static(
                        f"Workflow enabled: {workflow_enabled} | "
                        f"Max fix iterations: {max_iter}",
                        classes="help",
                    )

        yield Footer()

    def on_mount(self) -> None:
        self.title = "Settings"
        self._refresh_models()

    # ------------------------------------------------------------------
    # Model table helpers
    # ------------------------------------------------------------------

    def _refresh_models(self) -> None:
        table = self.query_one("#models-table", DataTable)
        table.clear(columns=True)
        table.add_columns("Name", "Type", "Model", "API Base")

        active = get_config_section(["models", "chat_model"]) or {}
        active_model = active.get("model")

        profiles = list_model_profiles()
        if not profiles:
            table.add_row("(no profiles)", "", "", "")
            return

        for p in profiles:
            name = p.get("name", "?")
            model = p.get("model", "")
            marker = " <" if model and model == active_model else ""
            table.add_row(
                f"{name}{marker}",
                p.get("type", ""),
                model,
                p.get("api_base", ""),
                key=name,
            )

    def _selected_profile_name(self) -> str | None:
        table = self.query_one("#models-table", DataTable)
        if table.row_count == 0 or table.cursor_row is None:
            return None
        try:
            row_data = table.get_row_at(table.cursor_row)
        except Exception:
            return None
        if not row_data:
            return None
        name_cell = str(row_data[0])
        return name_cell.split(" <", 1)[0].strip() or None

    def _set_status(self, message: str, error: bool = False) -> None:
        label = self.query_one("#settings-status", Label)
        label.update(message)
        label.styles.color = "red" if error else "lightgreen"

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    @on(RadioSet.Changed, "#mode-radio")
    def _on_mode_changed(self, event: RadioSet.Changed) -> None:
        if event.pressed is None:
            return
        btn_id = event.pressed.id or ""
        new_mode = btn_id.removeprefix("mode-")
        controller = getattr(self.app, "agent_controller", None)
        if controller is None:
            self._set_status("Agent controller not available.", error=True)
            return
        result = controller.switch_agent_mode(new_mode)
        if result == new_mode:
            self._set_status(f"Agent mode switched to: {new_mode}")
        else:
            self._set_status(result, error=True)

    @on(Button.Pressed, "#btn-add")
    def _on_add(self) -> None:
        """Open AddModelScreen inside a worker so push_screen_wait is valid."""
        self.app.run_worker(self._do_add, exclusive=False, name="add-model")

    async def _do_add(self) -> None:
        profile = await self.app.push_screen_wait(AddModelScreen())
        if not profile:
            return
        try:
            add_model_profile(profile)
        except Exception as e:
            self._set_status(f"Failed to add model: {e}", error=True)
            return
        self._set_status(f"Added model profile: {profile['name']}")
        self._refresh_models()

    @on(Button.Pressed, "#btn-delete")
    def _on_delete(self) -> None:
        name = self._selected_profile_name()
        if not name:
            self._set_status("No profile selected.", error=True)
            return
        try:
            remove_model_profile(name)
        except Exception as e:
            self._set_status(f"Failed to delete: {e}", error=True)
            return
        self._set_status(f"Deleted profile: {name}")
        self._refresh_models()

    @on(Button.Pressed, "#btn-activate")
    def _on_activate(self) -> None:
        name = self._selected_profile_name()
        if not name:
            self._set_status("No profile selected.", error=True)
            return
        controller = getattr(self.app, "agent_controller", None)
        if controller is None:
            self._set_status("Agent controller not available.", error=True)
            return
        result = controller.switch_chat_model(name)
        if result == name:
            self._set_status(f"Active chat model: {name}")
            self._refresh_models()
        else:
            self._set_status(result, error=True)

    @on(DataTable.RowSelected, "#models-table")
    def _on_row_selected(self, event: DataTable.RowSelected) -> None:
        self._on_activate()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def action_dismiss_settings(self) -> None:
        self.dismiss(None)

    def action_focus_search(self) -> None:
        self.query_one("#search", Input).focus()
