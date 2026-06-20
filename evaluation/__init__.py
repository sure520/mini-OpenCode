"""External evaluation toolkit for mini-OpenCode.

This package is a standalone evaluation harness that depends on
``mini_opencode`` (the production package) but is NOT part of it.
The dependency direction is one-way::

    evaluation/  ──depends on──→  mini_opencode/

Public API re-exports the core domain models for convenience.
"""

from evaluation.models import (
    ABTestResult,
    EvalResult,
    EvalSuiteResult,
    RubricItem,
    RuleCheck,
    TaskDefinition,
    TaskResult,
)

__all__ = [
    "TaskDefinition",
    "TaskResult",
    "ABTestResult",
    "EvalResult",
    "EvalSuiteResult",
    "RubricItem",
    "RuleCheck",
]
