"""Tests for models/project_paths.py — project-scoped storage paths."""

import tempfile
from pathlib import Path

from mini_opencode.models.project_paths import APP_HOME, ProjectPaths


class TestProjectPaths:
    """Tests for ProjectPaths data model."""

    def test_from_root_generates_slug(self) -> None:
        paths = ProjectPaths.from_root("/home/user/my-project")
        assert paths.slug.endswith("_my-project")
        assert len(paths.slug.split("_")[0]) == 8  # hash8

    def test_sessions_dir_under_sessions(self) -> None:
        paths = ProjectPaths.from_root("/home/user/my-project")
        assert paths.sessions_dir == APP_HOME / "sessions" / paths.slug

    def test_checkpoints_db_under_sessions_dir(self) -> None:
        paths = ProjectPaths.from_root("/home/user/my-project")
        assert paths.checkpoints_db == paths.sessions_dir / "checkpoints.db"

    def test_last_session_file_under_sessions_dir(self) -> None:
        paths = ProjectPaths.from_root("/home/user/my-project")
        assert paths.last_session_file == paths.sessions_dir / "last_session.txt"

    def test_history_dir_under_sessions_dir(self) -> None:
        paths = ProjectPaths.from_root("/home/user/my-project")
        assert paths.history_dir == paths.sessions_dir / "history"

    def test_logs_dir_under_logs(self) -> None:
        paths = ProjectPaths.from_root("/home/user/my-project")
        assert paths.logs_dir == APP_HOME / "logs" / paths.slug

    def test_different_projects_different_sessions_dirs(self) -> None:
        paths_a = ProjectPaths.from_root("/home/user/project-a")
        paths_b = ProjectPaths.from_root("/home/user/project-b")
        assert paths_a.sessions_dir != paths_b.sessions_dir
        assert paths_a.checkpoints_db != paths_b.checkpoints_db
        assert paths_a.logs_dir != paths_b.logs_dir

    def test_same_project_same_paths(self) -> None:
        paths1 = ProjectPaths.from_root("/home/user/my-project")
        paths2 = ProjectPaths.from_root("/home/user/my-project")
        assert paths1.sessions_dir == paths2.sessions_dir
        assert paths1.checkpoints_db == paths2.checkpoints_db

    def test_frozen_immutability(self) -> None:
        paths = ProjectPaths.from_root("/home/user/my-project")
        try:
            paths.slug = "hacked"  # type: ignore[misc]
            assert False, "Should raise FrozenInstanceError"
        except AttributeError:
            pass

    def test_ensure_dirs_creates_directories(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            # Override APP_HOME for test isolation
            import mini_opencode.models.project_paths as mod
            original = mod.APP_HOME
            mod.APP_HOME = Path(tmpdir) / ".mini-opencode"
            try:
                paths = ProjectPaths.from_root("/home/user/test-project")
                paths.ensure_dirs()
                assert paths.sessions_dir.exists()
                assert paths.history_dir.exists()
                assert paths.logs_dir.exists()
            finally:
                mod.APP_HOME = original
