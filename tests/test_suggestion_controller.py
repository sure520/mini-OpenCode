"""Tests for SuggestionController — slash-command matching and menu delegation."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from mini_opencode.cli.controllers.suggestion_controller import SuggestionController


@pytest.fixture
def setup() -> tuple[SuggestionController, MagicMock, MagicMock]:
    app = MagicMock()
    cmd = MagicMock()
    cmd.SLASH_COMMANDS = ["/clear", "/new", "/mcp-reload", "/mcp-status", "/model"]
    cmd.COMMAND_DESCRIPTIONS = {
        "/clear": "Clear session",
        "/new": "New session",
        "/mcp-reload": "Reload MCP",
        "/mcp-status": "MCP status",
        "/model": "Switch model",
    }
    ctrl = SuggestionController(app, cmd)
    return ctrl, app, cmd


class TestGetMatchingCommands:
    def test_prefix_match(self, setup) -> None:
        ctrl, _, _ = setup
        results = ctrl.get_matching_commands("/mcp")
        cmds = [c for c, _ in results]
        assert "/mcp-reload" in cmds
        assert "/mcp-status" in cmds
        assert "/clear" not in cmds

    def test_includes_descriptions(self, setup) -> None:
        ctrl, _, _ = setup
        results = ctrl.get_matching_commands("/clear")
        assert results == [("/clear", "Clear session")]

    def test_no_slash_returns_empty(self, setup) -> None:
        ctrl, _, _ = setup
        assert ctrl.get_matching_commands("clear") == []

    def test_space_returns_empty(self, setup) -> None:
        ctrl, _, _ = setup
        assert ctrl.get_matching_commands("/clear now") == []

    def test_all_match_bare_slash(self, setup) -> None:
        ctrl, _, cmd = setup
        results = ctrl.get_matching_commands("/")
        assert len(results) == len(cmd.SLASH_COMMANDS)

    def test_no_match(self, setup) -> None:
        ctrl, _, _ = setup
        assert ctrl.get_matching_commands("/zzz") == []


class TestNavigateSelect:
    def test_navigate_visible_menu(self, setup) -> None:
        ctrl, app, _ = setup
        menu = MagicMock()
        menu.is_visible = True
        app.query_one.return_value = menu
        ctrl.navigate_suggestions(1)
        menu.move_selection.assert_called_once_with(1)

    def test_navigate_hidden_menu_noop(self, setup) -> None:
        ctrl, app, _ = setup
        menu = MagicMock()
        menu.is_visible = False
        app.query_one.return_value = menu
        ctrl.navigate_suggestions(1)
        menu.move_selection.assert_not_called()

    def test_navigate_missing_menu_swallowed(self, setup) -> None:
        ctrl, app, _ = setup
        app.query_one.side_effect = Exception("no menu")
        ctrl.navigate_suggestions(1)  # must not raise

    def test_select_returns_command(self, setup) -> None:
        ctrl, app, _ = setup
        menu = MagicMock()
        menu.is_visible = True
        menu.selected_command = "/clear"
        app.query_one.return_value = menu
        assert ctrl.select_suggestion() == "/clear"
        menu.hide.assert_called_once()

    def test_select_hidden_returns_none(self, setup) -> None:
        ctrl, app, _ = setup
        menu = MagicMock()
        menu.is_visible = False
        app.query_one.return_value = menu
        assert ctrl.select_suggestion() is None
