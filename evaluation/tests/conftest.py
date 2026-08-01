"""Pytest configuration for the evaluation test suite.

L1 offline runs (``pytest evaluation/tests/ -q``) must not require a model or
network (plan §8.1). Tests marked ``integration`` / ``langsmith`` hit live
services (LangSmith, real LLMs) and are therefore skipped unless explicitly
enabled via ``RUN_INTEGRATION=1``.
"""

from __future__ import annotations

import os

import pytest

_RUN_INTEGRATION = os.environ.get("RUN_INTEGRATION") == "1"
_SKIP_MARKERS = ("integration", "langsmith")


def pytest_collection_modifyitems(config, items):  # noqa: ARG001
    """Skip live-service tests during offline L1 runs."""
    if _RUN_INTEGRATION:
        return
    skip = pytest.mark.skip(reason="offline L1 run; set RUN_INTEGRATION=1 to enable")
    for item in items:
        if any(item.get_closest_marker(m) for m in _SKIP_MARKERS):
            item.add_marker(skip)
