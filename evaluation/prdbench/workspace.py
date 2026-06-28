"""Workspace management for PRDBench evaluation.

Each PRDBench task requires an isolated workspace where the agent writes code.
This module copies the task directory (src/, evaluation/) to a temporary
location so that the original dataset remains untouched.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import structlog

logger = structlog.get_logger(__name__)


class PRDWorkspace:
    """Manages isolated workspaces for PRDBench tasks.

    Lifecycle::

        ws = PRDWorkspace(base_dir="/tmp/prdbench_eval")
        workspace = ws.prepare(task_id=1, source_dir="D:/.../PRDBench/1")
        # agent works in workspace ...
        ws.cleanup(task_id=1)
    """

    def __init__(self, base_dir: str | Path) -> None:
        """Initialize workspace manager.

        Args:
            base_dir: Root directory for all workspaces.
        """
        self._base_dir = Path(base_dir)
        self._base_dir.mkdir(parents=True, exist_ok=True)

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    def get_workspace_path(self, task_id: int) -> Path:
        """Get the workspace directory for a given task ID.

        Args:
            task_id: PRDBench task ID (1–50).

        Returns:
            Absolute path to the workspace directory.
        """
        return self._base_dir / str(task_id)

    def prepare(
        self,
        task_id: int,
        source_dir: str | Path,
        evaluation_dir: str | Path | None = None,
    ) -> Path:
        """Prepare a fresh workspace by copying the task's source tree.

        Args:
            task_id: PRDBench task ID.
            source_dir: Path to the task's ``src/`` directory.
            evaluation_dir: Path to the task's ``evaluation/`` directory.
                If provided, it will be copied as ``evaluation/`` in workspace.

        Returns:
            Absolute path to the workspace directory.
        """
        workspace = self.get_workspace_path(task_id)

        # Clean existing workspace
        if workspace.exists():
            shutil.rmtree(workspace, ignore_errors=True)

        workspace.mkdir(parents=True, exist_ok=True)

        # Copy src/
        src_source = Path(source_dir)
        src_target = workspace / "src"
        if src_source.exists():
            shutil.copytree(src_source, src_target)

        # Copy evaluation/
        if evaluation_dir:
            eval_source = Path(evaluation_dir)
            eval_target = workspace / "evaluation"
            if eval_source.exists():
                shutil.copytree(eval_source, eval_target)

        # Create reports/ directory
        reports_dir = workspace / "reports"
        reports_dir.mkdir(exist_ok=True)

        logger.info(
            "prdbench.workspace_prepared",
            task_id=task_id,
            workspace=str(workspace),
        )
        return workspace

    def cleanup(self, task_id: int) -> None:
        """Remove a task's workspace.

        Args:
            task_id: PRDBench task ID.
        """
        workspace = self.get_workspace_path(task_id)
        if workspace.exists():
            shutil.rmtree(workspace, ignore_errors=True)
            logger.debug("prdbench.workspace_cleaned", task_id=task_id)

    def cleanup_all(self) -> None:
        """Remove all workspaces."""
        if self._base_dir.exists():
            shutil.rmtree(self._base_dir, ignore_errors=True)
            logger.info("prdbench.all_workspaces_cleaned")
