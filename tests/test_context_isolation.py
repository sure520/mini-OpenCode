"""Tests for subagent context isolation (Phase 2.3)."""

from __future__ import annotations

from langchain_core.messages import HumanMessage

from mini_opencode.agents.subagents.isolation import (
    build_isolated_input,
    summarize_subagent_output,
)


def test_isolated_input_contains_only_task() -> None:
    """The subagent input carries only the task, not any parent history."""
    payload = build_isolated_input("do the thing")
    assert set(payload.keys()) == {"messages"}
    assert len(payload["messages"]) == 1
    msg = payload["messages"][0]
    assert isinstance(msg, HumanMessage)
    assert msg.content == "do the thing"


def test_short_output_is_labeled_but_preserved() -> None:
    """A short result keeps its full text under a structured label."""
    result = summarize_subagent_output("coder", "done: added function foo")
    assert "[SUBAGENT RESULT] coder" in result
    assert "done: added function foo" in result
    assert "truncated" not in result


def test_long_output_is_bounded() -> None:
    """A large result is truncated so it cannot blow up the parent context."""
    big = "x" * 10_000
    result = summarize_subagent_output("explore", big, max_chars=2000)
    assert "(truncated)" in result
    assert "[truncated]" in result
    # Bounded well below the original size.
    assert len(result) < 2500


def test_empty_output_is_safe() -> None:
    """Empty output degrades gracefully."""
    result = summarize_subagent_output("tester", "")
    assert "[SUBAGENT RESULT] tester" in result
