"""Tests for the request intent router (Phase 1.3)."""

from __future__ import annotations

from mini_opencode.agents.intent.request_router import RequestIntentRouter


def _route(text: str):
    return RequestIntentRouter().route(text)


def test_debugger_routing() -> None:
    """Distress/error phrasing routes to the debugger profile."""
    assert _route("这个函数报错了，traceback 如下").profile_name == "debugger"
    assert _route("fix the exception in parser").profile_name == "debugger"


def test_tester_routing() -> None:
    """Test-oriented phrasing routes to the tester profile."""
    assert _route("帮我跑一下 pytest 单测").profile_name == "tester"
    assert _route("write coverage tests for this module").profile_name == "tester"


def test_planning_routing() -> None:
    """Refactor / multi-file work flags planning and uses the manager profile."""
    d = _route("重构整个检索模块，涉及多文件")
    assert d.need_planning is True
    assert d.profile_name == "manager"


def test_refactor_english_needs_planning() -> None:
    """English refactor phrasing also flags planning."""
    d = _route("refactor the architecture across multiple files")
    assert d.need_planning is True


def test_plain_coding_default() -> None:
    """A plain coding request defaults to coding, no planning."""
    d = _route("给这个函数加一个参数")
    assert d.profile_name == "coding"
    assert d.need_planning is False


def test_debugger_takes_priority_over_planning() -> None:
    """When both debug + planning keywords appear, debugger wins but planning stays flagged."""
    d = _route("重构后报错了，需要修复")
    assert d.profile_name == "debugger"
    assert d.need_planning is True


def test_suggested_subagents_include_planner_when_planning() -> None:
    """Planning tasks suggest the PLANNER subagent first."""
    d = _route("从零设计一个端到端的检索系统")
    assert "PLANNER" in d.suggested_subagents


def test_router_accuracy_on_labeled_samples() -> None:
    """Rule-based routing accuracy on a small labeled set should be >= 0.85."""
    samples = [
        ("修复登录报错", "debugger"),
        ("traceback 定位问题", "debugger"),
        ("跑 pytest 验证", "tester"),
        ("补充单测覆盖率", "tester"),
        ("重构多文件模块", "manager"),
        ("从零设计架构", "manager"),
        ("给函数加日志", "coding"),
        ("实现一个小工具函数", "coding"),
        ("调试这个崩溃", "debugger"),
        ("为模块写测试", "tester"),
    ]
    correct = sum(1 for text, gold in samples if _route(text).profile_name == gold)
    assert correct / len(samples) >= 0.85


def test_empty_input_is_safe() -> None:
    """Empty input degrades to the coding profile without error."""
    d = _route("")
    assert d.profile_name == "coding"
    assert d.source == "rule"
