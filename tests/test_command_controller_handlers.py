"""Tests for CommandController handler bodies (async + sync).

Complements ``test_command_controller.py`` (dispatch-level) by executing the
handlers themselves against stub agent controllers, fake checkpointers, and
patched config/skills accessors.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import HumanMessage

import mini_opencode.cli.controllers.command_controller as cc_mod
from mini_opencode.cli.controllers.command_controller import CommandController


def _texts(conv: MagicMock) -> list[str]:
    return [c.args[0] for c in conv.add_shell_result.call_args_list]


@pytest.fixture
def setup() -> tuple[CommandController, MagicMock, MagicMock]:
    app = MagicMock()

    def _run_worker(coro=None, *a, **k):
        if hasattr(coro, "close"):
            coro.close()

    app.run_worker.side_effect = _run_worker
    conv = MagicMock()
    agent = MagicMock()
    agent.save_current_history = AsyncMock()
    agent.cleanup = AsyncMock()
    agent.load_session = AsyncMock()
    agent.reload_mcp_tools = AsyncMock()
    ctrl = CommandController(app, agent)
    ctrl._conv = lambda: conv  # type: ignore[method-assign]
    return ctrl, conv, agent


def _tuple(thread_id: str, messages: list | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        config={"configurable": {"thread_id": thread_id}},
        checkpoint={"channel_values": {"messages": messages or []}, "ts": None},
    )


class _FakeCheckpointer:
    def __init__(self, tuples: list) -> None:
        self._tuples = tuples

    def list(self, config):  # noqa: ANN001
        return iter(self._tuples)

    def get_tuple(self, config):  # noqa: ANN001
        thread_id = config["configurable"]["thread_id"]
        for t in self._tuples:
            if t.config["configurable"]["thread_id"] == thread_id:
                return t
        return None


class TestClearAndNew:
    async def test_clear_resets_session(self, setup) -> None:
        ctrl, conv, agent = setup
        await ctrl.handle_clear_command()
        agent.save_current_history.assert_awaited_once()
        agent.clear_session.assert_called_once()
        conv.add_agent_response.assert_called_once()

    async def test_new_starts_session(self, setup) -> None:
        ctrl, conv, agent = setup
        await ctrl.handle_new_command()
        agent.clear_session.assert_called_once()
        assert "New session" in conv.add_agent_response.call_args.args[0]


class TestResumeCommand:
    async def test_lists_sessions_without_args(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.session_manager.checkpointer = _FakeCheckpointer(
            [_tuple("t1", [HumanMessage(content="first")])]
        )
        await ctrl.handle_resume_command([])
        joined = "\n".join(_texts(conv))
        assert "Available sessions" in joined
        assert "t1" in joined

    async def test_lists_empty(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.session_manager.checkpointer = _FakeCheckpointer([])
        await ctrl.handle_resume_command([])
        assert any("No sessions found" in t for t in _texts(conv))

    async def test_valid_index_resumes(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.session_manager.checkpointer = _FakeCheckpointer(
            [_tuple("t1", [HumanMessage(content="x")])]
        )
        await ctrl.handle_resume_command(["0"])
        ctrl.app.run_worker.assert_called_once()

    async def test_invalid_index_rejected(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.session_manager.checkpointer = _FakeCheckpointer([])
        await ctrl.handle_resume_command(["7"])
        assert any("Invalid session index" in t for t in _texts(conv))

    async def test_non_numeric_treated_as_id(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.session_manager.checkpointer = _FakeCheckpointer([])
        await ctrl.handle_resume_command(["thread-abc"])
        ctrl.app.run_worker.assert_called_once()


class TestResumeSession:
    async def test_resumes_with_messages(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.session_manager.checkpointer = _FakeCheckpointer(
            [_tuple("t1", [HumanMessage(content="hello")])]
        )
        await ctrl.resume_session("t1")
        agent.load_session.assert_awaited_once()
        assert any("Resumed session: t1" in t for t in _texts(conv))
        assert agent.is_generating is False

    async def test_no_messages(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.session_manager.checkpointer = _FakeCheckpointer([])
        await ctrl.resume_session("ghost")
        assert any("has no messages" in t for t in _texts(conv))

    async def test_error_reported_and_state_reset(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.save_current_history = AsyncMock(side_effect=RuntimeError("boom"))
        await ctrl.resume_session("t1")
        assert any("Error resuming session" in t for t in _texts(conv))
        assert agent.is_generating is False


class TestExportCommand:
    async def test_invalid_format(self, setup) -> None:
        ctrl, conv, _ = setup
        await ctrl.handle_export_command(["xml"])
        assert any("Usage: /export" in t for t in _texts(conv))

    async def test_agent_not_initialized(self, setup) -> None:
        ctrl, conv, agent = setup
        agent._coding_agent = None
        await ctrl.handle_export_command([])
        assert any("Agent not initialized" in t for t in _texts(conv))

    async def test_no_messages(self, setup) -> None:
        ctrl, conv, agent = setup
        agent._coding_agent = SimpleNamespace(
            aget_state=AsyncMock(return_value=SimpleNamespace(values={"messages": []}))
        )
        await ctrl.handle_export_command([])
        assert any("No messages to export" in t for t in _texts(conv))

    @pytest.mark.parametrize("fmt", ["md", "json"])
    async def test_export_writes_file(self, setup, tmp_path: Path, monkeypatch, fmt: str) -> None:
        from mini_opencode.project import project as proj

        monkeypatch.setattr(proj, "_root_dir", tmp_path)
        ctrl, conv, agent = setup
        state = SimpleNamespace(values={"messages": [HumanMessage(content="hi")]})
        agent._coding_agent = SimpleNamespace(aget_state=AsyncMock(return_value=state))
        agent.session_manager.session_id = "s1"
        agent.session_manager.session.title = "T"
        await ctrl.handle_export_command([fmt])
        exported = [t for t in _texts(conv) if "exported to" in t]
        assert exported
        path = Path(exported[0].split("exported to: ", 1)[1])
        assert path.exists()
        assert path.suffix == f".{fmt}" if fmt == "md" else path.suffix == ".json"


class TestLogsCommand:
    @pytest.fixture(autouse=True)
    def _log_dir(self, tmp_path: Path, monkeypatch) -> Path:
        import mini_opencode.logging_config as lc

        monkeypatch.setattr(lc, "LOG_DIR", tmp_path)
        monkeypatch.setattr(lc, "_current_project_slug", "")
        return tmp_path

    def test_list_mode_empty(self, setup) -> None:
        ctrl, conv, _ = setup
        ctrl.handle_logs_command(["--list"])
        assert any("No log files found" in t for t in _texts(conv))

    def test_query_no_entries_with_filters(self, setup) -> None:
        ctrl, conv, _ = setup
        ctrl.handle_logs_command(["timeout", "--level", "error"])
        joined = "\n".join(_texts(conv))
        assert "No log entries found" in joined
        assert "keyword=timeout" in joined
        assert "level=ERROR" in joined

    def test_file_filter_parsed(self, setup) -> None:
        ctrl, conv, _ = setup
        ctrl.handle_logs_command(["--file", "agent.log"])
        assert any("file=agent.log" in t for t in _texts(conv))


class TestMemoryCommand:
    async def test_tiered_stats(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.tiered_memory.get_stats.return_value = {
            "short_term_count": 1,
            "short_term_capacity": 50,
            "working_count": 2,
            "working_capacity": 5,
            "long_term_enabled": True,
            "user_id": "u",
        }
        await ctrl.handle_memory_command(["stats"])
        joined = "\n".join(_texts(conv))
        assert "Memory System: Tiered" in joined
        assert "Long-term:  enabled" in joined

    async def test_flat_memory(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.tiered_memory = None
        agent.memory_service.is_enabled = True
        await ctrl.handle_memory_command([])
        assert any("Flat (enabled)" in t for t in _texts(conv))

    async def test_not_initialized(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.tiered_memory = None
        agent.memory_service = None
        await ctrl.handle_memory_command([])
        assert any("Not initialized" in t for t in _texts(conv))

    async def test_clear_tiered(self, setup) -> None:
        ctrl, conv, agent = setup
        await ctrl.handle_memory_command(["clear"])
        agent.tiered_memory.clear_session.assert_called_once()

    async def test_clear_without_tiered(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.tiered_memory = None
        await ctrl.handle_memory_command(["clear"])
        assert any("No tiered memory" in t for t in _texts(conv))

    async def test_invalid_subcommand(self, setup) -> None:
        ctrl, conv, _ = setup
        await ctrl.handle_memory_command(["bogus"])
        assert any("Usage: /memory" in t for t in _texts(conv))


class TestModelCommand:
    @pytest.fixture(autouse=True)
    def _config(self, monkeypatch) -> None:
        monkeypatch.setattr(
            cc_mod, "get_config_section",
            lambda path: {"model": "deepseek-chat", "type": "deepseek"},
        )
        monkeypatch.setattr(
            cc_mod, "list_model_profiles",
            lambda: [
                {"name": "ds", "type": "deepseek", "model": "deepseek-chat"},
                {"name": "qw", "type": "openai", "model": "qwen3.5-plus"},
            ],
        )

    def test_list_profiles_with_marker(self, setup) -> None:
        ctrl, conv, _ = setup
        ctrl.handle_model_command([])
        joined = "\n".join(_texts(conv))
        assert "Current model: deepseek:deepseek-chat" in joined
        assert "ds *" in joined
        assert "qw " in joined

    def test_no_profiles(self, setup, monkeypatch) -> None:
        monkeypatch.setattr(cc_mod, "list_model_profiles", lambda: [])
        ctrl, conv, _ = setup
        ctrl.handle_model_command([])
        assert any("No model profiles configured" in t for t in _texts(conv))

    def test_switch_success(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.switch_chat_model.return_value = "qw"
        ctrl.handle_model_command(["qw"])
        assert any("Switched to: qw (qwen3.5-plus)" in t for t in _texts(conv))

    def test_switch_failure_passthrough(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.switch_chat_model.return_value = "profile 'zz' not found"
        ctrl.handle_model_command(["zz"])
        assert any("not found" in t for t in _texts(conv))


class TestSandboxCommand:
    def test_status_with_manager(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.sandbox_manager.get_stats.return_value = {
            "enabled": True,
            "provider": "docker",
            "image": "python:3.12",
            "timeout": 30,
            "network_mode": "none",
            "current_sandbox": None,
        }
        ctrl.handle_sandbox_command([])
        joined = "\n".join(_texts(conv))
        assert "Sandbox Status" in joined
        assert "(none active)" in joined

    def test_not_configured(self, setup) -> None:
        ctrl, conv, agent = setup
        agent.sandbox_manager = None
        ctrl.handle_sandbox_command([])
        assert any("not configured" in t for t in _texts(conv))


class TestSkillsCommand:
    def test_no_skills(self, setup, monkeypatch) -> None:
        monkeypatch.setattr(cc_mod, "load_skills", lambda d: [])
        ctrl, conv, _ = setup
        ctrl.handle_skills_command([])
        assert any("No skills found" in t for t in _texts(conv))

    def test_lists_skills_and_invalid_report(self, setup, monkeypatch) -> None:
        skill = SimpleNamespace(
            name="alpha", version="1.0", dependencies=["beta"], description="d" * 100,
        )
        report = SimpleNamespace(valid=False, format_report=lambda: "broken deps")
        monkeypatch.setattr(cc_mod, "load_skills", lambda d: [skill])
        monkeypatch.setattr(cc_mod, "validate_skills", lambda s: report)
        monkeypatch.setattr(cc_mod, "get_load_order", lambda s: ["beta", "alpha"])
        ctrl, conv, _ = setup
        ctrl.handle_skills_command([])
        joined = "\n".join(_texts(conv))
        assert "alpha v1.0" in joined
        assert "deps=[beta]" in joined
        assert "..." in joined  # long description truncated
        assert "beta → alpha" in joined
        assert "broken deps" in joined


class TestQuit:
    async def test_quit_saves_and_exits(self, setup) -> None:
        ctrl, _, agent = setup
        await ctrl.action_quit()
        agent.save_current_history.assert_awaited_once()
        agent.cleanup.assert_awaited_once()
        ctrl.app.exit.assert_called_once()
