"""Tests for theme detection and the SideBar collapsible panel container."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from textual.app import App, ComposeResult
from textual.widgets import Static

from mini_opencode.cli.components.toad.toad_sidebar import SideBar, SideBarCollapsible
from mini_opencode.cli.theme import DARK_THEME, LIGHT_THEME, is_dark_mode


class TestTheme:
    def test_theme_names(self) -> None:
        assert DARK_THEME.name == "dark"
        assert LIGHT_THEME.name == "light"
        assert DARK_THEME.dark is True
        assert LIGHT_THEME.dark is False

    def test_is_dark_mode_true_on_dark_output(self) -> None:
        fake = SimpleNamespace(stdout="Dark\n")
        with patch("mini_opencode.cli.theme.subprocess.run", return_value=fake):
            assert is_dark_mode() is True

    def test_is_dark_mode_false_on_light_output(self) -> None:
        fake = SimpleNamespace(stdout="")
        with patch("mini_opencode.cli.theme.subprocess.run", return_value=fake):
            assert is_dark_mode() is False

    def test_is_dark_mode_defaults_true_on_error(self) -> None:
        with patch(
            "mini_opencode.cli.theme.subprocess.run",
            side_effect=FileNotFoundError("defaults not found"),
        ):
            assert is_dark_mode() is True


class _SidebarApp(App[None]):
    def __init__(self) -> None:
        super().__init__()
        self.dismissals: list = []

    def compose(self) -> ComposeResult:
        yield SideBar(
            SideBar.Panel("Plan", Static("plan"), collapsed=True, id="p-plan"),
            SideBar.Panel("Files", Static("files"), flex=True, id="p-files"),
            id="sidebar",
        )

    def on_side_bar_dismiss(self, message: SideBar.Dismiss) -> None:
        self.dismissals.append(message)


@pytest.fixture
async def sidebar_pilot():
    async with _SidebarApp().run_test() as pilot:
        await pilot.pause()
        yield pilot


class TestSideBar:
    async def test_panels_composed_as_collapsibles(self, sidebar_pilot) -> None:
        sections = sidebar_pilot.app.query(SideBarCollapsible)
        assert len(sections) == 2
        plan = sidebar_pilot.app.query_one("#p-plan", SideBarCollapsible)
        assert plan.collapsed is True
        files = sidebar_pilot.app.query_one("#p-files", SideBarCollapsible)
        assert files.collapsed is False

    async def test_action_dismiss_posts_message(self, sidebar_pilot) -> None:
        sidebar = sidebar_pilot.app.query_one("#sidebar", SideBar)
        sidebar.action_dismiss()
        await sidebar_pilot.pause()
        assert len(sidebar_pilot.app.dismissals) == 1
        assert isinstance(sidebar_pilot.app.dismissals[0], SideBar.Dismiss)

    async def test_tree_selection_without_conversation_is_safe(self, sidebar_pilot) -> None:
        sidebar = sidebar_pilot.app.query_one("#sidebar", SideBar)
        event = SimpleNamespace(node=SimpleNamespace(data=SimpleNamespace(path="a.py")))
        sidebar.on_tree_node_selected(event)  # no #toad-conversation → swallowed

    async def test_tree_selection_ignores_none_data(self, sidebar_pilot) -> None:
        sidebar = sidebar_pilot.app.query_one("#sidebar", SideBar)
        sidebar.on_tree_node_selected(SimpleNamespace(node=SimpleNamespace(data=None)))
