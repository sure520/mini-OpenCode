"""Direct tests for todo_write / get_today_date tools and reminder edge cases."""

from __future__ import annotations

from types import SimpleNamespace

from mini_opencode.tools.date.get_today_date import get_today_date_tool
from mini_opencode.tools.reminders import generate_reminders
from mini_opencode.tools.todo.todo_write import todo_write_tool
from mini_opencode.tools.todo.types import TodoStatus

_today = get_today_date_tool.func
_todo_write = todo_write_tool.func


class _Runtime:
    def __init__(self, todos: list | None = None) -> None:
        self.state = {"todos": todos or []}


def _todo(id_: int, title: str, status: TodoStatus) -> SimpleNamespace:
    return SimpleNamespace(id=id_, title=title, status=status)


class TestGetTodayDate:
    def test_returns_iso_date(self) -> None:
        out = _today(_Runtime())
        assert "Today's date is" in out
        # YYYY-MM-DD present
        assert out.count("-") >= 2

    def test_appends_reminders(self) -> None:
        rt = _Runtime([_todo(1, "T", TodoStatus.pending)])
        assert "TODO STATUS" in _today(rt)


class TestTodoWrite:
    def test_all_completed_message(self) -> None:
        todos = [_todo(1, "A", TodoStatus.completed)]
        out = _todo_write(todos, tool_call_id="tc1")
        assert "All todos are completed" in out
        assert "1 items" in out

    def test_pending_count_singular(self) -> None:
        todos = [_todo(1, "A", TodoStatus.pending)]
        out = _todo_write(todos, tool_call_id="tc1")
        assert "1 todo is not completed" in out

    def test_pending_count_plural(self) -> None:
        todos = [
            _todo(1, "A", TodoStatus.pending),
            _todo(2, "B", TodoStatus.in_progress),
        ]
        out = _todo_write(todos, tool_call_id="tc1")
        assert "2 todos are not completed" in out


class TestReminders:
    def test_empty_when_all_done(self) -> None:
        rt = _Runtime([_todo(1, "A", TodoStatus.completed)])
        assert generate_reminders(rt) == ""

    def test_empty_when_no_todos(self) -> None:
        assert generate_reminders(_Runtime([])) == ""

    def test_truncates_after_three(self) -> None:
        rt = _Runtime([_todo(i, f"T{i}", TodoStatus.pending) for i in range(5)])
        out = generate_reminders(rt)
        assert "and 2 more" in out
