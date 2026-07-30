"""Pilot tests for the ToadConversation public API.

Mounts the real conversation container headless and drives every public
method used by AgentController: block mounting, streaming updates, tool-call
tracking, result routing per tool type, HITL question cards, and clearing.
"""

from __future__ import annotations

import pytest
from textual.app import App, ComposeResult

from mini_opencode.cli.components.toad.toad_block import (
    AgentResponseBlock,
    DiffBlock,
    FileContentBlock,
    InvalidToolCallBlock,
    QuestionCard,
    ShellResultBlock,
    ToolCallBlock,
    UserInputBlock,
)
from mini_opencode.cli.components.toad.toad_conversation import (
    ConversationWindow,
    ToadConversation,
)


class _ConvApp(App[None]):
    def compose(self) -> ComposeResult:
        yield ToadConversation(id="conv")


@pytest.fixture
async def conv_pilot():
    async with _ConvApp().run_test() as pilot:
        pilot.app.command_controller = None
        await pilot.pause()
        yield pilot


def _conv(pilot) -> ToadConversation:
    return pilot.app.query_one("#conv", ToadConversation)


def _window(pilot) -> ConversationWindow:
    return pilot.app.query_one("#conversation-window", ConversationWindow)


class TestBlockMounting:
    async def test_user_message_block(self, conv_pilot) -> None:
        _conv(conv_pilot).add_user_message("hello there")
        await conv_pilot.pause()
        assert len(_window(conv_pilot).query(UserInputBlock)) == 1

    async def test_agent_response_block(self, conv_pilot) -> None:
        block = _conv(conv_pilot).add_agent_response("answer")
        await conv_pilot.pause()
        assert isinstance(block, AgentResponseBlock)
        assert _conv(conv_pilot)._current_agent_block is block

    async def test_shell_result_and_diff(self, conv_pilot) -> None:
        conv = _conv(conv_pilot)
        conv.add_shell_result("$ ls")
        conv.add_diff("f.py", before="a", after="b")
        await conv_pilot.pause()
        assert len(_window(conv_pilot).query(ShellResultBlock)) == 1
        assert len(_window(conv_pilot).query(DiffBlock)) == 1

    async def test_invalid_tool_call_block(self, conv_pilot) -> None:
        _conv(conv_pilot).add_invalid_tool_call("read", "{bad json", "parse error")
        await conv_pilot.pause()
        assert len(_window(conv_pilot).query(InvalidToolCallBlock)) == 1


class TestStreaming:
    async def test_stream_chunks_into_current_block(self, conv_pilot) -> None:
        conv = _conv(conv_pilot)
        conv.add_agent_response("")
        await conv_pilot.pause()
        await conv.stream_agent_chunk("part one ")
        await conv.stream_agent_chunk("part two")
        await conv.finalize_agent_response()
        await conv_pilot.pause()

    async def test_stream_without_block_is_noop(self, conv_pilot) -> None:
        conv = _conv(conv_pilot)
        await conv.stream_agent_chunk("orphan")
        await conv.finalize_agent_response()

    async def test_update_agent_response(self, conv_pilot) -> None:
        conv = _conv(conv_pilot)
        conv.add_agent_response("old")
        await conv_pilot.pause()
        conv.update_agent_response("new full text")
        await conv_pilot.pause()


class TestToolCalls:
    async def test_add_and_track_by_id(self, conv_pilot) -> None:
        conv = _conv(conv_pilot)
        block = conv.add_tool_call("bash", {"command": "ls"}, "tc1")
        await conv_pilot.pause()
        assert conv._tool_call_blocks["tc1"] is block
        assert isinstance(block, ToolCallBlock)

    async def test_partial_update_unknown_id_noop(self, conv_pilot) -> None:
        await _conv(conv_pilot).update_tool_call_partial("ghost", {"a": 1})

    async def test_partial_then_final(self, conv_pilot) -> None:
        conv = _conv(conv_pilot)
        conv.add_tool_call("read", {}, "tc2")
        await conv_pilot.pause()
        await conv.update_tool_call_partial("tc2", {"path": "x"})
        conv.update_tool_call_final("tc2", "read", {"path": "x.py"})
        await conv_pilot.pause()
        assert conv._tool_call_blocks["tc2"].tool_args == {"path": "x.py"}

    async def test_final_without_stream_creates_block(self, conv_pilot) -> None:
        conv = _conv(conv_pilot)
        conv.update_tool_call_final("tc3", "grep", {"pattern": "x"})
        await conv_pilot.pause()
        assert "tc3" in conv._tool_call_blocks


class TestToolResultRouting:
    async def _result(self, pilot, name: str, args: dict, content: str = "out") -> None:
        conv = _conv(pilot)
        conv.add_tool_call(name, args, "tcr")
        await pilot.pause()
        conv.add_tool_result("tcr", content)
        await pilot.pause()

    async def test_bash_routes_to_shell_block(self, conv_pilot) -> None:
        await self._result(conv_pilot, "bash", {"command": "ls"})
        assert len(_window(conv_pilot).query(ShellResultBlock)) == 1
        assert _conv(conv_pilot)._terminal_tool_ids == ["tcr"]

    async def test_write_routes_to_diff_block(self, conv_pilot) -> None:
        await self._result(conv_pilot, "write", {"path": "f.py", "content": "x=1"})
        assert len(_window(conv_pilot).query(DiffBlock)) == 1

    async def test_read_routes_to_file_block(self, conv_pilot) -> None:
        await self._result(conv_pilot, "read", {"path": "f.py"}, content="line")
        assert len(_window(conv_pilot).query(FileContentBlock)) == 1

    async def test_generic_tool_result(self, conv_pilot) -> None:
        await self._result(conv_pilot, "web_search", {"q": "x"})
        assert len(_window(conv_pilot).query(ShellResultBlock)) == 1

    async def test_result_for_unknown_id_noop(self, conv_pilot) -> None:
        _conv(conv_pilot).add_tool_result("nope", "content")


class TestQuestionCard:
    async def test_card_mounted_and_returned(self, conv_pilot) -> None:
        card = _conv(conv_pilot).add_question_card("Pick?", ["a", "b"])
        await conv_pilot.pause()
        assert isinstance(card, QuestionCard)
        assert len(_window(conv_pilot).query(QuestionCard)) == 1


class TestStateManagement:
    async def test_clear_conversation(self, conv_pilot) -> None:
        conv = _conv(conv_pilot)
        conv.add_user_message("u")
        conv.add_tool_call("bash", {}, "tc")
        await conv_pilot.pause()
        conv.clear_conversation()
        await conv_pilot.pause()
        assert conv._tool_call_blocks == {}
        assert conv._current_agent_block is None
        assert len(_window(conv_pilot).query(UserInputBlock)) == 0

    async def test_generating_propagates_to_prompt(self, conv_pilot) -> None:
        conv = _conv(conv_pilot)
        conv.is_generating = True
        await conv_pilot.pause()
        prompt = conv.query_one("#toad-prompt")
        assert prompt.is_generating is True
        assert conv._auto_scroll_during_stream is True
        conv.is_generating = False
        await conv_pilot.pause()
        assert prompt.is_generating is False

    async def test_focus_prompt(self, conv_pilot) -> None:
        _conv(conv_pilot).focus_prompt()
        await conv_pilot.pause()

    async def test_programmatic_scroll_guard(self, conv_pilot) -> None:
        conv = _conv(conv_pilot)
        conv._scroll_to_end()
        assert conv._programmatic_scroll is False
