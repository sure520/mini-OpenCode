"""Tests for models/ids.py — ID type system and generation functions."""

import re

from mini_opencode.models.ids import (
    Mem0Id,
    MemoryId,
    PlanId,
    ProjectSlug,
    SandboxId,
    SessionId,
    TaskId,
    UserId,
    VectorId,
    WorkerId,
    generate_memory_id,
    generate_plan_id,
    generate_project_slug,
    generate_sandbox_id,
    generate_session_id,
    generate_task_id,
    generate_worker_id,
)


class TestSessionIdGeneration:
    """Tests for generate_session_id()."""

    def test_format_is_timestamp(self) -> None:
        sid = generate_session_id()
        assert re.match(r"^\d{8}_\d{6}$", sid), f"Unexpected format: {sid}"

    def test_returns_session_id_type(self) -> None:
        sid = generate_session_id()
        assert isinstance(sid, str)  # SessionId is str at runtime


class TestMemoryIdGeneration:
    """Tests for generate_memory_id()."""

    def test_format_is_uuid4(self) -> None:
        mid = generate_memory_id()
        # UUID4 format: 8-4-4-4-12 hex chars
        assert re.match(
            r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", mid
        ), f"Unexpected format: {mid}"

    def test_uniqueness(self) -> None:
        ids = {generate_memory_id() for _ in range(100)}
        assert len(ids) == 100, "Generated IDs should be unique"


class TestSandboxIdGeneration:
    """Tests for generate_sandbox_id()."""

    def test_format_is_12_chars(self) -> None:
        sid = generate_sandbox_id()
        assert len(sid) == 12, f"Expected 12 chars, got {len(sid)}: {sid}"

    def test_uniqueness(self) -> None:
        ids = {generate_sandbox_id() for _ in range(100)}
        assert len(ids) == 100, "Generated sandbox IDs should be unique"


class TestTaskIdGeneration:
    """Tests for generate_task_id()."""

    def test_format_is_uuid4(self) -> None:
        tid = generate_task_id()
        assert re.match(
            r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", tid
        )


class TestPlanIdGeneration:
    """Tests for generate_plan_id()."""

    def test_format_is_uuid4(self) -> None:
        pid = generate_plan_id()
        assert re.match(
            r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", pid
        )


class TestWorkerIdGeneration:
    """Tests for generate_worker_id()."""

    def test_format_is_uuid4(self) -> None:
        wid = generate_worker_id()
        assert re.match(
            r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", wid
        )


class TestProjectSlugGeneration:
    """Tests for generate_project_slug()."""

    def test_format_is_hash8_dirname(self) -> None:
        from pathlib import Path
        slug = generate_project_slug(Path("/home/user/my-project"))
        assert re.match(r"^[0-9a-f]{8}_.+$", slug), f"Unexpected format: {slug}"

    def test_deterministic(self) -> None:
        """Same path always produces the same slug."""
        from pathlib import Path
        slug1 = generate_project_slug(Path("/home/user/my-project"))
        slug2 = generate_project_slug(Path("/home/user/my-project"))
        assert slug1 == slug2

    def test_different_paths_different_slugs(self) -> None:
        from pathlib import Path
        slug_a = generate_project_slug(Path("/home/user/project-a"))
        slug_b = generate_project_slug(Path("/home/user/project-b"))
        assert slug_a != slug_b

    def test_returns_project_slug_type(self) -> None:
        from pathlib import Path
        slug = generate_project_slug(Path("/tmp/test"))
        assert isinstance(slug, str)  # ProjectSlug is str at runtime
