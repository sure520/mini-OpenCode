"""Tests for middleware tools / state_schema contribution capabilities."""

from __future__ import annotations

from typing import NotRequired, get_type_hints

from langchain.agents.middleware.types import AgentMiddleware, AgentState

from mini_opencode.agents.middleware import (
    MemoryMiddleware,
    MemoryState,
    MessageValidationMiddleware,
    ReflectionMiddleware,
    ToolResultOffloadMiddleware,
)
from mini_opencode.agents.middleware.tool_guard import ToolGuardMiddleware


def test_memory_middleware_contributes_state_schema() -> None:
    assert MemoryMiddleware.state_schema is MemoryState


def test_memory_state_extends_agent_state() -> None:
    # TypedDict 不支持 issubclass，通过基类字段合并验证继承关系
    assert AgentState in getattr(MemoryState, "__orig_bases__", ())
    hints = get_type_hints(MemoryState, include_extras=True)
    assert "messages" in hints


def test_memory_state_declares_memory_context() -> None:
    hints = get_type_hints(MemoryState, include_extras=True)
    assert "memory_context" in hints
    assert hints["memory_context"] == NotRequired[str]


def test_all_middleware_inherit_agent_middleware() -> None:
    for cls in (
        MemoryMiddleware,
        MessageValidationMiddleware,
        ReflectionMiddleware,
        ToolGuardMiddleware,
        ToolResultOffloadMiddleware,
    ):
        assert issubclass(cls, AgentMiddleware), f"{cls.__name__} 未继承 AgentMiddleware"


def test_base_class_supports_tools_attribute() -> None:
    class ContributingMiddleware(AgentMiddleware):
        def __init__(self) -> None:
            self.tools = ["fake_tool"]

    mw = ContributingMiddleware()
    assert getattr(mw, "tools", None) == ["fake_tool"]


def test_middleware_without_tools_defaults_empty() -> None:
    mw = MessageValidationMiddleware()
    assert not getattr(mw, "tools", None)


def test_state_schema_default_for_plain_middleware() -> None:
    mw = MessageValidationMiddleware()
    assert mw.state_schema is not MemoryState
