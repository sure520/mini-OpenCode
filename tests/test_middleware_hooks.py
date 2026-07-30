"""P2 T2.1 中间件增量钩子测试：on_error / on_context_overflow 分发 + 现有 awrap_tool_call。"""

from __future__ import annotations

from langchain.agents.middleware.types import AgentMiddleware

from mini_opencode.agents.middleware import (
    MemoryMiddleware,
    ToolGuardMiddleware,
    ToolResultOffloadMiddleware,
    dispatch_on_context_overflow,
    dispatch_on_error,
)


class RecordingMiddleware(AgentMiddleware):
    def __init__(self) -> None:
        self.errors: list[tuple[Exception, dict]] = []
        self.overflows: list[tuple[int, int]] = []

    async def on_error(self, error: Exception, context: dict) -> None:
        self.errors.append((error, context))

    async def on_context_overflow(self, token_count: int, limit: int) -> None:
        self.overflows.append((token_count, limit))


class PlainMiddleware(AgentMiddleware):
    """No incremental hooks — must be skipped by dispatch."""


class RaisingMiddleware(AgentMiddleware):
    async def on_error(self, error: Exception, context: dict) -> None:
        raise RuntimeError("hook boom")

    async def on_context_overflow(self, token_count: int, limit: int) -> None:
        raise RuntimeError("hook boom")


class TestDispatchOnError:
    async def test_calls_implementers(self) -> None:
        mw = RecordingMiddleware()
        err = ValueError("bad")
        await dispatch_on_error([mw], err, {"turn": 1})
        assert mw.errors == [(err, {"turn": 1})]

    async def test_skips_non_implementers(self) -> None:
        plain = PlainMiddleware()
        await dispatch_on_error([plain], ValueError("x"), {})  # must not raise

    async def test_error_in_hook_isolated(self) -> None:
        recording = RecordingMiddleware()
        await dispatch_on_error([RaisingMiddleware(), recording], ValueError("e"), {})
        assert len(recording.errors) == 1  # 后续钩子仍被调用

    async def test_empty_middleware(self) -> None:
        await dispatch_on_error([], ValueError("x"), {})


class TestDispatchOnContextOverflow:
    async def test_calls_implementers(self) -> None:
        mw = RecordingMiddleware()
        await dispatch_on_context_overflow([mw], 9000, 10000)
        assert mw.overflows == [(9000, 10000)]

    async def test_skips_non_implementers(self) -> None:
        await dispatch_on_context_overflow([PlainMiddleware()], 1, 2)

    async def test_error_in_hook_isolated(self) -> None:
        recording = RecordingMiddleware()
        await dispatch_on_context_overflow([RaisingMiddleware(), recording], 5, 6)
        assert recording.overflows == [(5, 6)]

    async def test_multiple_ordered(self) -> None:
        a, b = RecordingMiddleware(), RecordingMiddleware()
        await dispatch_on_context_overflow([a, b], 100, 200)
        assert a.overflows == [(100, 200)]
        assert b.overflows == [(100, 200)]


class TestMemoryMiddlewareHook:
    async def test_memory_middleware_implements_overflow(self) -> None:
        from unittest.mock import MagicMock

        mw = MemoryMiddleware(memory_manager=MagicMock())
        # 不应抛出，且被 dispatch 识别为 implementer
        await dispatch_on_context_overflow([mw], 8000, 10000)
        assert hasattr(mw, "on_context_overflow")


class TestExistingWrapToolCall:
    """验证工具拦截已由现有 awrap_tool_call 提供，无需新增 before/after_tool_call。"""

    def test_tool_guard_uses_wrap_tool_call(self) -> None:
        assert (
            ToolGuardMiddleware.awrap_tool_call
            is not AgentMiddleware.awrap_tool_call
        )

    def test_tool_offload_uses_wrap_tool_call(self) -> None:
        assert (
            ToolResultOffloadMiddleware.awrap_tool_call
            is not AgentMiddleware.awrap_tool_call
        )
