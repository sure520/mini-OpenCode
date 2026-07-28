"""Independent planning layer — structured plans, reflection, and plan tools.

Public API:
    - :class:`Plan`, :class:`PlanStep`, :class:`PlanStepStatus` (data model)
    - :class:`PlanManager` (create / update / adjust / review + persistence)
    - :class:`ReflectionEngine`, :class:`Reflection` (Reflexion)
    - :data:`plan_review_tool` (agent-facing plan review)
"""

from mini_opencode.agents.planning.plan import Plan, PlanStep, PlanStepStatus
from mini_opencode.agents.planning.plan_manager import PlanManager
from mini_opencode.agents.planning.reflection import Reflection, ReflectionEngine
from mini_opencode.agents.planning.tools import (
    get_plan_manager,
    plan_review_tool,
)

__all__ = [
    "Plan",
    "PlanStep",
    "PlanStepStatus",
    "PlanManager",
    "Reflection",
    "ReflectionEngine",
    "plan_review_tool",
    "get_plan_manager",
]
