"""Pilot interaction tests for SessionsScreen and FuzzyFilePicker modals.

Runs the real modal screens inside a headless host App via ``run_test()``,
driving them with key presses and asserting on dismiss results, table
population, and fuzzy scoring behavior.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from textual.app import App, ComposeResult
from textual.widgets import DataTable, OptionList, Static

from mini_opencode.cli.screens.fuzzy_file_picker import FuzzyFilePicker
from mini_opencode.cli.screens.sessions_screen import SessionsScreen


class _HostApp(App[None]):
    def compose(self) -> ComposeResult:
        yield Static("host")


def _tuple(thread_id: str, messages: list | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        config={"configurable": {"thread_id": thread_id}},
        checkpoint={"channel_values": {"messages": messages or []}, "ts": None},
    )


class _FakeCheckpointer:
    def __init__(self, tuples: list) -> None:
        self._tuples = tuples
        self.deleted: list[str] = []

    def list(self, config):  # noqa: ANN001
        return iter(self._tuples)

    async def adelete_thread(self, thread_id: str) -> None:
        self.deleted.append(thread_id)
        self._tuples = [
            t for t in self._tuples
            if t.config["configurable"]["thread_id"] != thread_id
        ]


async def _settle(pilot, rounds: int = 8) -> None:
    for _ in range(rounds):
        await pilot.pause()


class TestSessionsScreen:
    async def test_no_checkpointer_shows_empty(self) -> None:
        async with _HostApp().run_test() as pilot:
            results: list = []
            pilot.app.push_screen(SessionsScreen(), callback=results.append)
            await _settle(pilot)
            empty = pilot.app.screen.query_one("#sessions-empty", Static)
            assert "No checkpointer" in str(empty.render())

    async def test_lists_threads_in_table(self) -> None:
        from langchain_core.messages import HumanMessage

        fake = _FakeCheckpointer([
            _tuple("t1", [HumanMessage(content="task one")]),
            _tuple("t2", [HumanMessage(content="task two")]),
        ])
        async with _HostApp().run_test() as pilot:
            pilot.app.agent_controller = SimpleNamespace(
                _session=SimpleNamespace(checkpointer=fake)
            )
            pilot.app.push_screen(SessionsScreen())
            await _settle(pilot)
            table = pilot.app.screen.query_one("#sessions-table", DataTable)
            assert table.row_count == 2
            status = pilot.app.screen.query_one("#sessions-status", Static)
            assert "2 session(s)" in str(status.render())

    async def test_empty_threads_message(self) -> None:
        async with _HostApp().run_test() as pilot:
            pilot.app.agent_controller = SimpleNamespace(
                _session=SimpleNamespace(checkpointer=_FakeCheckpointer([]))
            )
            pilot.app.push_screen(SessionsScreen())
            await _settle(pilot)
            empty = pilot.app.screen.query_one("#sessions-empty", Static)
            assert "No saved sessions" in str(empty.render())

    async def test_enter_resumes_selected_thread(self) -> None:
        from langchain_core.messages import HumanMessage

        fake = _FakeCheckpointer([_tuple("t1", [HumanMessage(content="resume me")])])
        async with _HostApp().run_test() as pilot:
            pilot.app.agent_controller = SimpleNamespace(
                _session=SimpleNamespace(checkpointer=fake)
            )
            results: list = []
            pilot.app.push_screen(SessionsScreen(), callback=results.append)
            await _settle(pilot)
            await pilot.press("enter")
            await pilot.pause()
            assert results == ["t1"]

    async def test_escape_dismisses_none(self) -> None:
        async with _HostApp().run_test() as pilot:
            results: list = []
            pilot.app.push_screen(SessionsScreen(), callback=results.append)
            await _settle(pilot)
            await pilot.press("escape")
            await pilot.pause()
            assert results == [None]

    async def test_delete_calls_checkpointer(self) -> None:
        from langchain_core.messages import HumanMessage

        fake = _FakeCheckpointer([_tuple("t1", [HumanMessage(content="delete me")])])
        async with _HostApp().run_test() as pilot:
            pilot.app.agent_controller = SimpleNamespace(
                _session=SimpleNamespace(checkpointer=fake)
            )
            pilot.app.push_screen(SessionsScreen())
            await _settle(pilot)
            await pilot.press("delete")
            await _settle(pilot)
            assert fake.deleted == ["t1"]
            # After deletion the reload worker shows the empty-state message
            empty = pilot.app.screen.query_one("#sessions-empty", Static)
            assert "No saved sessions" in str(empty.render())


@pytest.fixture
def file_root(tmp_path: Path) -> Path:
    (tmp_path / "alpha.py").write_text("a", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "beta.py").write_text("b", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "hidden.py").write_text("h", encoding="utf-8")
    return tmp_path


class TestFuzzyFilePicker:
    async def test_collects_files_and_skips_dirs(self, file_root: Path) -> None:
        async with _HostApp().run_test() as pilot:
            pilot.app.push_screen(FuzzyFilePicker(root=file_root))
            await _settle(pilot)
            options = pilot.app.screen.query_one("#picker-results", OptionList)
            assert options.option_count == 2  # .git pruned

    async def test_typing_filters_to_match(self, file_root: Path) -> None:
        async with _HostApp().run_test() as pilot:
            pilot.app.push_screen(FuzzyFilePicker(root=file_root))
            await _settle(pilot)
            await pilot.press(*"beta")
            await pilot.pause()
            options = pilot.app.screen.query_one("#picker-results", OptionList)
            top = options.get_option_at_index(0)
            assert top.id == "src/beta.py"

    async def test_enter_selects_top_match(self, file_root: Path) -> None:
        async with _HostApp().run_test() as pilot:
            results: list = []
            pilot.app.push_screen(FuzzyFilePicker(root=file_root), callback=results.append)
            await _settle(pilot)
            await pilot.press(*"alpha")
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            assert results == ["alpha.py"]

    async def test_escape_cancels(self, file_root: Path) -> None:
        async with _HostApp().run_test() as pilot:
            results: list = []
            pilot.app.push_screen(FuzzyFilePicker(root=file_root), callback=results.append)
            await _settle(pilot)
            await pilot.press("escape")
            await pilot.pause()
            assert results == [None]


class TestFuzzyScoring:
    def _picker(self, files: list[str]) -> FuzzyFilePicker:
        picker = FuzzyFilePicker(root=Path("."))
        picker._all_files = files
        return picker

    def test_empty_query_alphabetical(self) -> None:
        picker = self._picker(["zeta.py", "alpha.py"])
        assert picker._score("") == ["alpha.py", "zeta.py"]

    def test_basename_hit_beats_path_hit(self) -> None:
        picker = self._picker(["config/other.py", "settings/config.py"])
        assert picker._score("config")[0] == "settings/config.py"

    def test_low_ratio_excluded(self) -> None:
        picker = self._picker(["alpha.py"])
        assert picker._score("zzzzqq") == []

    def test_shallow_path_preferred_on_tie(self) -> None:
        picker = self._picker(["a/b/main.py", "main.py"])
        assert picker._score("main")[0] == "main.py"
