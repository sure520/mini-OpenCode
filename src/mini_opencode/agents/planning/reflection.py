"""Reflexion — post-task self-reflection that feeds long-term memory.

After a task completes, the :class:`ReflectionEngine` distils the turn into
three signals — what worked, what failed, and how to improve — which are then
written to long-term memory. Over time this forms a self-healing flywheel: past
mistakes inform future runs.

The engine accepts an injected model (anything with ``.invoke(prompt)``) for
testability, and degrades to a heuristic reflection when no model is available.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

if TYPE_CHECKING:
    from mini_opencode.agents.planning.plan import Plan

_PROMPT = (
    "You are reviewing a completed coding task. Based on the transcript and "
    "plan, produce a concise reflection as JSON with exactly these keys: "
    '"what_worked" (string), "what_failed" (string), "improvements" (string). '
    "Be specific and short.\n\n{context}\n\nReturn only the JSON object."
)


@dataclass
class Reflection:
    """A structured post-task reflection.

    Attributes:
        what_worked: What went well.
        what_failed: What went wrong or was inefficient.
        improvements: Concrete improvements for next time.
    """

    what_worked: str = ""
    what_failed: str = ""
    improvements: str = ""

    def as_memory_text(self) -> str:
        """Render as a single memory entry."""
        return (
            "[REFLECTION]\n"
            f"What worked: {self.what_worked}\n"
            f"What failed: {self.what_failed}\n"
            f"Improvements: {self.improvements}"
        )

    def to_dict(self) -> dict[str, str]:
        return {
            "what_worked": self.what_worked,
            "what_failed": self.what_failed,
            "improvements": self.improvements,
        }


class ReflectionEngine:
    """Produce a :class:`Reflection` from a completed task's transcript."""

    def __init__(self, model: Any | None = None, *, max_chars: int = 4000) -> None:
        """Initialise the engine.

        Args:
            model: Optional chat model with ``.invoke(prompt)`` returning an
                object with ``.content`` (or a string). ``None`` uses the
                heuristic fallback.
            max_chars: Cap on transcript characters fed to the model.
        """
        self.model = model
        self.max_chars = max_chars

    def reflect(
        self, messages: list[Any], plan: "Plan | None" = None
    ) -> Reflection:
        """Reflect on a completed task.

        Args:
            messages: The conversation transcript.
            plan: Optional plan for additional context.

        Returns:
            A :class:`Reflection`.
        """
        if self.model is None:
            return self._heuristic(messages, plan)
        context = self._build_context(messages, plan)
        try:
            resp = self.model.invoke(_PROMPT.format(context=context))
            raw = getattr(resp, "content", resp)
            return self._parse(str(raw))
        except Exception:
            return self._heuristic(messages, plan)

    # -- Internals ----------------------------------------------------------

    def _build_context(self, messages: list[Any], plan: "Plan | None") -> str:
        parts: list[str] = []
        if plan is not None:
            prog = plan.progress()
            parts.append(f"Goal: {plan.goal}")
            parts.append(f"Plan progress: {prog['completed']}/{prog['total']} done")
        for msg in messages[-12:]:
            role = (
                "user"
                if isinstance(msg, HumanMessage)
                else "assistant"
                if isinstance(msg, AIMessage)
                else "tool"
                if isinstance(msg, ToolMessage)
                else "other"
            )
            content = getattr(msg, "content", "")
            text = content if isinstance(content, str) else str(content)
            parts.append(f"[{role}] {text[:400]}")
        return "\n".join(parts)[: self.max_chars]

    @staticmethod
    def _parse(raw: str) -> Reflection:
        """Parse the model's JSON reply, tolerating extra prose."""
        text = raw.strip()
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            data = {}
        return Reflection(
            what_worked=str(data.get("what_worked", "")).strip(),
            what_failed=str(data.get("what_failed", "")).strip(),
            improvements=str(data.get("improvements", "")).strip(),
        )

    @staticmethod
    def _heuristic(messages: list[Any], plan: "Plan | None") -> Reflection:
        """Model-free reflection from observable signals."""
        tool_msgs = [m for m in messages if isinstance(m, ToolMessage)]
        errors = [
            m for m in tool_msgs if getattr(m, "status", None) == "error"
        ]
        worked = (
            f"Completed with {len(tool_msgs)} tool calls."
            if tool_msgs
            else "Completed without tool use."
        )
        failed = (
            f"{len(errors)} tool call(s) returned errors."
            if errors
            else "No tool errors observed."
        )
        improvements = (
            "Reduce failed tool calls by validating inputs first."
            if errors
            else "Maintain current approach; consider fewer steps if possible."
        )
        if plan is not None and plan.blocked_steps():
            improvements += " Resolve blocked plan dependencies earlier."
        return Reflection(worked, failed, improvements)
