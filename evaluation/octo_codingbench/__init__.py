"""OctoCodingBench evaluation package.

OctoCodingBench evaluates coding agents on process compliance — whether the
agent follows system prompt constraints, tool usage policies, project-level
conventions, and task-specific requirements.

Components:
    - models: Data models for tasks, checks, and results
    - dataset: JSONL loader and subset selector
    - docker_manager: Docker container lifecycle management
    - checklist_evaluator: LLM Judge for checklist-based evaluation
    - runner: End-to-end evaluation pipeline orchestrator
"""

from evaluation.octo_codingbench.models import (
    CheckResult,
    ChecklistCategory,
    ChecklistCheck,
    OctoCodingBenchResult,
    OctoCodingBenchSuiteResult,
    OctoCodingBenchTask,
)
from evaluation.octo_codingbench.docker_manager import DockerManager

__all__ = [
    "OctoCodingBenchTask",
    "OctoCodingBenchResult",
    "OctoCodingBenchSuiteResult",
    "ChecklistCategory",
    "ChecklistCheck",
    "CheckResult",
    "DockerManager",
]
