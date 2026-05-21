"""Global ID type definitions — single source of truth for all domain IDs.

Provides semantic type aliases for bare ``str`` IDs so that IDE/mypy can
distinguish different ID kinds, plus centralised ID generation functions
that replace scattered ``str(uuid.uuid4())`` and ``strftime`` calls.
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

# ---- Domain ID types ----
# These are plain ``str`` at runtime (zero overhead) but carry semantic
# meaning for type-checking and readability.

SessionId = str   # LangGraph thread_id alias, unified naming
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
    """Timestamp-format session ID (compatible with existing ``%Y%m%d_%H%M%S``)."""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def generate_memory_id() -> MemoryId:
    """UUID4-format memory ID."""
    return str(uuid4())


def generate_sandbox_id() -> SandboxId:
    """12-char short UUID sandbox ID (compatible with docker_executor truncation)."""
    return str(uuid4())[:12]


def generate_task_id() -> TaskId:
    """UUID4-format task ID."""
    return str(uuid4())


def generate_plan_id() -> PlanId:
    """UUID4-format plan ID."""
    return str(uuid4())


def generate_worker_id() -> WorkerId:
    """UUID4-format worker ID."""
    return str(uuid4())
