"""Tests for the tool intent classifier (Phase 1.1)."""

from __future__ import annotations

from mini_opencode.agents.intent.tool_intent import ToolIntentClassifier
from mini_opencode.tools.mcp.security_policy import RiskLevel


def _clf() -> ToolIntentClassifier:
    return ToolIntentClassifier()


def test_read_is_safe() -> None:
    """A plain read is classified safe/LOW."""
    d = _clf().classify("read", {"file_path": "/tmp/a.py"})
    assert d.category == "safe"
    assert d.risk is RiskLevel.LOW
    assert d.matched_pattern is None


def test_ls_and_grep_are_safe() -> None:
    """Read-only navigation tools are safe."""
    assert _clf().classify("ls", {"path": "/tmp"}).category == "safe"
    assert _clf().classify("grep", {"pattern": "foo"}).category == "safe"
    assert _clf().classify("tree", {"path": "/tmp"}).category == "safe"


def test_write_and_edit_are_sensitive() -> None:
    """Write/edit map to the sensitive category."""
    assert _clf().classify("write", {"file_path": "/tmp/a", "content": "x"}).category == "sensitive"
    assert _clf().classify("edit", {"file_path": "/tmp/a"}).category == "sensitive"


def test_bash_is_dangerous_by_permission() -> None:
    """bash is dangerous (EXECUTE) even for a benign command."""
    d = _clf().classify("bash", {"command": "ls -la"})
    assert d.category == "dangerous"


def test_destructive_command_matches_pattern() -> None:
    """A destructive command escalates to dangerous with a matched pattern."""
    d = _clf().classify("bash", {"command": "rm -rf /"})
    assert d.category == "dangerous"
    assert d.matched_pattern is not None
    assert d.risk is RiskLevel.CRITICAL


def test_critical_patterns_detected() -> None:
    """Known catastrophic commands are flagged CRITICAL."""
    for cmd in ("mkfs.ext4 /dev/sda", "dd if=/dev/zero of=/dev/sda"):
        d = _clf().classify("bash", {"command": cmd})
        assert d.risk is RiskLevel.CRITICAL
        assert d.matched_pattern is not None


def test_unknown_tool_is_sensitive() -> None:
    """Unknown tools default to sensitive (conservative)."""
    d = _clf().classify("some_new_tool", {"x": 1})
    assert d.category == "sensitive"
    assert d.risk is RiskLevel.MEDIUM
