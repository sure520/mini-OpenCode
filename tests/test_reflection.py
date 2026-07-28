"""Tests for the Reflexion engine and reflection middleware (Phase 4.2).

Covers: model-backed reflection parsing (three-segment structure), heuristic
fallback, and the middleware's completion-gated single trigger.
"""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from mini_opencode.agents.middleware.reflection_middleware import ReflectionMiddleware
from mini_opencode.agents.planning.reflection import Reflection, ReflectionEngine


class _FakeResp:
    def __init__(self, content: str) -> None:
        self.content = content


class _FakeModel:
    """Minimal model stub exposing ``.invoke(prompt) -> obj.content``."""

    def __init__(self, content: str) -> None:
        self._content = content
        self.calls = 0

    def invoke(self, prompt: str) -> _FakeResp:
        self.calls += 1
        return _FakeResp(self._content)


class _RecordingMemory:
    """Mock MemoryManager capturing ``on_memory_write`` invocations."""

    def __init__(self) -> None:
        self.writes: list[tuple] = []

    async def on_memory_write(self, op, scope, text, meta):  # noqa: ANN001
        self.writes.append((op, scope, text, meta))


# --- ReflectionEngine -----------------------------------------------------


def test_reflect_with_model_parses_three_segments():
    """A model returning JSON yields a populated three-field Reflection."""
    model = _FakeModel(
        '{"what_worked": "tests green", '
        '"what_failed": "slow first attempt", '
        '"improvements": "cache lookups"}'
    )
    engine = ReflectionEngine(model=model)
    refl = engine.reflect([HumanMessage(content="do it")])
    assert refl.what_worked == "tests green"
    assert refl.what_failed == "slow first attempt"
    assert refl.improvements == "cache lookups"
    assert model.calls == 1


def test_reflect_parses_json_embedded_in_prose():
    """The parser tolerates prose surrounding the JSON object."""
    model = _FakeModel(
        'Sure! Here is the reflection:\n'
        '{"what_worked": "a", "what_failed": "b", "improvements": "c"}\n'
        'Hope that helps.'
    )
    refl = ReflectionEngine(model=model).reflect([])
    assert (refl.what_worked, refl.what_failed, refl.improvements) == ("a", "b", "c")


def test_reflect_heuristic_without_model_flags_errors():
    """The model-free heuristic derives signals from tool errors."""
    engine = ReflectionEngine()  # no model -> heuristic
    messages = [
        AIMessage(content="calling tool"),
        ToolMessage(content="boom", tool_call_id="1", name="bash", status="error"),
    ]
    refl = engine.reflect(messages)
    assert "error" in refl.what_failed.lower()
    assert refl.improvements  # non-empty guidance


def test_reflection_as_memory_text_contains_all_segments():
    refl = Reflection("w", "f", "i")
    text = refl.as_memory_text()
    assert "What worked: w" in text
    assert "What failed: f" in text
    assert "Improvements: i" in text


# --- ReflectionMiddleware -------------------------------------------------


@pytest.mark.asyncio
async def test_middleware_writes_reflection_on_completion():
    """A completed turn (final AI msg, no pending todos) triggers one write."""
    memory = _RecordingMemory()
    mw = ReflectionMiddleware(memory, enabled=True)
    state = {"messages": [HumanMessage(content="q"), AIMessage(content="done")]}
    await mw.aafter_agent(state, runtime=None)
    assert len(memory.writes) == 1
    op, scope, text, meta = memory.writes[0]
    assert op == "add"
    assert meta == {"type": "reflection"}
    assert "[REFLECTION]" in text


@pytest.mark.asyncio
async def test_middleware_skips_when_tool_calls_outstanding():
    """A turn still requesting tools is not complete -> no reflection."""
    memory = _RecordingMemory()
    mw = ReflectionMiddleware(memory, enabled=True)
    ai = AIMessage(
        content="",
        tool_calls=[{"name": "bash", "args": {}, "id": "t1"}],
    )
    state = {"messages": [HumanMessage(content="q"), ai]}
    await mw.aafter_agent(state, runtime=None)
    assert memory.writes == []


@pytest.mark.asyncio
async def test_middleware_skips_with_pending_todos():
    """Pending todos mean the task isn't done -> no reflection."""
    memory = _RecordingMemory()
    mw = ReflectionMiddleware(memory, enabled=True)
    state = {
        "messages": [AIMessage(content="partial")],
        "todos": [{"content": "x", "status": "pending"}],
    }
    await mw.aafter_agent(state, runtime=None)
    assert memory.writes == []


@pytest.mark.asyncio
async def test_middleware_disabled_never_reflects():
    """When disabled the middleware is a no-op."""
    memory = _RecordingMemory()
    mw = ReflectionMiddleware(memory, enabled=False)
    state = {"messages": [AIMessage(content="done")]}
    await mw.aafter_agent(state, runtime=None)
    assert memory.writes == []
