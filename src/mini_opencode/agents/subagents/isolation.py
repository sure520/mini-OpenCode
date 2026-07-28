"""Subagent context isolation (Phase 2.3 — Context Engineering "Isolate").

Each subagent runs in its own fresh context window: it receives only a
structured task description (never the parent's full message history), and its
result is bounded before being handed back to the parent. This prevents
cross-agent context pollution and keeps parent token growth under control when
delegating work.

Both directions are made explicit here so the isolation boundary is a single,
testable unit rather than an implicit detail of the builder.
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage

_RESULT_HEADER = "[SUBAGENT RESULT]"


def build_isolated_input(task_description: str) -> dict[str, Any]:
    """Build an isolated subagent input carrying only the task description.

    The subagent starts from a clean context — the parent's conversation
    history is intentionally *not* forwarded.

    Args:
        task_description: The structured task for the subagent.

    Returns:
        A LangGraph input dict with a single ``HumanMessage``.
    """
    return {"messages": [HumanMessage(content=task_description)]}


def summarize_subagent_output(
    name: str, output: str, *, max_chars: int = 2000
) -> str:
    """Bound a subagent's output before returning it to the parent.

    The parent receives a labeled, length-capped result instead of the
    subagent's full internal transcript, avoiding context pollution and token
    blow-up. Short outputs are labeled but otherwise preserved verbatim.

    Args:
        name: The subagent name (for the result label).
        output: The subagent's final output text.
        max_chars: Maximum characters retained before truncation.

    Returns:
        A structured, bounded result string.
    """
    text = output or ""
    truncated = False
    if len(text) > max_chars:
        text = text[:max_chars] + "\n...[truncated]"
        truncated = True
    header = f"{_RESULT_HEADER} {name}"
    if truncated:
        header += " (truncated)"
    return f"{header}\n{text}"
