"""Pilot interaction tests for SettingsScreen and AddModelScreen.

Config accessors are patched at the settings_screen module level so the real
config.yaml is never touched; agent controller interactions use lightweight
stubs recording the calls.
"""

from __future__ import annotations

from typing import Any

import pytest
from textual.app import App, ComposeResult
from textual.widgets import Button, DataTable, Input, Label, RadioButton, Static

from mini_opencode.cli.screens.add_model_screen import AddModelScreen
from mini_opencode.cli.screens.settings_screen import SettingsScreen


class _HostApp(App[None]):
    def compose(self) -> ComposeResult:
        yield Static("host")


async def _settle(pilot, rounds: int = 8) -> None:
    for _ in range(rounds):
        await pilot.pause()


class _Controller:
    def __init__(self) -> None:
        self.mode_calls: list[str] = []
        self.model_calls: list[str] = []
        self.mode_result: str | None = None
        self.model_result: str | None = None

    def switch_agent_mode(self, mode: str) -> str:
        self.mode_calls.append(mode)
        return self.mode_result if self.mode_result is not None else mode

    def switch_chat_model(self, name: str) -> str:
        self.model_calls.append(name)
        return self.model_result if self.model_result is not None else name


@pytest.fixture
def patched_config(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    import mini_opencode.cli.screens.settings_screen as ss

    state: dict[str, Any] = {
        "profiles": [
            {"name": "deepseek", "type": "deepseek", "model": "deepseek-chat", "api_base": "https://api.deepseek.com"},
            {"name": "qwen", "type": "openai", "model": "qwen3.5-plus", "api_base": "https://dashscope.aliyuncs.com"},
        ],
        "active_model": "deepseek-chat",
        "removed": [],
        "added": [],
    }

    def get_config_section(path: list[str]) -> Any:
        if path == ["models", "chat_model"]:
            return {"model": state["active_model"]}
        return None

    monkeypatch.setattr(ss, "get_agent_mode", lambda: "single")
    monkeypatch.setattr(ss, "get_config_path", lambda: "/tmp/config.yaml")
    monkeypatch.setattr(ss, "get_config_section", get_config_section)
    monkeypatch.setattr(ss, "list_model_profiles", lambda: state["profiles"])
    monkeypatch.setattr(ss, "remove_model_profile", lambda name: state["removed"].append(name))
    monkeypatch.setattr(ss, "add_model_profile", lambda p: state["added"].append(p))
    return state


class TestSettingsScreen:
    async def test_models_table_with_active_marker(self, patched_config: dict) -> None:
        async with _HostApp().run_test() as pilot:
            pilot.app.push_screen(SettingsScreen())
            await _settle(pilot)
            table = pilot.app.screen.query_one("#models-table", DataTable)
            assert table.row_count == 2
            first = table.get_row_at(0)
            assert "deepseek <" in str(first[0])

    async def test_no_profiles_placeholder(self, patched_config: dict) -> None:
        patched_config["profiles"] = []
        async with _HostApp().run_test() as pilot:
            pilot.app.push_screen(SettingsScreen())
            await _settle(pilot)
            table = pilot.app.screen.query_one("#models-table", DataTable)
            assert "(no profiles)" in str(table.get_row_at(0)[0])

    async def test_mode_switch_calls_controller(self, patched_config: dict) -> None:
        controller = _Controller()
        async with _HostApp().run_test() as pilot:
            pilot.app.agent_controller = controller
            pilot.app.push_screen(SettingsScreen())
            await _settle(pilot)
            pilot.app.screen.query_one("#mode-subagents", RadioButton).toggle()
            await _settle(pilot)
            assert controller.mode_calls == ["subagents"]
            status = pilot.app.screen.query_one("#settings-status", Label)
            assert "subagents" in str(status.render())

    async def test_mode_switch_without_controller_errors(self, patched_config: dict) -> None:
        async with _HostApp().run_test() as pilot:
            pilot.app.push_screen(SettingsScreen())
            await _settle(pilot)
            pilot.app.screen.query_one("#mode-workflow", RadioButton).toggle()
            await _settle(pilot)
            status = pilot.app.screen.query_one("#settings-status", Label)
            assert "not available" in str(status.render())

    async def test_activate_success(self, patched_config: dict) -> None:
        controller = _Controller()
        async with _HostApp().run_test() as pilot:
            pilot.app.agent_controller = controller
            pilot.app.push_screen(SettingsScreen())
            await _settle(pilot)
            pilot.app.screen.query_one("#btn-activate", Button).press()
            await _settle(pilot)
            assert controller.model_calls == ["deepseek"]
            status = pilot.app.screen.query_one("#settings-status", Label)
            assert "Active chat model: deepseek" in str(status.render())

    async def test_activate_failure_shows_error(self, patched_config: dict) -> None:
        controller = _Controller()
        controller.model_result = "profile not found"
        async with _HostApp().run_test() as pilot:
            pilot.app.agent_controller = controller
            pilot.app.push_screen(SettingsScreen())
            await _settle(pilot)
            pilot.app.screen.query_one("#btn-activate", Button).press()
            await _settle(pilot)
            status = pilot.app.screen.query_one("#settings-status", Label)
            assert "profile not found" in str(status.render())

    async def test_delete_selected_profile(self, patched_config: dict) -> None:
        async with _HostApp().run_test() as pilot:
            pilot.app.push_screen(SettingsScreen())
            await _settle(pilot)
            pilot.app.screen.query_one("#btn-delete", Button).press()
            await _settle(pilot)
            assert patched_config["removed"] == ["deepseek"]

    async def test_escape_dismisses(self, patched_config: dict) -> None:
        async with _HostApp().run_test() as pilot:
            results: list = []
            pilot.app.push_screen(SettingsScreen(), callback=results.append)
            await _settle(pilot)
            await pilot.press("escape")
            await pilot.pause()
            assert results == [None]

    async def test_ctrl_s_focuses_search(self, patched_config: dict) -> None:
        async with _HostApp().run_test() as pilot:
            pilot.app.push_screen(SettingsScreen())
            await _settle(pilot)
            await pilot.press("ctrl+s")
            await pilot.pause()
            assert pilot.app.focused is pilot.app.screen.query_one("#search", Input)


def _fill(screen: AddModelScreen, widget_id: str, value: str) -> None:
    screen.query_one(widget_id, Input).value = value


class TestAddModelScreen:
    async def test_preset_applied_on_mount(self) -> None:
        async with _HostApp().run_test() as pilot:
            pilot.app.push_screen(AddModelScreen())
            await _settle(pilot)
            screen = pilot.app.screen
            assert screen.query_one("#input-api-base", Input).value == "https://api.deepseek.com"
            assert screen.query_one("#input-model", Input).value == "deepseek-chat"

    async def test_preset_does_not_overwrite_user_input(self) -> None:
        async with _HostApp().run_test() as pilot:
            pilot.app.push_screen(AddModelScreen())
            await _settle(pilot)
            screen = pilot.app.screen
            _fill(screen, "#input-api-base", "https://my.own")
            screen._apply_preset("kimi")
            assert screen.query_one("#input-api-base", Input).value == "https://my.own"

    async def test_save_missing_fields_shows_error(self) -> None:
        async with _HostApp().run_test() as pilot:
            results: list = []
            pilot.app.push_screen(AddModelScreen(), callback=results.append)
            await _settle(pilot)
            pilot.app.screen.query_one("#btn-save", Button).press()
            await _settle(pilot)
            error = pilot.app.screen.query_one("#add-model-error", Static)
            assert "Required fields missing" in str(error.render())
            assert results == []  # not dismissed

    async def test_save_valid_profile(self) -> None:
        async with _HostApp().run_test() as pilot:
            results: list = []
            pilot.app.push_screen(AddModelScreen(), callback=results.append)
            await _settle(pilot)
            screen = pilot.app.screen
            _fill(screen, "#input-name", "My DS")
            _fill(screen, "#input-api-key", "$DS_KEY")
            _fill(screen, "#input-temperature", "0.2")
            _fill(screen, "#input-max-tokens", "4096")
            screen.query_one("#btn-save", Button).press()
            await _settle(pilot)
            assert len(results) == 1
            profile = results[0]
            assert profile["name"] == "My DS"
            assert profile["type"] == "deepseek"
            assert profile["temperature"] == pytest.approx(0.2)
            assert profile["max_tokens"] == 4096
            assert profile["api_base"] == "https://api.deepseek.com"

    async def test_invalid_temperature_rejected(self) -> None:
        async with _HostApp().run_test() as pilot:
            results: list = []
            pilot.app.push_screen(AddModelScreen(), callback=results.append)
            await _settle(pilot)
            screen = pilot.app.screen
            _fill(screen, "#input-name", "X")
            _fill(screen, "#input-api-key", "$K")
            _fill(screen, "#input-temperature", "hot")
            screen.query_one("#btn-save", Button).press()
            await _settle(pilot)
            error = screen.query_one("#add-model-error", Static)
            assert "Invalid temperature" in str(error.render())
            assert results == []

    async def test_invalid_context_window_rejected(self) -> None:
        async with _HostApp().run_test() as pilot:
            pilot.app.push_screen(AddModelScreen())
            await _settle(pilot)
            screen = pilot.app.screen
            _fill(screen, "#input-name", "X")
            _fill(screen, "#input-api-key", "$K")
            _fill(screen, "#input-context-window", "big")
            screen.query_one("#btn-save", Button).press()
            await _settle(pilot)
            error = screen.query_one("#add-model-error", Static)
            assert "Invalid context_window" in str(error.render())

    async def test_cancel_returns_none(self) -> None:
        async with _HostApp().run_test() as pilot:
            results: list = []
            pilot.app.push_screen(AddModelScreen(), callback=results.append)
            await _settle(pilot)
            pilot.app.screen.query_one("#btn-cancel", Button).press()
            await _settle(pilot)
            assert results == [None]

    async def test_escape_cancels(self) -> None:
        async with _HostApp().run_test() as pilot:
            results: list = []
            pilot.app.push_screen(AddModelScreen(), callback=results.append)
            await _settle(pilot)
            await pilot.press("escape")
            await pilot.pause()
            assert results == [None]
