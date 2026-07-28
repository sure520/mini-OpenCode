"""Tests for the independent planning layer (Phase 4.1).

Covers the PlanManager lifecycle (create -> update_step -> review), JSON
persistence round-trips, and dependency-based blocking.
"""

from __future__ import annotations

from mini_opencode.agents.planning import Plan, PlanManager, PlanStepStatus


def test_create_plan_assigns_sequential_ids(tmp_path):
    """create_plan auto-assigns ids s1..sN in order."""
    mgr = PlanManager(tmp_path)
    plan = mgr.create_plan("goal", ["step a", "step b", "step c"])
    assert [s.id for s in plan.steps] == ["s1", "s2", "s3"]
    assert plan.steps[0].description == "step a"
    assert plan.steps[0].status is PlanStepStatus.pending


def test_update_step_flow_and_review(tmp_path):
    """create -> update_step -> review reflects progress correctly."""
    mgr = PlanManager(tmp_path)
    plan = mgr.create_plan("goal", ["a", "b"])
    mgr.update_step(plan.id, "s1", PlanStepStatus.completed, result="done")

    review = mgr.review(plan.id)
    assert review["progress"]["completed"] == 1
    assert review["progress"]["total"] == 2
    assert review["is_complete"] is False
    # s1 done, s2 has no deps -> ready
    assert "s2" in review["ready"]
    step1 = next(s for s in review["steps"] if s["id"] == "s1")
    assert step1["status"] == "completed"
    assert step1["result"] == "done"


def test_review_marks_blocked_step_with_unmet_deps(tmp_path):
    """A step whose dependency is not completed is reported as blocked."""
    mgr = PlanManager(tmp_path)
    plan = mgr.create_plan(
        "goal",
        ["setup", "depends on setup"],
        deps={"s2": ["s1"]},
    )
    review = mgr.review(plan.id)
    # s1 is ready (no deps), s2 is blocked until s1 completes.
    assert "s1" in review["ready"]
    assert "s2" in review["blocked"]

    mgr.update_step(plan.id, "s1", "completed")
    review2 = mgr.review(plan.id)
    assert "s2" in review2["ready"]
    assert review2["blocked"] == []


def test_persistence_round_trip(tmp_path):
    """A plan saved to disk reloads identically in a fresh manager."""
    mgr = PlanManager(tmp_path)
    plan = mgr.create_plan(
        "persist me", ["one", "two"], deps={"s2": ["s1"]}, plan_id="fixed-id"
    )
    mgr.update_step(plan.id, "s1", PlanStepStatus.completed, result="ok")

    # The JSON file exists.
    assert (tmp_path / "fixed-id.json").exists()

    # A brand-new manager reads the same state from disk.
    fresh = PlanManager(tmp_path)
    loaded = fresh.get_plan("fixed-id")
    assert loaded is not None
    assert loaded.goal == "persist me"
    assert loaded.get_step("s1").status is PlanStepStatus.completed
    assert loaded.get_step("s1").result == "ok"
    assert loaded.get_step("s2").deps == ["s1"]


def test_adjust_add_and_remove_steps(tmp_path):
    """adjust() can append and drop steps, then persists the result."""
    mgr = PlanManager(tmp_path)
    plan = mgr.create_plan("goal", ["a", "b"], plan_id="adj")
    mgr.adjust(plan.id, remove=["s1"], add=["c"])
    review = mgr.review("adj")
    ids = [s["id"] for s in review["steps"]]
    assert "s1" not in ids
    assert "s2" in ids  # original b
    assert any(s["description"] == "c" for s in review["steps"])


def test_plan_is_complete_when_all_done(tmp_path):
    """is_complete becomes True only once every step is completed/cancelled."""
    mgr = PlanManager(tmp_path)
    plan = mgr.create_plan("goal", ["a", "b"])
    mgr.update_step(plan.id, "s1", "completed")
    assert mgr.review(plan.id)["is_complete"] is False
    mgr.update_step(plan.id, "s2", "completed")
    assert mgr.review(plan.id)["is_complete"] is True


def test_plan_from_dict_round_trip_pure():
    """Plan.to_dict/from_dict is a lossless round-trip."""
    plan = Plan(id="p1", goal="g", steps=[])
    plan_dict = plan.to_dict()
    restored = Plan.from_dict(plan_dict)
    assert restored.id == "p1"
    assert restored.goal == "g"
