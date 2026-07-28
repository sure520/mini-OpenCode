"""PlanManager — create, mutate, persist, and review structured plans.

Owns plan lifecycle independently of the agent loop and persists each plan to
``.mini-opencode/project/plans/{id}.json`` so plans survive across turns and
sessions. This is the "planning as a first-class citizen" layer.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mini_opencode.models.ids import generate_plan_id

from .plan import Plan, PlanStep, PlanStepStatus


class PlanManager:
    """Manage structured plans with JSON persistence."""

    def __init__(self, plans_dir: str | Path) -> None:
        """Initialise the manager.

        Args:
            plans_dir: Directory where plan JSON files are stored.
        """
        self.plans_dir = Path(plans_dir)
        self._cache: dict[str, Plan] = {}

    # -- Creation -----------------------------------------------------------

    def create_plan(
        self,
        goal: str,
        step_descriptions: list[str],
        *,
        deps: dict[str, list[str]] | None = None,
        plan_id: str | None = None,
    ) -> Plan:
        """Create and persist a plan from a goal + ordered step descriptions.

        Steps are auto-assigned ids ``s1..sN`` in order. ``deps`` maps a step
        id to the ids it depends on.

        Args:
            goal: The high-level objective.
            step_descriptions: Ordered step descriptions.
            deps: Optional per-step dependency ids.
            plan_id: Optional explicit plan id (generated if omitted).

        Returns:
            The created :class:`Plan`.
        """
        deps = deps or {}
        pid = plan_id or generate_plan_id()
        steps = [
            PlanStep(
                id=f"s{i + 1}",
                description=desc,
                deps=list(deps.get(f"s{i + 1}", [])),
            )
            for i, desc in enumerate(step_descriptions)
        ]
        plan = Plan(id=pid, goal=goal, steps=steps)
        self._cache[pid] = plan
        self.save(plan)
        return plan

    # -- Mutation -----------------------------------------------------------

    def update_step(
        self,
        plan_id: str,
        step_id: str,
        status: PlanStepStatus | str,
        result: str = "",
    ) -> Plan:
        """Update a step's status/result and persist.

        Args:
            plan_id: The plan id.
            step_id: The step id.
            status: New status (enum or string).
            result: Optional result text.

        Returns:
            The updated plan.

        Raises:
            KeyError: If the plan or step does not exist.
        """
        plan = self._require(plan_id)
        step = plan.get_step(step_id)
        if step is None:
            raise KeyError(f"step {step_id} not in plan {plan_id}")
        step.status = PlanStepStatus(status) if isinstance(status, str) else status
        if result:
            step.result = result
        self.save(plan)
        return plan

    def adjust(
        self,
        plan_id: str,
        *,
        add: list[str] | None = None,
        remove: list[str] | None = None,
    ) -> Plan:
        """Add and/or remove steps, then persist.

        Args:
            plan_id: The plan id.
            add: New step descriptions to append.
            remove: Step ids to drop.

        Returns:
            The adjusted plan.
        """
        plan = self._require(plan_id)
        if remove:
            plan.steps = [s for s in plan.steps if s.id not in set(remove)]
        if add:
            base = len(plan.steps)
            for offset, desc in enumerate(add):
                plan.steps.append(PlanStep(id=f"s{base + offset + 1}", description=desc))
        self.save(plan)
        return plan

    # -- Review -------------------------------------------------------------

    def review(self, plan_id: str) -> dict[str, Any]:
        """Return a review summary (progress + per-step + blocked ids).

        Args:
            plan_id: The plan id.

        Returns:
            A dict with ``goal``, ``progress``, ``steps`` and ``blocked``.
        """
        plan = self._require(plan_id)
        return {
            "id": plan.id,
            "goal": plan.goal,
            "progress": plan.progress(),
            "is_complete": plan.is_complete(),
            "blocked": [s.id for s in plan.blocked_steps()],
            "ready": [s.id for s in plan.ready_steps()],
            "steps": [s.to_dict() for s in plan.steps],
        }

    # -- Persistence --------------------------------------------------------

    def get_plan(self, plan_id: str) -> Plan | None:
        """Return the plan from cache or disk, or ``None``."""
        if plan_id in self._cache:
            return self._cache[plan_id]
        return self.load(plan_id)

    def save(self, plan: Plan) -> Path:
        """Persist a plan to ``{plans_dir}/{id}.json``."""
        self.plans_dir.mkdir(parents=True, exist_ok=True)
        path = self.plans_dir / f"{plan.id}.json"
        path.write_text(
            json.dumps(plan.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self._cache[plan.id] = plan
        return path

    def load(self, plan_id: str) -> Plan | None:
        """Load a plan from disk, or ``None`` if missing/corrupt."""
        path = self.plans_dir / f"{plan_id}.json"
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            plan = Plan.from_dict(data)
            self._cache[plan_id] = plan
            return plan
        except (ValueError, KeyError):
            return None

    def _require(self, plan_id: str) -> Plan:
        plan = self.get_plan(plan_id)
        if plan is None:
            raise KeyError(f"plan {plan_id} not found")
        return plan
