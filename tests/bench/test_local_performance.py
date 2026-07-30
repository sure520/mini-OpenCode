"""P3 T3.3 本地性能基准测试。

仅覆盖可在本地稳定测量的指标；沙箱启动、复杂任务完成率等需完整 Agent 环路
或 Docker 的指标标注为 ☁️ 云端，不在此文件断言。阈值放宽以避免受限本地机器
上的抖动导致 flaky。运行报告见 ``docs/progress/dev-plan-P3-性能报告.md``。
"""

from __future__ import annotations

import time

from langchain_core.messages import AIMessage, HumanMessage

from mini_opencode.agents.middleware.stack import dispatch_on_context_overflow
from mini_opencode.backends import LocalBackend
from mini_opencode.services.memory.compressor import ContextCompressor


class _Timer:
    def __enter__(self) -> "_Timer":
        self._start = time.perf_counter()
        return self

    def __exit__(self, *args: object) -> None:
        self.elapsed = time.perf_counter() - self._start


class TestToolLatency:
    def test_local_backend_read_latency(self, tmp_path) -> None:
        """LocalBackend 读取延迟 — 本地目标 < 100ms（单文件）。"""
        backend = LocalBackend(str(tmp_path))
        path = str(tmp_path / "sample.py")
        backend.write_file_sync(path, ("x = 1\n" * 500).encode("utf-8"))

        # warm up
        backend.read_file_sync(path)
        with _Timer() as t:
            for _ in range(20):
                backend.read_file_sync(path)
        per_call = t.elapsed / 20
        assert per_call < 0.1, f"read latency {per_call * 1000:.1f}ms exceeds 100ms"

    def test_local_backend_write_latency(self, tmp_path) -> None:
        backend = LocalBackend(str(tmp_path))
        content = ("data\n" * 200).encode("utf-8")
        with _Timer() as t:
            for i in range(20):
                backend.write_file_sync(str(tmp_path / f"f{i}.txt"), content)
        per_call = t.elapsed / 20
        assert per_call < 0.1, f"write latency {per_call * 1000:.1f}ms exceeds 100ms"


class TestMiddlewareOverhead:
    async def test_dispatch_overhead_negligible(self) -> None:
        """增量钩子分发开销 — 空实现应远低于 50ms/turn。"""
        from langchain.agents.middleware.types import AgentMiddleware

        mws = [AgentMiddleware() for _ in range(6)]
        with _Timer() as t:
            for _ in range(50):
                await dispatch_on_context_overflow(mws, 1000, 2000)
        per_turn = t.elapsed / 50
        assert per_turn < 0.05, f"dispatch overhead {per_turn * 1000:.2f}ms exceeds 50ms"


class TestContextCompression:
    def test_token_estimation_speed(self) -> None:
        """token 估算是压缩判定的热路径，应快速完成。"""
        compressor = ContextCompressor(context_length=128_000)
        messages = []
        for i in range(50):
            messages.append(HumanMessage(content=f"question {i} " + "word " * 100))
            messages.append(AIMessage(content=f"answer {i} " + "token " * 100))

        with _Timer() as t:
            tokens = compressor._estimate_messages_tokens(messages)
        assert tokens > 0
        assert t.elapsed < 0.5, f"token estimation took {t.elapsed:.2f}s"

    def test_should_compress_threshold(self) -> None:
        """压缩阈值判定逻辑正确（50% of context, floor 16k）。"""
        compressor = ContextCompressor(context_length=128_000, threshold_percent=0.5)
        assert compressor.should_compress(compressor.threshold_tokens + 1)
        assert not compressor.should_compress(compressor.threshold_tokens - 1)
