"""Global ID type definitions — the single source of truth for all domain IDs.

Uses type aliases to give semantic meaning to bare ``str`` values.
IDEs and type checkers can distinguish different ID types at edit time,
while runtime overhead is zero (they are just ``str``).

All ID generation functions are centralized here to eliminate scattered
``str(uuid.uuid4())`` and ``datetime.now().strftime(...)`` calls.
"""

import hashlib
from datetime import datetime
from pathlib import Path
from uuid import uuid4


# ---- Domain ID types ----

SessionId = str   # Alias for LangGraph thread_id, unified naming
ProjectSlug = str  # Project identifier for directory isolation (hash8_dirname format)
TaskId = str      # SubTask / WorkingMemory task identifier
MemoryId = str    # Internal memory entry identifier
Mem0Id = str      # Mem0 external storage ID
VectorId = str    # Vector store ID
WorkerId = str    # Multi-agent worker identifier
SandboxId = str   # Sandbox instance identifier
PlanId = str      # TaskPlan identifier
UserId = str      # User identifier


# ---- ID generation functions ----

def generate_session_id() -> SessionId:
    """Generate a timestamp-format session ID (compatible with existing ``%Y%m%d_%H%M%S``)."""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def generate_memory_id() -> MemoryId:
    """Generate a UUID4-format memory ID."""
    return str(uuid4())


def generate_sandbox_id() -> SandboxId:
    """Generate a 12-char short UUID sandbox ID (compatible with existing docker_executor truncation)."""
    return str(uuid4())[:12]


def generate_task_id() -> TaskId:
    """Generate a UUID4-format task ID."""
    return str(uuid4())


def generate_plan_id() -> PlanId:
    """Generate a UUID4-format plan ID."""
    return str(uuid4())


def generate_worker_id() -> WorkerId:
    """Generate a UUID4-format worker ID."""
    return str(uuid4())


def generate_project_slug(project_root: Path) -> ProjectSlug:
    """Generate a unique, human-readable project identifier from the project root path.

    Format: ``{hash8}_{dirname}``
    Example: ``a1b2c3d4_mini-OpenCode``

    This is the **sole** implementation — eliminates the previous duplicate
    definitions in ``cli/history.py`` and ``logging_config.py``.

    Args:
        project_root: Absolute path to the project root directory.

    Returns:
        A ProjectSlug suitable for use as a directory name.
    """
    resolved = str(project_root.resolve())
    hash_part = hashlib.md5(resolved.encode()).hexdigest()[:8]
    name_part = project_root.resolve().name
    return f"{hash_part}_{name_part}"
