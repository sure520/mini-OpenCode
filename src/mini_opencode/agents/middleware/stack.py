"""Middleware stack assembly — aligned with deepagents `_apply_custom_middleware`.

Assembly follows a three-segment structure:

    Base layer (core middleware)
      ↓ custom middleware (replace same-name in place / append at end)
    Tail layer (policy & safety middleware)

Custom middleware is merged by class name (`type(mw).__name__`): a matching
name replaces the core middleware in its original position; otherwise the
middleware is appended after the core list (before the tail layer). No numeric
priority ordering is used.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import structlog
from langchain.agents.middleware.types import AgentMiddleware

logger = structlog.get_logger()


def build_middleware_stack(
    core_mws: Sequence[AgentMiddleware],
    custom_mws: Sequence[AgentMiddleware] = (),
    tail_mws: Sequence[AgentMiddleware] = (),
) -> list[AgentMiddleware]:
    """Assemble the middleware stack from core, custom and tail segments.

    Args:
        core_mws: Base-layer infrastructure middleware, in fixed order.
        custom_mws: User-provided middleware. Same-name entries replace the
            core middleware in place; new names are appended after core.
        tail_mws: Tail-layer policy/safety middleware, always last.

    Returns:
        The assembled middleware list.
    """
    result: list[AgentMiddleware] = list(core_mws)
    for mw in custom_mws:
        name = type(mw).__name__
        replaced = False
        for idx, existing in enumerate(result):
            if type(existing).__name__ == name:
                result[idx] = mw
                replaced = True
                break
        if not replaced:
            result.append(mw)
    result.extend(tail_mws)
    return result


def collect_middleware_tools(middleware: Sequence[AgentMiddleware]) -> list[Any]:
    """Collect tools contributed by middleware via the native `tools` attribute."""
    tools: list[Any] = []
    for mw in middleware:
        contributed = getattr(mw, "tools", None)
        if contributed:
            tools.extend(contributed)
    return tools


# ====================================================================
# 增量生命周期钩子（P2 T2.1 — mini-OpenCode 自主设计）
#
# 工具拦截已由 LangChain 标准 AgentMiddleware.awrap_tool_call 提供
# （ToolGuardMiddleware / ToolResultOffloadMiddleware 已在使用），此处
# 仅补充错误与上下文溢出两个增量钩子点，中间件通过 duck-typing
# 选择性覆写（未覆写则不参与分发）。
# ====================================================================


async def dispatch_on_error(
    middleware: Sequence[AgentMiddleware],
    error: Exception,
    context: dict[str, Any],
) -> None:
    """依次调用所有实现了 ``on_error`` 的中间件。

    分发容错：单个钩子抛出不中断其余钩子。
    """
    for mw in middleware:
        handler = getattr(mw, "on_error", None)
        if handler is None:
            continue
        try:
            await handler(error, context)
        except Exception:  # noqa: BLE001 — 钩子失败不得阳断分发
            logger.warning("middleware_on_error_failed", middleware=type(mw).__name__)


async def dispatch_on_context_overflow(
    middleware: Sequence[AgentMiddleware],
    token_count: int,
    limit: int,
) -> None:
    """依次调用所有实现了 ``on_context_overflow`` 的中间件。"""
    for mw in middleware:
        handler = getattr(mw, "on_context_overflow", None)
        if handler is None:
            continue
        try:
            await handler(token_count, limit)
        except Exception:  # noqa: BLE001
            logger.warning(
                "middleware_on_context_overflow_failed", middleware=type(mw).__name__
            )
