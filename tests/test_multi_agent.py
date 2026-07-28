"""Unit tests for multi-agent architecture."""

import pytest
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

from mini_opencode.agents.types import (
    CoordinationPhase,
    CoordinationState,
    ParentTask,
    SubTask,
    TaskPlan,
    TaskStatus,
    TaskType,
    WorkerResult,
)
from mini_opencode.agents.state import MultiAgentState


class TestSubTask:
    """Tests for SubTask class."""

    def test_create_subtask(self):
        """Test creating a basic subtask."""
        task = SubTask(
            task_id="task_001",
            task_type=TaskType.CODER,
            description="Implement feature X",
        )

        assert task.task_id == "task_001"
        assert task.task_type == TaskType.CODER
        assert task.description == "Implement feature X"
        assert task.status == TaskStatus.PENDING
        assert task.dependencies == []
        assert task.result is None

    def test_subtask_is_ready_no_deps(self):
        """Test is_ready with no dependencies."""
        task = SubTask(
            task_id="task_001",
            task_type=TaskType.CODER,
            description="Test task",
        )

        assert task.is_ready(set()) is True
        assert task.is_ready({"other_task"}) is True

    def test_subtask_is_ready_with_deps(self):
        """Test is_ready with dependencies."""
        task = SubTask(
            task_id="task_002",
            task_type=TaskType.DEBUGGER,
            description="Debug task",
            dependencies=["task_001"],
        )

        assert task.is_ready(set()) is False
        assert task.is_ready({"task_001"}) is True
        assert task.is_ready({"task_001", "task_003"}) is True

    def test_subtask_mark_running(self):
        """Test marking task as running."""
        task = SubTask(
            task_id="task_001",
            task_type=TaskType.CODER,
            description="Test task",
        )

        task.mark_running("worker_001")

        assert task.status == TaskStatus.RUNNING
        assert task.assigned_worker == "worker_001"

    def test_subtask_mark_completed(self):
        """Test marking task as completed."""
        task = SubTask(
            task_id="task_001",
            task_type=TaskType.CODER,
            description="Test task",
        )

        task.mark_completed({"output": "success"})

        assert task.status == TaskStatus.COMPLETED
        assert task.result == {"output": "success"}
        assert task.completed_at is not None

    def test_subtask_mark_failed(self):
        """Test marking task as failed."""
        task = SubTask(
            task_id="task_001",
            task_type=TaskType.CODER,
            description="Test task",
        )

        task.mark_failed("Something went wrong")

        assert task.status == TaskStatus.FAILED
        assert task.error == "Something went wrong"
        assert task.completed_at is not None

    def test_subtask_serialization(self):
        """Test serialization and deserialization."""
        task = SubTask(
            task_id="task_001",
            task_type=TaskType.CODER,
            description="Test task",
            dependencies=["task_000"],
            context={"key": "value"},
        )

        # Serialize
        data = task.to_dict()

        assert data["task_id"] == "task_001"
        assert data["task_type"] == "coder"
        assert data["status"] == "pending"

        # Deserialize
        restored = SubTask.from_dict(data)

        assert restored.task_id == task.task_id
        assert restored.task_type == task.task_type
        assert restored.dependencies == task.dependencies


class TestCoordinationState:
    """Tests for CoordinationState class."""

    def test_default_state(self):
        """Test default coordination state."""
        state = CoordinationState()

        assert state.phase == CoordinationPhase.PLANNING
        assert state.parallel_groups == []
        assert state.completed_count == 0
        assert state.failed_count == 0
        assert state.iteration_count == 0
        assert state.max_iterations == 3

    def test_can_iterate(self):
        """Test iteration check."""
        state = CoordinationState(max_iterations=3)

        assert state.can_iterate() is True

        state.iteration_count = 3
        assert state.can_iterate() is False

    def test_increment_iteration(self):
        """Test incrementing iteration."""
        state = CoordinationState()

        state.increment_iteration()
        assert state.iteration_count == 1

        state.increment_iteration()
        assert state.iteration_count == 2

    def test_serialization(self):
        """Test serialization and deserialization."""
        state = CoordinationState(
            phase=CoordinationPhase.EXECUTING,
            parallel_groups=[["task_1", "task_2"]],
            completed_count=1,
            iteration_count=1,
        )

        data = state.to_dict()

        assert data["phase"] == "executing"
        assert data["parallel_groups"] == [["task_1", "task_2"]]

        restored = CoordinationState.from_dict(data)

        assert restored.phase == CoordinationPhase.EXECUTING
        assert restored.completed_count == 1


class TestWorkerResult:
    """Tests for WorkerResult class."""

    def test_create_success_result(self):
        """Test creating a successful result."""
        result = WorkerResult(
            worker_id="coder_001",
            task_id="task_001",
            success=True,
            output="Code generated successfully",
        )

        assert result.success is True
        assert result.error is None
        assert result.output == "Code generated successfully"

    def test_create_failure_result(self):
        """Test creating a failure result."""
        result = WorkerResult(
            worker_id="coder_001",
            task_id="task_001",
            success=False,
            error="Failed to generate code",
        )

        assert result.success is False
        assert result.error == "Failed to generate code"

    def test_serialization(self):
        """Test serialization."""
        result = WorkerResult(
            worker_id="coder_001",
            task_id="task_001",
            success=True,
            output="Done",
            tool_calls=[{"tool": "write", "args": {"path": "test.py"}}],
            execution_time_ms=1500,
        )

        data = result.to_dict()

        assert data["worker_id"] == "coder_001"
        assert data["success"] is True
        assert len(data["tool_calls"]) == 1


class TestTaskPlan:
    """Tests for TaskPlan class."""

    def test_get_ready_tasks(self):
        """Test getting tasks ready for execution."""
        task1 = SubTask(
            task_id="task_1",
            task_type=TaskType.CODER,
            description="First task",
            dependencies=[],
        )
        task2 = SubTask(
            task_id="task_2",
            task_type=TaskType.CODER,
            description="Second task",
            dependencies=["task_1"],
        )
        task3 = SubTask(
            task_id="task_3",
            task_type=TaskType.CODER,
            description="Third task",
            dependencies=[],
        )

        parent = ParentTask(
            task_id="parent_1",
            original_request="Do something",
        )

        plan = TaskPlan(
            plan_id="plan_1",
            parent_task=parent,
            subtasks=[task1, task2, task3],
        )

        # Initially, task1 and task3 should be ready
        ready = plan.get_ready_tasks(set())
        ready_ids = [t.task_id for t in ready]

        assert "task_1" in ready_ids
        assert "task_3" in ready_ids
        assert "task_2" not in ready_ids

        # After task_1 completes, task_2 should be ready
        task1.status = TaskStatus.COMPLETED
        ready = plan.get_ready_tasks({"task_1"})
        ready_ids = [t.task_id for t in ready]

        assert "task_2" in ready_ids


class TestMultiAgentState:
    """Tests for MultiAgentState class."""

    def test_create_initial_state(self):
        """Test creating initial multi-agent state."""
        state = MultiAgentState.create_initial(
            user_id="test_user",
            memory_context="Test context",
        )

        assert state["user_id"] == "test_user"
        assert state["memory_context"] == "Test context"
        assert state["messages"] == []
        assert state["todos"] == []
        assert state["subtasks"] == []
        assert state["parent_task"] is None
        assert isinstance(state["coordination"], CoordinationState)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
