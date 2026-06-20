"""HITL Question Tool – Human-in-the-loop clarification tool.

This tool allows the supervisor agent to ask the user a clarification
question with optional structured choices.  It returns a JSON payload
with an ``__hitl__`` marker that the supervisor's ``question_handler``
node recognises and triggers an ``interrupt()`` to pause execution
until the user responds.

The tool is intentionally lightweight – it only builds the payload.
The actual interrupt/resume mechanism is handled by:
1. ``question_handler`` node in the supervisor graph (subagents_workflow.py)
2. ``SubagentsWorkflowRunner.resume_run()`` for continuing after user input
3. ``QuestionCard`` TUI widget for rendering the interactive card

**Important**: This tool is a **supervisor-level tool**.  It must NOT
be placed inside subagent tool lists because LangGraph subagents are
"one-shot tools" that cannot be paused/resumed.  By keeping the
question tool at the supervisor level, the interrupt happens in a
graph that has a checkpointer, and resume preserves the full
supervisor state.
"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import tool


@tool(
    "question",
    description=(
        "Ask the user a clarification question about the task. "
        "Use this when you need more information to proceed effectively. "
        "You can provide optional structured choices for the user to select. "
        "The TUI card already includes a 'Type your own answer' free-text "
        "row, so NEVER include 'Other', '其他', or 'please describe' style "
        "options in the options list — the user can always type a custom "
        "answer without it being listed as an option. "
        "The question will pause execution and wait for the user's response."
    ),
)
def question_tool(
    question: str,
    options: list[str] | None = None,
) -> str:
    """Ask the user a clarification question with optional choices.

    Use this tool when you are unsure about requirements, need
    clarification on a task, or want to confirm the user's intent
    before proceeding with a plan.

    The question will be presented as an interactive card in the TUI
    with numbered options (if provided) and a built-in "Type your own
    answer" free-text row at the bottom.  The user's response will be
    injected back into the conversation as a HumanMessage.

    **Important**: Do NOT include "Other", "其他", "please describe",
    or similar catch-all options in the ``options`` list.  The card
    already has a built-in free-text input, so adding an "Other"
    option is redundant and confuses users.

    Args:
        question: The question to ask the user.  Should be clear and
            specific, e.g. "Which framework should we use for the
            REST API?"
        options: Optional list of **concrete** predefined choices for
            the user to select.  E.g. ["FastAPI", "Flask", "Django"].
            Do NOT include generic catch-all options like "Other" or
            "其他（请描述）" — the card already provides a free-text
            input row for custom answers.  If omitted, the user is
            given a free-text input only.

    Returns:
        JSON payload with ``__hitl__`` marker.  This is NOT a direct
        answer – it signals the supervisor's question_handler to
        trigger an interrupt() and wait for the user.
    """
    payload: dict[str, Any] = {
        "__hitl__": "question",
        "question": question,
        "options": options or [],
    }
    return json.dumps(payload, ensure_ascii=False)
