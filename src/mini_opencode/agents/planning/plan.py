"""Plan data model — a first-class, structured representation of a plan.

Unlike a TODO list embedded in the message history, a :class:`Plan` is
structured state: ordered steps with dependencies, statuses, and results. This
lets planning be tracked, adjusted, and reviewed independently of the agent
loop (Plan-and-Execute), and persisted across turns.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class PlanStepStatus(str, Enum):
    """Lifecycle status of a single plan step."""

    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"
    blocked = "blocked"
    cancelled = "cancelled"


@dataclass
class PlanStep:
    """A single step in a plan.

    Attributes:
        id: Stable step identifier (e.g. ``"s1"``).
        description: What the step accomplishes.
        status: Current :class:`PlanStepStatus`.
        deps: Ids of steps that must complete before this one.
        result: Optional result/notes recorded on completion.
    """

    id: str
    description: str
    status: PlanStepStatus = PlanStepStatus.pending
    deps: list[str] = field(default_factory=list)
    result: str = ""

    def is_ready(self, completed_ids: set[str]) -> bool:
        """Whether all dependencies are satisfied."""
        return all(dep in completed_ids for dep in self.deps)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "description": self.description,
            "status": self.status.value,
            "deps": list(self.deps),
            "result": self.result,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PlanStep":
        return cls(
            id=data["id"],
            description=data["description"],
            status=PlanStepStatus(data.get("status", "pending")),
            deps=list(data.get("deps", [])),
            result=data.get("result", ""),
        )


@dataclass
class Plan:
    """A structured plan: a goal decomposed into ordered, dependent steps.

    Attributes:
        id: Plan identifier.
        goal: The high-level objective.
        steps: Ordered plan steps.
        created_at: Creation timestamp (epoch seconds).
    """

    id: str
    goal: str
    steps: list[PlanStep] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)

    def get_step(self, step_id: str) -> PlanStep | None:
        """Return the step with ``step_id`` or ``None``."""
        return next((s for s in self.steps if s.id == step_id), None)

    def completed_ids(self) -> set[str]:
        """Ids of completed steps."""
        return {s.id for s in self.steps if s.status is PlanStepStatus.completed}

    def ready_steps(self) -> list[PlanStep]:
        """Pending steps whose dependencies are all completed."""
        done = self.completed_ids()
        return [
            s
            for s in self.steps
            if s.status is PlanStepStatus.pending and s.is_ready(done)
        ]

    def blocked_steps(self) -> list[PlanStep]:
        """Pending steps whose dependencies are not yet completed."""
        done = self.completed_ids()
        return [
            s
            for s in self.steps
            if s.status is PlanStepStatus.pending and not s.is_ready(done)
        ]

    def is_complete(self) -> bool:
        """Whether every step is completed or cancelled."""
        return all(
            s.status in (PlanStepStatus.completed, PlanStepStatus.cancelled)
            for s in self.steps
        ) and bool(self.steps)

    def progress(self) -> dict[str, Any]:
        """Summary counts and completion percentage."""
        total = len(self.steps)
        completed = len(self.completed_ids())
        blocked = len(self.blocked_steps())
        return {
            "total": total,
            "completed": completed,
            "blocked": blocked,
            "pending": total - completed,
            "pct": (completed / total * 100.0) if total else 0.0,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "goal": self.goal,
            "created_at": self.created_at,
            "steps": [s.to_dict() for s in self.steps],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Plan":
        return cls(
            id=data["id"],
            goal=data["goal"],
            created_at=data.get("created_at", time.time()),
            steps=[PlanStep.from_dict(s) for s in data.get("steps", [])],
        )
