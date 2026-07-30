"""Headless Textual tests for SuggestionView and CodeView components."""

from __future__ import annotations

from textual.app import App, ComposeResult

from mini_opencode.cli.components.editor.code_view import CodeView
from mini_opencode.cli.components.terminal.suggestion_view import SuggestionView


class _SuggestionApp(App[None]):
    def compose(self) -> ComposeResult:
        yield SuggestionView(id="sug")


class _CodeApp(App[None]):
    def compose(self) -> ComposeResult:
        yield CodeView(id="code")


class TestSuggestionView:
    async def test_set_string_suggestions(self) -> None:
        async with _SuggestionApp().run_test() as pilot:
            view = pilot.app.query_one("#sug", SuggestionView)
            view.set_suggestions(["/help", "/clear"])
            await pilot.pause()
            assert len(view.suggestions) == 2
            assert view.suggestions[0] == {"text": "/help", "value": "/help"}
            assert view.has_class("visible")

    async def test_set_dict_suggestions(self) -> None:
        async with _SuggestionApp().run_test() as pilot:
            view = pilot.app.query_one("#sug", SuggestionView)
            view.set_suggestions([{"text": "Clear", "value": "/clear"}])
            await pilot.pause()
            assert view.get_selected() == {"text": "Clear", "value": "/clear"}

    async def test_empty_hides(self) -> None:
        async with _SuggestionApp().run_test() as pilot:
            view = pilot.app.query_one("#sug", SuggestionView)
            view.set_suggestions(["/a"])
            view.set_suggestions([])
            await pilot.pause()
            assert not view.has_class("visible")

    async def test_move_selection_wraps(self) -> None:
        async with _SuggestionApp().run_test() as pilot:
            view = pilot.app.query_one("#sug", SuggestionView)
            view.set_suggestions(["/a", "/b", "/c"])
            await pilot.pause()
            view.move_selection(1)
            assert view.selected_index == 1
            view.move_selection(-1)
            view.move_selection(-1)
            assert view.selected_index == 2  # wrapped past 0

    async def test_move_selection_empty_noop(self) -> None:
        async with _SuggestionApp().run_test() as pilot:
            view = pilot.app.query_one("#sug", SuggestionView)
            view.move_selection(1)  # must not raise
            assert view.get_selected() is None

    async def test_get_selected_returns_current(self) -> None:
        async with _SuggestionApp().run_test() as pilot:
            view = pilot.app.query_one("#sug", SuggestionView)
            view.set_suggestions(["/a", "/b"])
            await pilot.pause()
            view.move_selection(1)
            assert view.get_selected()["value"] == "/b"


class TestCodeView:
    async def test_default_code(self) -> None:
        async with _CodeApp().run_test() as pilot:
            code = pilot.app.query_one("#code", CodeView)
            assert "hello_world" in code.code
            assert code.file_path is None

    async def test_update_code_python(self) -> None:
        async with _CodeApp().run_test() as pilot:
            code = pilot.app.query_one("#code", CodeView)
            code.update_code("x = 42\n", file_path="/tmp/a.py")
            await pilot.pause()
            assert code.code == "x = 42\n"
            assert code.file_path == "/tmp/a.py"

    async def test_update_code_no_path_uses_text(self) -> None:
        async with _CodeApp().run_test() as pilot:
            code = pilot.app.query_one("#code", CodeView)
            code.update_code("plain text")
            await pilot.pause()
            assert code.code == "plain text"
            assert code.file_path is None
