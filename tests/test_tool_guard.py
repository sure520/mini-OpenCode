"""Tests for the tool guard middleware (Phase 1.2)."""

from __future__ import annotations

import tempfile
from types import SimpleNamespace

import pytest
from langchain_core.messages import ToolMessage

from mini_opencode.agents.intent.tool_intent import ToolIntentClassifier
from mini_opencode.agents.middleware import tool_guard as tg
from mini_opencode.agents.middleware.tool_guard import (
    ToolGuardMiddleware,
    register_builtin_policies,
)
from mini_opencode.tools.mcp.governor import SecurityGovernor


def _governor() -> SecurityGovernor:
    gov = SecurityGovernor(audit_log_dir=tempfile.mkdtemp())
    register_builtin_policies(gov)
    return gov


def _request(name: str, args: dict) -> SimpleNamespace:
    return SimpleNamespace(
        tool_call={"name": name, "args": args, "id": f"call_{name}"},
        tool=None,
        state={},
        runtime=None,
    )


class _Handler:
    """Records whether it was invoked and returns a success ToolMessage."""

    def __init__(self) -> None:
        self.called = False

    async def __call__(self, request: SimpleNamespace) -> ToolMessage:
        self.called = True
        return ToolMessage(
            content="OK",
            tool_call_id=request.tool_call["id"],
            name=request.tool_call["name"],
        )


@pytest.mark.asyncio
async def test_safe_call_passes_through() -> None:
    """A safe read runs the handler and returns its result."""
    guard = ToolGuardMiddleware(ToolIntentClassifier(), _governor(), mode="ask_sensitive")
    handler = _Handler()
    result = await guard.awrap_tool_call(_request("read", {"file_path": "/tmp/a"}), handler)
    assert handler.called is True
    assert result.status != "error"
    assert result.content == "OK"


@pytest.mark.asyncio
async def test_deny_mode_blocks_dangerous() -> None:
    """deny_dangerous blocks a dangerous call; the handler never runs."""
    guard = ToolGuardMiddleware(ToolIntentClassifier(), _governor(), mode="deny_dangerous")
    handler = _Handler()
    result = await guard.awrap_tool_call(_request("bash", {"command": "echo hi"}), handler)
    assert handler.called is False
    assert result.status == "error"
    assert "[BLOCKED]" in result.content


@pytest.mark.asyncio
async def test_critical_pattern_hard_blocked_even_in_ask_mode(monkeypatch) -> None:
    """A CRITICAL destructive command is denied regardless of mode/HITL."""
    calls = {"interrupt": 0}

    def _fake_interrupt(payload):
        calls["interrupt"] += 1
        return "yes"

    monkeypatch.setattr(tg, "interrupt", _fake_interrupt)
    guard = ToolGuardMiddleware(ToolIntentClassifier(), _governor(), mode="ask_sensitive")
    handler = _Handler()
    result = await guard.awrap_tool_call(_request("bash", {"command": "rm -rf /"}), handler)
    assert handler.called is False
    assert result.status == "error"
    # Never even asked the user — it is a hard deny.
    assert calls["interrupt"] == 0


@pytest.mark.asyncio
async def test_ask_mode_declined_blocks(monkeypatch) -> None:
    """ask_sensitive: a declined confirmation blocks the sensitive call."""
    monkeypatch.setattr(tg, "interrupt", lambda payload: "no")
    guard = ToolGuardMiddleware(ToolIntentClassifier(), _governor(), mode="ask_sensitive")
    handler = _Handler()
    result = await guard.awrap_tool_call(
        _request("write", {"file_path": "/tmp/a", "content": "x"}), handler
    )
    assert handler.called is False
    assert result.status == "error"
    assert "declined" in result.content


@pytest.mark.asyncio
async def test_ask_mode_approved_runs(monkeypatch) -> None:
    """ask_sensitive: an approved confirmation runs the handler."""
    monkeypatch.setattr(tg, "interrupt", lambda payload: "yes")
    guard = ToolGuardMiddleware(ToolIntentClassifier(), _governor(), mode="ask_sensitive")
    handler = _Handler()
    result = await guard.awrap_tool_call(
        _request("write", {"file_path": "/tmp/a", "content": "x"}), handler
    )
    assert handler.called is True
    assert result.status != "error"


@pytest.mark.asyncio
async def test_auto_approve_safe_does_not_ask_for_sensitive(monkeypatch) -> None:
    """auto_approve_safe auto-runs sensitive writes without a HITL prompt."""
    calls = {"interrupt": 0}
    monkeypatch.setattr(
        tg, "interrupt", lambda payload: calls.__setitem__("interrupt", calls["interrupt"] + 1)
    )
    guard = ToolGuardMiddleware(
        ToolIntentClassifier(), _governor(), mode="auto_approve_safe"
    )
    handler = _Handler()
    result = await guard.awrap_tool_call(
        _request("write", {"file_path": "/tmp/a", "content": "x"}), handler
    )
    assert handler.called is True
    assert result.status != "error"
    assert calls["interrupt"] == 0
