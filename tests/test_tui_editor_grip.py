"""Headless Textual tests for EditorTabs and ResizeGrip components."""

from __future__ import annotations

from unittest.mock import MagicMock

from textual.app import App, ComposeResult
from textual.widgets import TabPane

from mini_opencode.cli.components.editor.editor_tabs import (
    EditorTab,
    EditorTabs,
    extract_filename,
    make_tab_id,
)
from mini_opencode.cli.components.terminal.resize_grip import ResizeGrip


class _EditorApp(App[None]):
    def compose(self) -> ComposeResult:
        yield EditorTabs(id="editor")


class _GripApp(App[None]):
    def compose(self) -> ComposeResult:
        yield ResizeGrip(id="grip")


class TestPureHelpers:
    def test_extract_filename(self) -> None:
        assert extract_filename("/a/b/c.py") == "c.py"
        assert extract_filename("plain.txt") == "plain.txt"

    def test_make_tab_id_deterministic(self) -> None:
        assert make_tab_id("/x/y.py") == make_tab_id("/x/y.py")
        assert make_tab_id("/x/y.py").startswith("file-")

    def test_make_tab_id_unique_per_path(self) -> None:
        assert make_tab_id("/a.py") != make_tab_id("/b.py")


class TestEditorTabs:
    async def test_open_file_creates_tab(self, monkeypatch) -> None:
        # Isolate tab management from CodeView mount timing (rendering covered elsewhere).
        monkeypatch.setattr(EditorTab, "update", lambda self, text=None: None)
        async with _EditorApp().run_test() as pilot:
            editor = pilot.app.query_one("#editor", EditorTabs)
            editor.open_file("/tmp/x.py", "print(1)")
            await pilot.pause()
            assert "/tmp/x.py" in editor.tab_map

    async def test_open_same_file_reuses_tab(self, monkeypatch) -> None:
        monkeypatch.setattr(EditorTab, "update", lambda self, text=None: None)
        async with _EditorApp().run_test() as pilot:
            editor = pilot.app.query_one("#editor", EditorTabs)
            editor.open_file("/tmp/x.py", "v1")
            editor.open_file("/tmp/x.py", "v2")
            await pilot.pause()
            assert len(editor.tab_map) == 1

    async def test_open_welcome(self) -> None:
        async with _EditorApp().run_test() as pilot:
            editor = pilot.app.query_one("#editor", EditorTabs)
            editor.open_welcome()
            await pilot.pause()
            assert any(p.id == "welcome-tab" for p in editor.query(TabPane))

    async def test_clear_tabs_keeps_welcome(self, monkeypatch) -> None:
        monkeypatch.setattr(EditorTab, "update", lambda self, text=None: None)
        async with _EditorApp().run_test() as pilot:
            editor = pilot.app.query_one("#editor", EditorTabs)
            editor.open_welcome()
            editor.open_file("/tmp/a.py", "x")
            await pilot.pause()
            editor.clear_tabs()
            await pilot.pause()
            assert editor.tab_map == {}


class TestResizeGrip:
    async def test_mouse_down_sets_dragging(self) -> None:
        async with _GripApp().run_test() as pilot:
            grip = pilot.app.query_one("#grip", ResizeGrip)
            event = MagicMock()
            event.screen_y = 10
            grip.on_mouse_down(event)
            assert grip._dragging is True
            assert grip.has_class("dragging")
            event.stop.assert_called()

    async def test_mouse_up_clears_dragging(self) -> None:
        async with _GripApp().run_test() as pilot:
            grip = pilot.app.query_one("#grip", ResizeGrip)
            down = MagicMock()
            down.screen_y = 10
            grip.on_mouse_down(down)
            up = MagicMock()
            grip.on_mouse_up(up)
            assert grip._dragging is False
            assert not grip.has_class("dragging")

    async def test_mouse_move_without_drag_noop(self) -> None:
        async with _GripApp().run_test() as pilot:
            grip = pilot.app.query_one("#grip", ResizeGrip)
            move = MagicMock()
            move.screen_y = 5
            grip.on_mouse_move(move)  # not dragging → no stop/no error
            assert grip._dragging is False

    async def test_click_stops_propagation(self) -> None:
        async with _GripApp().run_test() as pilot:
            grip = pilot.app.query_one("#grip", ResizeGrip)
            click = MagicMock()
            grip.on_click(click)
            click.stop.assert_called_once()
