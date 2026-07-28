"""Planning tools — a process-wide PlanManager and the plan_review tool.

The :func:`get_plan_manager` singleton binds the PlanManager to the project's
``.mini-opencode/project/plans`` directory so plan tools and the agent share
one structured plan store. :data:`plan_review_tool` lets the agent inspect a
plan's progress and blocked/ready steps at any point.
"""

from __future__ import annotations

from pathlib import Path

from langchain_core.tools import tool

from mini_opencode.agents.planning.plan_manager import PlanManager

_MANAGER: PlanManager | None = None


def get_plan_manager() -> PlanManager:
    """Return the process-wide :class:`PlanManager` (created on first use)."""
    global _MANAGER
    if _MANAGER is None:
        from mini_opencode import project

        plans_dir = Path(project.root_dir) / ".mini-opencode" / "project" / "plans"
        _MANAGER = PlanManager(plans_dir)
    return _MANAGER


def set_plan_manager(manager: PlanManager) -> None:
    """Override the process-wide PlanManager (used by tests/sessions)."""
    global _MANAGER
    _MANAGER = manager


@tool("plan_review")
def plan_review_tool(plan_id: str) -> str:
    """Review a structured plan's progress, ready and blocked steps.

    Args:
        plan_id: The plan identifier to review.

    Returns:
        A human-readable progress summary, or an error if the plan is unknown.
    """
    manager = get_plan_manager()
    try:
        review = manager.review(plan_id)
    except KeyError:
        return f"No plan found with id '{plan_id}'."
    prog = review["progress"]
    lines = [
        f"Plan {review['id']} — {review['goal']}",
        f"Progress: {prog['completed']}/{prog['total']} completed "
        f"({prog['pct']:.0f}%), {prog['blocked']} blocked",
        f"Ready steps: {', '.join(review['ready']) or 'none'}",
        f"Blocked steps: {', '.join(review['blocked']) or 'none'}",
        "Steps:",
    ]
    for step in review["steps"]:
        lines.append(f"  [{step['status']}] {step['id']}: {step['description']}")
    return "\n".join(lines)
