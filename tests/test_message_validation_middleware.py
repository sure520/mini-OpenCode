"""Tests for MessageValidationMiddleware — equivalence with fix_incomplete_tool_calls."""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from langchain.agents.middleware.types import ModelRequest, ModelResponse

from mini_opencode.agents.middleware.message_validation import (
    MessageValidationMiddleware,
    fix_incomplete_tool_calls,
)


def _make_request(messages: list[Any]) -> ModelRequest:
    return ModelRequest(model=None, messages=messages)  # type: ignore[arg-type]


async def _run_middleware(messages: list[Any]) -> list[Any]:
    mw = MessageValidationMiddleware()
    seen: dict[str, Any] = {}

    async def handler(request: ModelRequest) -> ModelResponse:
        seen["messages"] = request.messages
        return ModelResponse(result=[])

    await mw.awrap_model_call(_make_request(messages), handler)
    return seen["messages"]


def _ai_with_tool_calls(*ids: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": "read", "args": {}, "id": i} for i in ids],
    )


async def test_empty_messages_passthrough() -> None:
    assert await _run_middleware([]) == []


async def test_no_tool_calls_passthrough() -> None:
    msgs = [HumanMessage(content="hi"), AIMessage(content="hello")]
    assert await _run_middleware(msgs) == msgs


async def test_complete_tool_calls_passthrough() -> None:
    msgs = [
        _ai_with_tool_calls("tc1"),
        ToolMessage(content="ok", tool_call_id="tc1"),
    ]
    assert await _run_middleware(msgs) == msgs


async def test_missing_tool_message_gets_placeholder() -> None:
    msgs = [_ai_with_tool_calls("tc1")]
    result = await _run_middleware(msgs)
    assert len(result) == 2
    assert isinstance(result[1], ToolMessage)
    assert result[1].tool_call_id == "tc1"
    assert "cancelled" in str(result[1].content)


async def test_partial_missing_only_fills_gap() -> None:
    msgs = [
        _ai_with_tool_calls("tc1", "tc2"),
        ToolMessage(content="ok", tool_call_id="tc1"),
    ]
    result = await _run_middleware(msgs)
    assert len(result) == 3
    filled = [m for m in result if isinstance(m, ToolMessage)]
    assert {m.tool_call_id for m in filled} == {"tc1", "tc2"}


async def test_multiple_aimessages_each_fixed() -> None:
    msgs = [
        _ai_with_tool_calls("tc1"),
        _ai_with_tool_calls("tc2"),
    ]
    result = await _run_middleware(msgs)
    assert len(result) == 4
    assert isinstance(result[1], ToolMessage) and result[1].tool_call_id == "tc1"
    assert isinstance(result[3], ToolMessage) and result[3].tool_call_id == "tc2"


async def test_placeholder_inserted_right_after_aimessage() -> None:
    msgs = [
        HumanMessage(content="q"),
        _ai_with_tool_calls("tc1"),
        HumanMessage(content="next"),
    ]
    result = await _run_middleware(msgs)
    assert isinstance(result[2], ToolMessage)
    assert result[2].tool_call_id == "tc1"
    assert isinstance(result[3], HumanMessage)


@pytest.mark.parametrize(
    "messages",
    [
        [],
        [HumanMessage(content="hi")],
        [_ai_with_tool_calls("a"), ToolMessage(content="x", tool_call_id="a")],
        [_ai_with_tool_calls("a", "b")],
    ],
)
async def test_equivalence_with_function(messages: list[Any]) -> None:
    expected = fix_incomplete_tool_calls(messages)
    result = await _run_middleware(messages)
    assert len(result) == len(expected)
    for r, e in zip(result, expected):
        assert type(r) is type(e)
        if isinstance(r, ToolMessage):
            assert r.tool_call_id == e.tool_call_id


async def test_handler_response_returned_unchanged() -> None:
    mw = MessageValidationMiddleware()
    marker = ModelResponse(result=[AIMessage(content="done")])

    async def handler(request: ModelRequest) -> ModelResponse:
        return marker

    response = await mw.awrap_model_call(_make_request([]), handler)
    assert response is marker


def test_middleware_name() -> None:
    assert MessageValidationMiddleware().name == "MessageValidationMiddleware"
