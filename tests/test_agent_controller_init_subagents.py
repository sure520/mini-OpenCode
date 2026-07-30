"""Tests for AgentController.init_agent and the subagents/HITL flows.

All heavy collaborators (config, coding-agent factory, subagents runner,
memory, MCP manager, session manager) are replaced with in-memory stubs so the
orchestration logic itself is exercised.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage

import mini_opencode.cli.controllers.agent_controller as ac_mod
from mini_opencode.cli.controllers.agent_controller import AgentController


class _FakeSession:
    def __init__(self, resuming: bool = False, messages: list | None = None) -> None:
        self.is_resuming = resuming
        self._messages = messages or []
        self.session_id = "s1"
        self.checkpointer = None
        self.session = SimpleNamespace(config={"configurable": {"thread_id": "s1"}})

    async def init(self, auto_resume: bool = True) -> None:
        pass

    async def load_messages(self, agent) -> list:  # noqa: ANN001
        return self._messages

    def start_new_session(self) -> str:
        self.session_id = "s2"
        return "s2"


@pytest.fixture
def ctrl(monkeypatch: pytest.MonkeyPatch) -> tuple[AgentController, MagicMock]:
    controller = AgentController(MagicMock())
    conv = MagicMock()
    monkeypatch.setattr(controller, "_conv", lambda: conv)
    controller._mcp_manager = SimpleNamespace(
        load_tools=AsyncMock(return_value=["tool1"]),
        on_tools_updated=lambda cb: None,
        tools=["tool1"],
    )
    return controller, conv


def _config(overrides: dict | None = None):
    values = {
        ("session", "auto_resume"): False,
        ("memory", "enabled"): False,
        ("memory", "user_id"): "u",
        ("sandbox", "enabled"): False,
        ("workflow", "enabled"): False,
        ("workflow", "max_fix_iterations"): 2,
        ("agent", "intent_router", "enabled"): True,
    }
    if overrides:
        values.update(overrides)

    def get_config_section(path: list[str]):
        return values.get(tuple(path))

    return get_config_section


class _StubMemoryService:
    def __init__(self, enabled: bool = False, user_id: str = "u") -> None:
        self.is_enabled = enabled


class TestInitAgent:
    @pytest.fixture(autouse=True)
    def _patch(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(ac_mod, "get_config_section", _config())
        monkeypatch.setattr(ac_mod, "get_tiered_memory_enabled", lambda: False)
        monkeypatch.setattr(ac_mod, "MemoryService", _StubMemoryService)
        monkeypatch.setattr(ac_mod, "create_coding_agent", lambda **kw: SimpleNamespace(**kw))

    async def test_fresh_start_shows_welcome(self, ctrl) -> None:
        controller, conv = ctrl
        controller._session = _FakeSession()
        await controller.init_agent(enable_config_watch=False)
        assert controller._coding_agent is not None
        welcome = conv.add_agent_response.call_args.args[0]
        assert "mini-OpenCode ready." in welcome
        assert "1 tools" in welcome
        assert "mode `single`" in welcome

    async def test_resume_restores_messages(self, ctrl) -> None:
        controller, conv = ctrl
        controller._session = _FakeSession(
            resuming=True,
            messages=[HumanMessage(content="old ask"), AIMessage(content="old answer")],
        )
        await controller.init_agent(enable_config_watch=False)
        conv.add_user_message.assert_called_once_with("old ask")
        restored = conv.add_agent_response.call_args.args[0]
        assert "Session restored." in restored
        assert "2 messages" in restored

    async def test_resume_without_messages_starts_fresh(self, ctrl) -> None:
        controller, conv = ctrl
        controller._session = _FakeSession(resuming=True, messages=[])
        await controller.init_agent(enable_config_watch=False)
        assert controller._session.session_id == "s2"  # new session
        assert "mini-OpenCode ready." in conv.add_agent_response.call_args.args[0]

    async def test_mcp_load_failure_tolerated(self, ctrl) -> None:
        controller, conv = ctrl
        controller._session = _FakeSession()
        controller._mcp_manager = SimpleNamespace(
            load_tools=AsyncMock(side_effect=RuntimeError("mcp down")),
            on_tools_updated=lambda cb: None,
            tools=[],
        )
        await controller.init_agent(enable_config_watch=False)
        assert "0 tools" in conv.add_agent_response.call_args.args[0]


class _FakeRunner:
    def __init__(self, first_events: list, resume_events: list | None = None) -> None:
        self._first = first_events
        self._resume = resume_events or []
        self.resume_calls: list = []
        self.workflow = None

    def stream_run(self, **kwargs):  # noqa: ANN003
        return self._agen(self._first)

    def resume_run(self, thread_id: str, user_answer: str | None):
        self.resume_calls.append(user_answer)
        return self._agen(self._resume)

    @staticmethod
    async def _agen(events: list):
        for e in events:
            yield e

    def get_result(self, state: dict) -> str:
        return state.get("result", "")


class TestSubagentsInput:
    async def test_final_state_result_shown(self, ctrl) -> None:
        controller, conv = ctrl
        controller._session = _FakeSession()
        controller._subagents_runner = _FakeRunner(
            [("updates", {"planner": {"result": "final answer"}})]
        )
        await controller._handle_subagents_input(HumanMessage(content="build it"))
        assert any(
            "final answer" in c.args[0] for c in conv.add_agent_response.call_args_list
        )

    async def test_streamed_ai_suppresses_final(self, ctrl) -> None:
        controller, conv = ctrl
        controller._session = _FakeSession()
        controller._subagents_runner = _FakeRunner(
            [
                ("messages", (AIMessageChunk(content="streaming..."), {})),
                ("updates", {"planner": {"result": "dup"}}),
            ]
        )
        await controller._handle_subagents_input(HumanMessage(content="task"))
        assert not any(
            "dup" in str(c.args[0]) for c in conv.add_agent_response.call_args_list
        )

    async def test_no_final_state_message(self, ctrl) -> None:
        controller, conv = ctrl
        controller._session = _FakeSession()
        controller._subagents_runner = _FakeRunner([])
        await controller._handle_subagents_input(HumanMessage(content="task"))
        assert any(
            "no final response" in str(c.args[0])
            for c in conv.add_agent_response.call_args_list
        )

    async def test_interrupt_then_resume(self, ctrl, monkeypatch) -> None:
        controller, conv = ctrl
        controller._session = _FakeSession()
        runner = _FakeRunner(
            [("updates", {"__interrupt__": [SimpleNamespace(value={"question": "Which?"})]})],
            resume_events=[("updates", {"planner": {"result": "after answer"}})],
        )
        controller._subagents_runner = runner
        monkeypatch.setattr(
            controller, "_handle_hitl_interrupt", AsyncMock(return_value="option A")
        )
        await controller._handle_subagents_input(HumanMessage(content="task"))
        assert runner.resume_calls == ["option A"]
        assert any(
            "after answer" in str(c.args[0])
            for c in conv.add_agent_response.call_args_list
        )

    async def test_stream_error_reported(self, ctrl) -> None:
        controller, conv = ctrl
        controller._session = _FakeSession()

        async def _boom(**kwargs):  # noqa: ANN003
            raise RuntimeError("supervisor crashed")
            yield  # pragma: no cover

        controller._subagents_runner = SimpleNamespace(
            stream_run=lambda **kw: _boom(**kw),
            resume_run=lambda **kw: _boom(**kw),
            get_result=lambda s: "",
            workflow=None,
        )
        await controller._handle_subagents_input(HumanMessage(content="task"))
        assert any(
            "Subagents failed" in str(c.args[0])
            for c in conv.add_agent_response.call_args_list
        )


class TestHitlInterrupt:
    async def test_empty_interrupts_returns_none(self, ctrl) -> None:
        controller, conv = ctrl
        assert await controller._handle_hitl_interrupt({"__interrupt__": []}, conv) is None

    async def test_answer_flow(self, ctrl) -> None:
        controller, conv = ctrl
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        future.set_result("my answer")
        card = MagicMock()
        card.answer_future = future
        conv.add_question_card.return_value = card
        chunk = {
            "__interrupt__": [
                SimpleNamespace(value={"question": "Pick one", "options": ["a", "b"]})
            ]
        }
        answer = await controller._handle_hitl_interrupt(chunk, conv)
        assert answer == "my answer"
        conv.add_question_card.assert_called_once_with("Pick one", ["a", "b"])
        card.focus.assert_called_once()

    async def test_wait_cancelled_returns_none(self, ctrl) -> None:
        controller, _ = ctrl
        card = MagicMock()
        card.answer_future = asyncio.get_running_loop().create_future()
        controller._cancelled = True
        assert await controller._wait_for_question_answer(card) is None
