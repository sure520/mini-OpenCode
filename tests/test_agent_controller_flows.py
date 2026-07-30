"""Async-flow tests for AgentController.

Covers the single-agent streaming turn (fake ``astream`` event script), error /
cancel handling in ``handle_user_input``, updates-chunk processing, session
restore/clear, MCP status/reload output, memory context assembly, and
checkpoint sanitization — without any real LLM, MCP, or Docker backend.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage

import mini_opencode.cli.controllers.agent_controller as ac_mod
from mini_opencode.cli.controllers.agent_controller import (
    AgentController,
    _finalize_streamed_tool_calls,
)


@pytest.fixture
async def console_pilot():
    from unittest.mock import patch

    from mini_opencode.cli.app import ConsoleApp

    ac = "mini_opencode.cli.controllers.agent_controller.AgentController"
    with (
        patch(f"{ac}.init_agent", new_callable=AsyncMock),
        patch(f"{ac}.start_config_watch", new_callable=AsyncMock),
        patch(f"{ac}.stop_config_watch", new_callable=AsyncMock),
        patch(f"{ac}.cleanup_sandbox", new_callable=AsyncMock),
        patch(f"{ac}.cleanup", new_callable=AsyncMock),
        patch("mini_opencode.services.shell.reset_shared_shell", new_callable=AsyncMock, return_value=None),
        patch("mini_opencode.cli.app.is_dark_mode", return_value=True),
    ):
        async with ConsoleApp().run_test() as pilot:
            await pilot.pause()
            yield pilot


class _FakeAgent:
    def __init__(self, events: list) -> None:
        self._events = events
        self.model = "original-model"

    async def astream(self, _input, stream_mode=None, config=None):  # noqa: ANN001
        for event in self._events:
            yield event


def _tool_call(tc_id: str = "tc1") -> dict:
    return {"name": "read_file", "args": {"path": "x.py"}, "id": tc_id, "type": "tool_call"}


def _turn_events() -> list:
    ai = AIMessage(content="Hello", tool_calls=[_tool_call()])
    return [
        ("messages", (AIMessageChunk(content="Hel"), {})),
        ("messages", (AIMessageChunk(content="lo"), {})),
        ("updates", {"model": {"messages": [ai]}}),
        ("updates", {"tools": {"messages": [ToolMessage(content="ok", tool_call_id="tc1")]}}),
    ]


@pytest.fixture
def ctrl(monkeypatch: pytest.MonkeyPatch) -> tuple[AgentController, MagicMock]:
    controller = AgentController(MagicMock())
    conv = MagicMock()
    monkeypatch.setattr(controller, "_conv", lambda: conv)
    return controller, conv


def _texts(conv: MagicMock) -> list[str]:
    return [c.args[0] for c in conv.add_shell_result.call_args_list]


class TestHandleUserInputTurn:
    async def test_full_streaming_turn(self, console_pilot, monkeypatch) -> None:
        app = console_pilot.app
        controller = app.agent_controller
        controller._coding_agent = _FakeAgent(_turn_events())
        monkeypatch.setattr(controller, "_sanitize_checkpoint", AsyncMock())
        monkeypatch.setattr(controller, "save_current_history", AsyncMock())
        await controller.handle_user_input(HumanMessage(content="do the task"))
        assert controller._current_ai_message is not None
        assert controller._current_ai_message.content == "Hello"
        assert app.is_generating is False
        assert controller._cancelled is False

    async def test_model_override_restored(self, console_pilot, monkeypatch) -> None:
        app = console_pilot.app
        controller = app.agent_controller
        agent = _FakeAgent(_turn_events())
        controller._coding_agent = agent
        monkeypatch.setattr(controller, "_sanitize_checkpoint", AsyncMock())
        monkeypatch.setattr(controller, "save_current_history", AsyncMock())
        override = SimpleNamespace(model_name="override-model")
        await controller.handle_user_input(HumanMessage(content="q"), model=override)
        assert agent.model == "original-model"

    async def test_error_shows_classified_message(self, console_pilot, monkeypatch) -> None:
        app = console_pilot.app
        controller = app.agent_controller
        controller._coding_agent = _FakeAgent([])
        monkeypatch.setattr(controller, "_sanitize_checkpoint", AsyncMock())
        monkeypatch.setattr(controller, "save_current_history", AsyncMock())
        monkeypatch.setattr(
            controller,
            "_handle_single_agent_input",
            AsyncMock(side_effect=RuntimeError("boom")),
        )
        conv = MagicMock()
        conv.finalize_agent_response = AsyncMock()
        monkeypatch.setattr(controller, "_conv", lambda: conv)
        await controller.handle_user_input(HumanMessage(content="q"))
        assert "Please try again" in conv.add_agent_response.call_args.args[0]
        assert app.is_generating is False

    async def test_cancelled_turn_suppresses_error(self, console_pilot, monkeypatch) -> None:
        controller = console_pilot.app.agent_controller
        monkeypatch.setattr(controller, "_sanitize_checkpoint", AsyncMock())
        monkeypatch.setattr(controller, "save_current_history", AsyncMock())
        monkeypatch.setattr(
            controller,
            "_handle_single_agent_input",
            AsyncMock(side_effect=asyncio.CancelledError()),
        )
        conv = MagicMock()
        conv.finalize_agent_response = AsyncMock()
        monkeypatch.setattr(controller, "_conv", lambda: conv)
        await controller.handle_user_input(HumanMessage(content="q"))
        assert controller._cancelled is True
        conv.add_agent_response.assert_not_called()

    async def test_agent_not_initialized(self, ctrl) -> None:
        controller, conv = ctrl
        controller._coding_agent = None
        await controller._handle_single_agent_input(HumanMessage(content="q"))
        assert "Agent not initialized" in conv.add_agent_response.call_args.args[0]


class TestFinalizeStreamedToolCalls:
    def test_with_id_updates_block(self) -> None:
        conv, handler = MagicMock(), MagicMock()
        _finalize_streamed_tool_calls([_tool_call("tc9")], conv, handler)
        conv.update_tool_call_final.assert_called_once_with("tc9", "read_file", {"path": "x.py"})

    def test_without_id_falls_back(self) -> None:
        conv, handler = MagicMock(), MagicMock()
        tc = {"name": "grep", "args": {}, "id": "", "type": "tool_call"}
        _finalize_streamed_tool_calls([tc], conv, handler)
        handler.process_tool_call_message_single.assert_called_once_with(tc, conv)


class TestProcessUpdatesChunk:
    def test_supervisor_dispatch_lines(self, ctrl) -> None:
        controller, conv = ctrl
        ai = AIMessage(content="", tool_calls=[_tool_call()])
        out = controller._process_updates_chunk({"supervisor": {"messages": [ai]}}, conv)
        assert any("calling: read_file" in t for t in _texts(conv))
        assert out == {"messages": [ai]}

    def test_tools_node_progress(self, ctrl) -> None:
        controller, conv = ctrl
        controller._process_updates_chunk({"tools": {"messages": []}}, conv)
        assert any("subagent completed" in t for t in _texts(conv))

    def test_interrupt_key_skipped(self, ctrl) -> None:
        controller, conv = ctrl
        assert controller._process_updates_chunk({"__interrupt__": (object(),)}, conv) is None

    def test_non_dict_output_skipped(self, ctrl) -> None:
        controller, conv = ctrl
        assert controller._process_updates_chunk({"node": (1, 2)}, conv) is None


class TestSessionFlows:
    def test_clear_session_resets_state(self, ctrl) -> None:
        controller, conv = ctrl
        controller._current_user_message = HumanMessage(content="x")
        old_id = controller._session.session_id
        controller.clear_session()
        assert controller._current_user_message is None
        assert controller._session.session_id != old_id
        conv.clear_conversation.assert_called_once()

    async def test_load_session_updates_state_and_ui(self, ctrl) -> None:
        controller, conv = ctrl
        fake_agent = SimpleNamespace(aupdate_state=AsyncMock())
        controller._coding_agent = fake_agent
        messages = [
            HumanMessage(content="ask"),
            AIMessage(content="answer", tool_calls=[_tool_call()]),
        ]
        await controller.load_session("thread-9", messages)
        fake_agent.aupdate_state.assert_awaited_once()
        conv.add_user_message.assert_called_once_with("ask")
        conv.add_agent_response.assert_called_once_with("answer")
        conv.add_tool_call.assert_called_once_with("read_file", {"path": "x.py"}, "tc1")

    async def test_save_history_noop_without_agent(self, ctrl, monkeypatch) -> None:
        controller, _ = ctrl
        save = AsyncMock()
        monkeypatch.setattr(controller._session, "save_state", save)
        controller._coding_agent = None
        await controller.save_current_history()
        save.assert_not_awaited()
        controller._coding_agent = SimpleNamespace()
        await controller.save_current_history()
        save.assert_awaited_once()


class TestMcpOutput:
    def test_show_mcp_status(self, ctrl, monkeypatch) -> None:
        controller, conv = ctrl
        monkeypatch.setattr(
            ac_mod, "get_config_section",
            lambda path: {"docs": {"transport": "sse", "url": "http://x"}},
        )
        controller._mcp_manager = SimpleNamespace(tools=[1, 2])
        controller.show_mcp_status()
        joined = "\n".join(_texts(conv))
        assert "Configured: 1 server(s)" in joined
        assert "[docs] sse: http://x" in joined
        assert "Loaded tools: 2" in joined

    async def test_reload_with_diff(self, ctrl) -> None:
        controller, conv = ctrl
        controller._mcp_manager = SimpleNamespace(
            get_reload_diff=AsyncMock(
                return_value={"added": ["a"], "removed": [], "changed": ["c"]}
            ),
            reload_tools=AsyncMock(),
            tools=[1],
        )
        await controller.reload_mcp_tools()
        joined = "\n".join(_texts(conv))
        assert "+ Added: a" in joined
        assert "~ Changed: c" in joined
        assert "Total: 1 tool is available" in joined

    async def test_reload_no_changes(self, ctrl) -> None:
        controller, conv = ctrl
        controller._mcp_manager = SimpleNamespace(
            get_reload_diff=AsyncMock(
                return_value={"added": [], "removed": [], "changed": []}
            ),
            reload_tools=AsyncMock(),
            tools=[],
        )
        await controller.reload_mcp_tools()
        assert any("no config changes" in t for t in _texts(conv))

    async def test_reload_error_reported(self, ctrl) -> None:
        controller, conv = ctrl
        controller._mcp_manager = SimpleNamespace(
            get_reload_diff=AsyncMock(side_effect=RuntimeError("down")),
            reload_tools=AsyncMock(),
            tools=[],
        )
        await controller.reload_mcp_tools()
        assert any("Error reloading MCP tools" in t for t in _texts(conv))


class TestMemoryContext:
    async def test_empty_without_memory(self, ctrl) -> None:
        controller, _ = ctrl
        controller._tiered_memory = None
        controller._memory_service = None
        assert await controller._get_memory_context_async("q") == ""

    async def test_flat_memory_used(self, ctrl) -> None:
        controller, _ = ctrl
        controller._tiered_memory = None
        controller._memory_service = SimpleNamespace(
            is_enabled=True,
            get_memory_context=AsyncMock(return_value="ctx"),
        )
        assert await controller._get_memory_context_async("q") == "ctx"

    async def test_tiered_with_long_term(self, ctrl) -> None:
        controller, _ = ctrl
        result = SimpleNamespace(memory=SimpleNamespace(content="remembered fact"))
        controller._tiered_memory = SimpleNamespace(
            get_memory_context=lambda q: "base",
            search_long_term=AsyncMock(return_value=[result]),
        )
        context = await controller._get_memory_context_async("q")
        assert context.startswith("base")
        assert "remembered fact" in context


class TestSanitizeCheckpoint:
    async def test_fixes_incomplete_tool_calls(self, ctrl) -> None:
        controller, _ = ctrl
        broken = AIMessage(content="", tool_calls=[_tool_call("dangling")])
        state = SimpleNamespace(values={"messages": [HumanMessage(content="q"), broken]})
        graph = SimpleNamespace(
            aget_state=AsyncMock(return_value=state),
            aupdate_state=AsyncMock(),
        )
        controller._coding_agent = graph
        await controller._sanitize_checkpoint()
        graph.aupdate_state.assert_awaited_once()

    async def test_noop_without_agent(self, ctrl) -> None:
        controller, _ = ctrl
        controller._coding_agent = None
        await controller._sanitize_checkpoint()  # must not raise

    async def test_error_swallowed(self, ctrl) -> None:
        controller, _ = ctrl
        controller._coding_agent = SimpleNamespace(
            aget_state=AsyncMock(side_effect=RuntimeError("db locked"))
        )
        await controller._sanitize_checkpoint()  # warning only


class TestPlanUpdates:
    def test_no_plan_view_is_noop(self, ctrl, monkeypatch) -> None:
        controller, _ = ctrl
        monkeypatch.setattr(controller, "_try_get_plan_view", lambda: None)
        controller._update_plan_from_subtasks([{"id": 1}])

    def test_subtasks_forwarded(self, ctrl, monkeypatch) -> None:
        controller, _ = ctrl
        plan_view = MagicMock()
        monkeypatch.setattr(controller, "_try_get_plan_view", lambda: plan_view)
        task_obj = SimpleNamespace(to_dict=lambda: {"id": "t1"})
        controller._update_plan_from_subtasks([task_obj, {"id": "t2"}, object()])
        plan_view.update_from_todos.assert_called_once_with([{"id": "t1"}, {"id": "t2"}])
