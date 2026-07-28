"""Tests for AgentProfile / AgentSession (Phase 0 foundation)."""

from __future__ import annotations

from mini_opencode.agents.profile import (
    PROFILES,
    AgentProfile,
    ContextConfig,
    RetrievalConfig,
    get_profile,
)


def test_get_profile_known_names() -> None:
    """Known profile names resolve to the matching profile."""
    assert get_profile("coding").name == "coding"
    assert get_profile("debugger").name == "debugger"
    assert get_profile("tester").name == "tester"
    assert get_profile("manager").name == "manager"


def test_debugger_profile_excludes_write() -> None:
    """The debugger profile must not carry the write tool."""
    debugger = get_profile("debugger")
    assert "write" not in debugger.tool_names
    assert "edit" in debugger.tool_names
    assert "read" in debugger.tool_names


def test_unknown_profile_falls_back_to_coding() -> None:
    """Unknown names fall back to the coding profile."""
    assert get_profile("does-not-exist").name == "coding"


def test_profile_defaults() -> None:
    """Profiles carry sane default policies."""
    coding = get_profile("coding")
    assert coding.permission_mode == "ask_sensitive"
    assert coding.max_subagent_depth == 1
    assert coding.reflection_enabled is True
    assert isinstance(coding.retrieval, RetrievalConfig)
    assert isinstance(coding.context, ContextConfig)
    # Manager profile disables reflection.
    assert get_profile("manager").reflection_enabled is False


def test_profiles_are_frozen() -> None:
    """AgentProfile is immutable (static template)."""
    coding = get_profile("coding")
    try:
        coding.name = "mutated"  # type: ignore[misc]
    except Exception:
        return
    raise AssertionError("AgentProfile should be frozen/immutable")


def test_all_profiles_registered() -> None:
    """The registry exposes the four expected profiles."""
    assert set(PROFILES) == {"coding", "debugger", "tester", "manager"}
    for prof in PROFILES.values():
        assert isinstance(prof, AgentProfile)
        assert prof.tool_names  # non-empty
