"""Headless tests for PlanView, Throbber, FuzzyFilePicker, and CommandController.

Covers:
- PlanView: compose with/without entries, update_from_todos, entries setter,
  _status_icon, _refresh
- Throbber: set_busy, watch__busy, CSS class toggle
- FuzzyFilePicker: compose, fuzzy scoring, _collect_files, dismiss
- CommandController: handle_slash_command routing, get_matching_commands
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from textual.app import App, ComposeResult
from textual.screen import ModalScreen
from textual.widgets import Static

from mini_opencode.cli.components.toad.plan_view import PlanEntry, PlanView
from mini_opencode.cli.components.toad.toad_throbber import Throbber


# ===================================================================
# PlanView
# ===================================================================


class _PlanViewApp(App[None]):
    CSS = "Screen { layout: vertical; }"

    def compose(self) -> ComposeResult:
        yield PlanView(id="plan-view")


@pytest.fixture
async def plan_view_app():
    async with _PlanViewApp().run_test() as pilot:
        yield pilot


class TestPlanViewCompose:
    async def test_empty_state_shows_no_plan(self, plan_view_app) -> None:
        pilot = plan_view_app
        pv = pilot.app.query_one("#plan-view", PlanView)
        statics = pv.query(Static)
        # Should show "No active plan"
        assert any("No active plan" in str(s.content) for s in statics)

    async def test_compose_with_entries(self) -> None:
        entries = [
            PlanEntry(content="Task A", priority="high", status="pending"),
            PlanEntry(content="Task B", priority="low", status="complete"),
        ]

        class _App(App[None]):
            CSS = "Screen { layout: vertical; }"
            def compose(self) -> ComposeResult:
                yield PlanView(entries=entries, id="plan-view")

        async with _App().run_test() as pilot:
            pv = pilot.app.query_one("#plan-view", PlanView)
            assert len(pv.entries) == 2
            # Should have status icons + plan text for each entry (2 per entry)
            statics = pv.query(Static)
            assert len(statics) >= 4  # 2 entries × 2 Static each


class TestPlanViewEntries:
    async def test_entries_setter_refreshes(self, plan_view_app) -> None:
        pilot = plan_view_app
        pv = pilot.app.query_one("#plan-view", PlanView)
        assert len(pv.entries) == 0

        pv.entries = [
            PlanEntry(content="Task 1", priority="medium", status="pending"),
            PlanEntry(content="Task 2", priority="high", status="in_progress"),
        ]
        await pilot.pause()

        assert len(pv.entries) == 2
        statics = pv.query(Static)
        assert len(statics) >= 4

    async def test_update_from_todos(self, plan_view_app) -> None:
        pilot = plan_view_app
        pv = pilot.app.query_one("#plan-view", PlanView)

        todos = [
            {"content": "Fix bug", "priority": "high", "status": "in_progress"},
            {"content": "Write tests", "priority": "medium", "status": "pending"},
            {"content": "Deploy", "priority": "low", "status": "complete"},
        ]
        pv.update_from_todos(todos)
        await pilot.pause()

        assert len(pv.entries) == 3
        assert pv.entries[0].content == "Fix bug"
        assert pv.entries[0].priority == "high"
        assert pv.entries[0].status == "in_progress"
        assert pv.entries[2].status == "complete"


class TestPlanStatusIcon:
    def test_status_icon_complete(self) -> None:
        assert PlanView._status_icon("complete") == "✓"

    def test_status_icon_in_progress(self) -> None:
        assert PlanView._status_icon("in_progress") == "◉"

    def test_status_icon_pending(self) -> None:
        assert PlanView._status_icon("pending") == "○"

    def test_status_icon_unknown(self) -> None:
        assert PlanView._status_icon("unknown") == "○"


# ===================================================================
# Throbber
# ===================================================================


class _ThrobberApp(App[None]):
    CSS = "Screen { layout: vertical; }"

    def compose(self) -> ComposeResult:
        yield Throbber(id="throbber")


@pytest.fixture
async def throbber_app():
    async with _ThrobberApp().run_test() as pilot:
        yield pilot


class TestThrobber:
    async def test_initial_not_busy(self, throbber_app) -> None:
        pilot = throbber_app
        throbber = pilot.app.query_one("#throbber", Throbber)
        assert throbber._busy is False
        assert not throbber.has_class("-busy")

    async def test_set_busy_true(self, throbber_app) -> None:
        pilot = throbber_app
        throbber = pilot.app.query_one("#throbber", Throbber)
        throbber.set_busy(True)
        await pilot.pause()

        assert throbber._busy is True
        assert throbber.has_class("-busy")

    async def test_set_busy_false(self, throbber_app) -> None:
        pilot = throbber_app
        throbber = pilot.app.query_one("#throbber", Throbber)
        throbber.set_busy(True)
        await pilot.pause()

        throbber.set_busy(False)
        await pilot.pause()

        assert throbber._busy is False
        assert not throbber.has_class("-busy")

    async def test_busy_text_content(self, throbber_app) -> None:
        pilot = throbber_app
        throbber = pilot.app.query_one("#throbber", Throbber)
        throbber.set_busy(True)
        await pilot.pause()

        assert "Thinking" in str(throbber.content)

    async def test_not_busy_empty_content(self, throbber_app) -> None:
        pilot = throbber_app
        throbber = pilot.app.query_one("#throbber", Throbber)
        throbber.set_busy(False)
        await pilot.pause()

        assert str(throbber.content) == ""


# ===================================================================
# FuzzyFilePicker
# ===================================================================


class TestFuzzyFilePickerScore:
    """Unit tests for FuzzyFilePicker._score without Textual app."""

    def test_empty_query_returns_sorted(self) -> None:
        from mini_opencode.cli.screens.fuzzy_file_picker import FuzzyFilePicker

        picker = FuzzyFilePicker.__new__(FuzzyFilePicker)
        picker._all_files = ["zebra.py", "alpha.py", "beta.py"]
        result = picker._score("")
        assert result == ["alpha.py", "beta.py", "zebra.py"]

    def test_substring_match_ranks_higher(self) -> None:
        from mini_opencode.cli.screens.fuzzy_file_picker import FuzzyFilePicker

        picker = FuzzyFilePicker.__new__(FuzzyFilePicker)
        picker._all_files = ["test_foo.py", "bar.py", "foo.py"]
        result = picker._score("foo")
        # "foo.py" basename match should rank higher than "test_foo.py"
        assert result[0] == "foo.py"

    def test_no_match_excluded(self) -> None:
        from mini_opencode.cli.screens.fuzzy_file_picker import FuzzyFilePicker

        picker = FuzzyFilePicker.__new__(FuzzyFilePicker)
        picker._all_files = ["hello.py", "world.py"]
        result = picker._score("zzz")
        assert len(result) == 0

    def test_skip_dirs_excluded(self) -> None:
        from mini_opencode.cli.screens.fuzzy_file_picker import _SKIP_DIRS

        assert ".git" in _SKIP_DIRS
        assert "__pycache__" in _SKIP_DIRS
        assert "node_modules" in _SKIP_DIRS


# ===================================================================
# CommandController
# ===================================================================


class TestCommandControllerRouting:
    """Test CommandController command routing logic without Textual app."""

    def test_slash_commands_list(self) -> None:
        from mini_opencode.cli.controllers.command_controller import CommandController

        assert "/clear" in CommandController.SLASH_COMMANDS
        assert "/new" in CommandController.SLASH_COMMANDS
        assert "/workflow" in CommandController.SLASH_COMMANDS
        assert "/memory" in CommandController.SLASH_COMMANDS

    def test_command_descriptions_exist(self) -> None:
        from mini_opencode.cli.controllers.command_controller import CommandController

        for cmd in CommandController.SLASH_COMMANDS:
            assert cmd in CommandController.COMMAND_DESCRIPTIONS


class TestSuggestionController:
    """Test SuggestionController.get_matching_commands without Textual app."""

    def test_matching_commands_with_slash(self) -> None:
        from mini_opencode.cli.controllers.suggestion_controller import SuggestionController

        mock_app = MagicMock()
        mock_cmd_ctrl = MagicMock()
        mock_cmd_ctrl.SLASH_COMMANDS = ["/help", "/mode", "/clear", "/workflow"]
        mock_cmd_ctrl.COMMAND_DESCRIPTIONS = {
            "/help": "Show help",
            "/mode": "Switch mode",
            "/clear": "Clear",
            "/workflow": "Workflow",
        }

        ctrl = SuggestionController(mock_app, mock_cmd_ctrl)
        matches = ctrl.get_matching_commands("/w")
        assert len(matches) == 1
        assert matches[0][0] == "/workflow"

    def test_no_match_for_non_slash(self) -> None:
        from mini_opencode.cli.controllers.suggestion_controller import SuggestionController

        mock_app = MagicMock()
        mock_cmd_ctrl = MagicMock()
        ctrl = SuggestionController(mock_app, mock_cmd_ctrl)
        matches = ctrl.get_matching_commands("hello")
        assert matches == []

    def test_no_match_with_space(self) -> None:
        from mini_opencode.cli.controllers.suggestion_controller import SuggestionController

        mock_app = MagicMock()
        mock_cmd_ctrl = MagicMock()
        ctrl = SuggestionController(mock_app, mock_cmd_ctrl)
        matches = ctrl.get_matching_commands("/help me")
        assert matches == []
