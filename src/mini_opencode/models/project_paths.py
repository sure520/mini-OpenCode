"""Project-scoped path management — single source of truth for all storage paths.

Defines the canonical directory layout under ``~/.mini-opencode/``::

    ~/.mini-opencode/
    ├── sessions/                        ← data-type layer
    │   └── {project_slug}/             ← project isolation layer
    │       ├── checkpoints.db          ← LangGraph checkpoint (per-project)
    │       ├── last_session.txt        ← last session marker
    │       └── history/               ← JSON session archives
    └── logs/                           ← data-type layer
        └── {project_slug}/             ← project isolation layer
            ├── app_20260521.log
            └── agent_20260521.log

Design principles:
1. **Top-level by data type** (sessions / logs) — different data lifecycles
2. **Second-level by project** — complete isolation, no cross-contamination
3. **Zero global fallback** — every path is project-scoped, no ambiguity
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .ids import ProjectSlug, generate_project_slug


# The global application storage root
APP_HOME = Path.home() / ".mini-opencode"


@dataclass(frozen=True)
class ProjectPaths:
    """Immutable, project-scoped storage paths.

    Construct via ``ProjectPaths.from_root(project_root)`` to auto-compute
    the project slug and all derived paths.

    Attributes:
        project_root: Absolute path to the project root directory.
        slug: The project identifier (``{hash8}_{dirname}`` format).
        sessions_dir: ``~/.mini-opencode/sessions/{slug}/``
        checkpoints_db: ``{sessions_dir}/checkpoints.db``
        last_session_file: ``{sessions_dir}/last_session.txt``
        history_dir: ``{sessions_dir}/history/``
        archive_dir: ``{sessions_dir}/history/archive/``
        logs_dir: ``~/.mini-opencode/logs/{slug}/``
    """

    project_root: Path
    slug: ProjectSlug
    sessions_dir: Path
    checkpoints_db: Path
    last_session_file: Path
    history_dir: Path
    archive_dir: Path
    logs_dir: Path

    @classmethod
    def from_root(cls, project_root: str | Path) -> ProjectPaths:
        """Create ProjectPaths from a project root directory.

        Args:
            project_root: Absolute path to the project root.

        Returns:
            A fully-resolved ProjectPaths instance.
        """
        root = Path(project_root).resolve()
        slug = generate_project_slug(root)
        sessions_dir = APP_HOME / "sessions" / slug
        return cls(
            project_root=root,
            slug=slug,
            sessions_dir=sessions_dir,
            checkpoints_db=sessions_dir / "checkpoints.db",
            last_session_file=sessions_dir / "last_session.txt",
            history_dir=sessions_dir / "history",
            archive_dir=sessions_dir / "history" / "archive",
            logs_dir=APP_HOME / "logs" / slug,
        )

    def ensure_dirs(self) -> None:
        """Create all storage directories if they don't exist."""
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        self.history_dir.mkdir(parents=True, exist_ok=True)
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
