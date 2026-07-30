"""Model / agent-mode switching, extracted from AgentController (P3 T3.1).

将模式切换（single↔subagents）与运行时换模型逻辑从庞大的 ``AgentController``
中拆出为独立委托类。``ModelSwitcher`` 通过 duck-typing 操作宿主控制器的属性，
因此可用桩控制器独立单测，而无需启动 Textual 运行时。
"""

from __future__ import annotations

from typing import Any, Protocol

from mini_opencode.agents import create_coding_agent
from mini_opencode.agents.subagents import SubagentsWorkflowRunner
from mini_opencode.config import get_config_section, set_active_chat_model, set_agent_mode


class _ControllerCtx(Protocol):
    """The subset of AgentController state ModelSwitcher reads/writes."""

    is_generating: bool
    _mode: str
    _subagents_runner: SubagentsWorkflowRunner | None
    _coding_agent: Any
    _mcp_tools: list[Any]
    _memory_service: Any
    _tiered_memory: Any
    _session: Any
    _log: Any

    def _conv(self) -> Any: ...


def _max_fix_iterations() -> int:
    """Read ``workflow.max_fix_iterations`` from config, defaulting to 3."""
    value = get_config_section(["workflow", "max_fix_iterations"])
    return value if isinstance(value, int) else 3


class ModelSwitcher:
    """Encapsulates agent-mode toggling and runtime model switching."""

    def __init__(self, ctx: _ControllerCtx) -> None:
        self._ctx = ctx

    def toggle_mode(self) -> str:
        """Toggle between single-agent and subagents mode.

        Returns the new mode, or an error message when switching is not allowed.
        """
        ctx = self._ctx
        if ctx.is_generating:
            return "Cannot switch mode while agent is running."

        workflow_enabled = get_config_section(["workflow", "enabled"])
        if not (isinstance(workflow_enabled, bool) and workflow_enabled):
            return "Workflow mode is not enabled in config. Set workflow.enabled: true."

        old_mode = ctx._mode
        ctx._mode = "subagents" if ctx._mode == "single" else "single"
        ctx._log.info("mode_toggled", from_mode=old_mode, to_mode=ctx._mode)
        return ctx._mode

    def switch_agent_mode(self, mode: str) -> str:
        """Switch the active agent mode and persist it to config.yaml."""
        ctx = self._ctx
        if ctx.is_generating:
            return "Cannot switch mode while agent is running."
        if mode not in ("single", "subagents"):
            return f"Invalid mode: {mode!r}"

        try:
            set_agent_mode(mode)
        except Exception as e:  # noqa: BLE001 — surface persist error to user
            return f"Failed to persist mode: {e}"

        try:
            if mode == "subagents" and ctx._subagents_runner is None:
                ctx._subagents_runner = SubagentsWorkflowRunner(
                    max_iterations=_max_fix_iterations(),
                    checkpointer=ctx._session.checkpointer,
                )
        except Exception as e:  # noqa: BLE001
            return f"Failed to initialize {mode} runner: {e}"

        ctx._mode = mode
        ctx._log.info("agent_mode_switched", mode=mode)
        ctx._conv().add_shell_result(f"[Agent mode switched to: {mode}]")
        return mode

    def switch_chat_model(self, profile_name: str) -> str:
        """Activate the given profile and rebuild the coding agent in-place."""
        ctx = self._ctx
        if ctx.is_generating:
            return "Cannot switch model while agent is running."
        try:
            activated = set_active_chat_model(profile_name)
        except KeyError:
            return f"Model profile not found: {profile_name!r}"
        except Exception as e:  # noqa: BLE001
            return f"Failed to persist model switch: {e}"

        try:
            ctx._coding_agent = create_coding_agent(
                plugin_tools=ctx._mcp_tools,
                checkpointer=ctx._session.checkpointer,
                memory_service=ctx._memory_service,
                session_manager=ctx._session,
            )
            ctx._subagents_runner = None
            if ctx._mode == "subagents":
                ctx._subagents_runner = SubagentsWorkflowRunner(
                    max_iterations=_max_fix_iterations(),
                    checkpointer=ctx._session.checkpointer,
                )
        except Exception as e:  # noqa: BLE001
            return f"Model activated in config but agent rebuild failed: {e}"

        model_name = activated.get("model", profile_name)
        ctx._conv().add_shell_result(
            f"[Chat model switched to: {profile_name} ({model_name})]"
        )
        ctx._log.info("chat_model_switched", profile=profile_name, model=model_name)
        return profile_name
