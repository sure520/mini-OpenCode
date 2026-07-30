"""P3 T3.1 ModelSwitcher 单元测试（桩控制器，无需 Textual 运行时）。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from mini_opencode.cli.controllers.model_switcher import ModelSwitcher


class _StubConv:
    def __init__(self) -> None:
        self.shell_results: list[str] = []

    def add_shell_result(self, text: str) -> None:
        self.shell_results.append(text)


def _make_ctx(*, mode: str = "single", generating: bool = False) -> SimpleNamespace:
    conv = _StubConv()
    ctx = SimpleNamespace(
        is_generating=generating,
        _mode=mode,
        _subagents_runner=None,
        _coding_agent=object(),
        _mcp_tools=[],
        _memory_service=None,
        _tiered_memory=None,
        _session=SimpleNamespace(checkpointer=MagicMock()),
        _log=MagicMock(),
    )
    ctx._conv = lambda: conv
    ctx._conv_obj = conv
    return ctx


class TestToggleMode:
    def test_blocked_while_generating(self) -> None:
        ctx = _make_ctx(generating=True)
        assert "Cannot switch" in ModelSwitcher(ctx).toggle_mode()
        assert ctx._mode == "single"

    def test_blocked_when_workflow_disabled(self) -> None:
        ctx = _make_ctx()
        with patch(
            "mini_opencode.cli.controllers.model_switcher.get_config_section",
            return_value=False,
        ):
            assert "not enabled" in ModelSwitcher(ctx).toggle_mode()
        assert ctx._mode == "single"

    def test_toggle_single_to_subagents(self) -> None:
        ctx = _make_ctx(mode="single")
        with patch(
            "mini_opencode.cli.controllers.model_switcher.get_config_section",
            return_value=True,
        ):
            assert ModelSwitcher(ctx).toggle_mode() == "subagents"
        assert ctx._mode == "subagents"

    def test_toggle_subagents_to_single(self) -> None:
        ctx = _make_ctx(mode="subagents")
        with patch(
            "mini_opencode.cli.controllers.model_switcher.get_config_section",
            return_value=True,
        ):
            assert ModelSwitcher(ctx).toggle_mode() == "single"


class TestSwitchAgentMode:
    def test_blocked_while_generating(self) -> None:
        ctx = _make_ctx(generating=True)
        assert "Cannot switch" in ModelSwitcher(ctx).switch_agent_mode("subagents")

    def test_invalid_mode_rejected(self) -> None:
        ctx = _make_ctx()
        assert "Invalid mode" in ModelSwitcher(ctx).switch_agent_mode("bogus")

    def test_persist_failure_surfaced(self) -> None:
        ctx = _make_ctx()
        with patch(
            "mini_opencode.cli.controllers.model_switcher.set_agent_mode",
            side_effect=RuntimeError("disk full"),
        ):
            result = ModelSwitcher(ctx).switch_agent_mode("single")
        assert "Failed to persist mode" in result

    def test_switch_to_single_success(self) -> None:
        ctx = _make_ctx(mode="subagents")
        with (
            patch("mini_opencode.cli.controllers.model_switcher.set_agent_mode"),
            patch(
                "mini_opencode.cli.controllers.model_switcher.get_config_section",
                return_value=3,
            ),
        ):
            assert ModelSwitcher(ctx).switch_agent_mode("single") == "single"
        assert ctx._mode == "single"
        assert any("switched to: single" in s for s in ctx._conv_obj.shell_results)

    def test_switch_to_subagents_initializes_runner(self) -> None:
        ctx = _make_ctx(mode="single")
        with (
            patch("mini_opencode.cli.controllers.model_switcher.set_agent_mode"),
            patch(
                "mini_opencode.cli.controllers.model_switcher.get_config_section",
                return_value=3,
            ),
            patch(
                "mini_opencode.cli.controllers.model_switcher.SubagentsWorkflowRunner",
                return_value=MagicMock(),
            ) as runner_cls,
        ):
            assert ModelSwitcher(ctx).switch_agent_mode("subagents") == "subagents"
        runner_cls.assert_called_once()
        assert ctx._subagents_runner is not None


class TestSwitchChatModel:
    def test_blocked_while_generating(self) -> None:
        ctx = _make_ctx(generating=True)
        assert "Cannot switch" in ModelSwitcher(ctx).switch_chat_model("gpt")

    def test_unknown_profile(self) -> None:
        ctx = _make_ctx()
        with patch(
            "mini_opencode.cli.controllers.model_switcher.set_active_chat_model",
            side_effect=KeyError("gpt"),
        ):
            assert "not found" in ModelSwitcher(ctx).switch_chat_model("gpt")

    def test_rebuild_success(self) -> None:
        ctx = _make_ctx()
        rebuilt = object()
        with (
            patch(
                "mini_opencode.cli.controllers.model_switcher.set_active_chat_model",
                return_value={"model": "deepseek-chat"},
            ),
            patch(
                "mini_opencode.cli.controllers.model_switcher.create_coding_agent",
                return_value=rebuilt,
            ),
            patch(
                "mini_opencode.cli.controllers.model_switcher.get_config_section",
                return_value=3,
            ),
        ):
            assert ModelSwitcher(ctx).switch_chat_model("prof") == "prof"
        assert ctx._coding_agent is rebuilt
        assert any("deepseek-chat" in s for s in ctx._conv_obj.shell_results)

    def test_rebuild_failure_surfaced(self) -> None:
        ctx = _make_ctx()
        with (
            patch(
                "mini_opencode.cli.controllers.model_switcher.set_active_chat_model",
                return_value={"model": "x"},
            ),
            patch(
                "mini_opencode.cli.controllers.model_switcher.create_coding_agent",
                side_effect=RuntimeError("boom"),
            ),
        ):
            result = ModelSwitcher(ctx).switch_chat_model("prof")
        assert "agent rebuild failed" in result
