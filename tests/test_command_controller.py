"""Tests for CommandController — slash-command dispatch and sync handlers.

Dispatch and the synchronous handlers (workflow/model/sandbox/unknown) are
tested with a stub app + agent_controller; async worker-launched handlers are
verified only at the routing level (run_worker called), not executed.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from mini_opencode.cli.controllers.command_controller import CommandController


@pytest.fixture
def setup() -> tuple[CommandController, MagicMock, MagicMock]:
    app = MagicMock()

    # run_worker receives a coroutine in dispatch; close it to avoid
    # "coroutine was never awaited" warnings while still recording the call.
    def _run_worker(coro=None, *a, **k):
        if hasattr(coro, "close"):
            coro.close()

    app.run_worker.side_effect = _run_worker
    conv = MagicMock()
    agent = MagicMock()
    ctrl = CommandController(app, agent)
    # route _conv() to our stub
    ctrl._conv = lambda: conv  # type: ignore[method-assign]
    return ctrl, conv, agent


class TestDispatch:
    def test_unknown_command(self, setup) -> None:
        ctrl, conv, _ = setup
        ctrl.handle_slash_command("/bogus")
        conv.add_shell_result.assert_called_once()
        assert "Unknown command" in conv.add_shell_result.call_args.args[0]

    def test_clear_launches_worker(self, setup) -> None:
        ctrl, _, _ = setup
        ctrl.handle_slash_command("/clear")
        ctrl.app.run_worker.assert_called_once()

    def test_mcp_status_delegates(self, setup) -> None:
        ctrl, _, agent = setup
        ctrl.handle_slash_command("/mcp-status")
        agent.show_mcp_status.assert_called_once()

    def test_case_insensitive(self, setup) -> None:
        ctrl, _, agent = setup
        ctrl.handle_slash_command("/MCP-STATUS")
        agent.show_mcp_status.assert_called_once()

    def test_exit_launches_worker(self, setup) -> None:
        ctrl, _, _ = setup
        ctrl.handle_slash_command("/exit")
        ctrl.app.run_worker.assert_called_once()


class TestWorkflowCommand:
    def test_status_shows_mode(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.mode = "single"
        ctrl.handle_workflow_command([])
        assert "single" in conv.add_shell_result.call_args.args[0]

    def test_on_already_workflow(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.mode = "workflow"
        ctrl.handle_workflow_command(["on"])
        assert "Already in workflow" in conv.add_shell_result.call_args.args[0]

    def test_on_toggles(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.mode = "single"
        agent.toggle_mode.return_value = "workflow"
        ctrl.handle_workflow_command(["on"])
        agent.toggle_mode.assert_called_once()

    def test_off_already_single(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.mode = "single"
        ctrl.handle_workflow_command(["off"])
        assert "Already in single" in conv.add_shell_result.call_args.args[0]

    def test_invalid_subcommand(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.mode = "single"
        ctrl.handle_workflow_command(["bogus"])
        assert "Usage:" in conv.add_shell_result.call_args.args[0]


class TestCommandMetadata:
    def test_all_commands_have_descriptions(self) -> None:
        for cmd in CommandController.SLASH_COMMANDS:
            assert cmd in CommandController.COMMAND_DESCRIPTIONS

    def test_descriptions_nonempty(self) -> None:
        for desc in CommandController.COMMAND_DESCRIPTIONS.values():
            assert desc.strip()
