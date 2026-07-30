"""Headless Textual tests for pure-logic view components.

Uses ``App.run_test()`` pilots to mount each widget so ``update``/``query_one``
work, then asserts on rendered content. No LLM/MCP/sandbox needed.
"""

from __future__ import annotations

import pytest
from textual.app import App, ComposeResult
from textual.widgets import Static

from mini_opencode.cli.components.todo.todo_list_view import TodoListView
from mini_opencode.cli.components.toad.status_bar import StatusBar
from mini_opencode.cli.components.workflow.workflow_view import WorkflowView


class _WorkflowApp(App[None]):
    def compose(self) -> ComposeResult:
        yield WorkflowView(id="wf")


class _TodoApp(App[None]):
    def compose(self) -> ComposeResult:
        yield TodoListView(id="todo")


class _StatusApp(App[None]):
    def compose(self) -> ComposeResult:
        yield StatusBar(id="status")


def _content(widget: Static) -> str:
    return str(widget.render())


class TestWorkflowViewStatic:
    @pytest.mark.parametrize(
        "status,icon",
        [
            ("completed", "\\[x]"),
            ("running", "\\[*]"),
            ("failed", "\\[!]"),
            ("pending", "\\[ ]"),
            ("cancelled", "\\[-]"),
            ("weird", "\\[?]"),
        ],
    )
    def test_status_icon(self, status: str, icon: str) -> None:
        assert WorkflowView._status_icon(status) == icon


class TestWorkflowViewRender:
    async def test_no_subtasks(self) -> None:
        async with _WorkflowApp().run_test() as pilot:
            wf = pilot.app.query_one("#wf", WorkflowView)
            wf.update_status("supervisor", [])
            text = _content(wf)
        assert "SUPERVISING" in text
        assert "(no subtasks)" in text

    async def test_with_subtasks_and_iteration(self) -> None:
        async with _WorkflowApp().run_test() as pilot:
            wf = pilot.app.query_one("#wf", WorkflowView)
            wf.update_status(
                "coder",
                [{"task_id": "t1", "task_type": "code", "description": "x" * 60, "status": "running"}],
                iteration=2,
                max_iterations=3,
            )
            text = _content(wf)
        assert "CODING" in text
        assert "iteration 2/3" in text
        assert "t1" in text
        assert "..." in text  # long description truncated

    async def test_clear_workflow(self) -> None:
        async with _WorkflowApp().run_test() as pilot:
            wf = pilot.app.query_one("#wf", WorkflowView)
            wf.update_status("tools", [])
            wf.clear_workflow()
            assert "No active workflow" in _content(wf)


class TestTodoListView:
    async def test_empty(self) -> None:
        async with _TodoApp().run_test() as pilot:
            todo = pilot.app.query_one("#todo", TodoListView)
            todo.update_items([])
            assert "No TODO" in _content(todo)

    async def test_status_icons(self) -> None:
        async with _TodoApp().run_test() as pilot:
            todo = pilot.app.query_one("#todo", TodoListView)
            todo.update_items([
                {"status": "in_progress", "title": "A"},
                {"status": "completed", "title": "B"},
                {"status": "pending", "title": "C"},
            ])
            text = _content(todo)
        assert "[•] A" in text
        assert "[x] B" in text
        assert "[ ] C" in text


class TestStatusBar:
    async def test_update_token_info(self) -> None:
        async with _StatusApp().run_test() as pilot:
            bar = pilot.app.query_one("#status", StatusBar)
            bar.update_token_info({
                "total_tokens": 12345,
                "estimated_cost_usd": 0.0123,
                "model": "deepseek/deepseek-chat",
                "context_usage_pct": 42.5,
            })
            tokens = _content(pilot.app.query_one("#status-tokens", Static))
            cost = _content(pilot.app.query_one("#status-cost", Static))
            model = _content(pilot.app.query_one("#status-mode", Static))
            ctx = _content(pilot.app.query_one("#status-context", Static))
        assert "12,345" in tokens
        assert "0.0123" in cost
        assert "deepseek-chat" in model
        assert "42.5%" in ctx

    async def test_context_none_blank(self) -> None:
        async with _StatusApp().run_test() as pilot:
            bar = pilot.app.query_one("#status", StatusBar)
            bar.update_token_info({"total_tokens": 1, "estimated_cost_usd": 0.0, "model": "m"})
            ctx = _content(pilot.app.query_one("#status-context", Static))
        assert ctx == ""

    async def test_reset(self) -> None:
        async with _StatusApp().run_test() as pilot:
            bar = pilot.app.query_one("#status", StatusBar)
            bar.update_token_info({"total_tokens": 9, "estimated_cost_usd": 1.0, "model": "m"})
            bar.reset()
            tokens = _content(pilot.app.query_one("#status-tokens", Static))
        assert "—" in tokens
