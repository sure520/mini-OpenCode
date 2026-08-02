"""P3 T3.3 云端性能基准测试（☁️ 云端：Docker 原生 Linux）。

沙箱启动时间实测：目标 < 10s（Docker 容器启动，镜像已就绪）。
实测数据同时落盘 ``evaluation_results/cloud/sandbox_startup.json`` 作为
性能报告产物。
"""

from __future__ import annotations

import asyncio
import json
import platform
import time
from datetime import datetime
from pathlib import Path

import pytest

from mini_opencode.models.sandbox import SandboxConfig

RESULT_PATH = Path("evaluation_results/cloud/sandbox_startup.json")
TARGET_SECONDS = 10.0
ROUNDS = 5


def _docker_available() -> bool:
    try:
        import docker

        docker.from_env().ping()
        return True
    except Exception:
        return False


pytestmark = [
    pytest.mark.integration,
    pytest.mark.slow,
    pytest.mark.skipif(not _docker_available(), reason="Docker daemon not available"),
]


class TestSandboxStartupTime:
    def test_container_startup_under_target(self) -> None:
        from mini_opencode.tools.sandbox.docker_executor import DockerSandboxExecutor

        executor = DockerSandboxExecutor()
        config = SandboxConfig()
        durations: list[float] = []
        try:
            for _ in range(ROUNDS):
                start = time.perf_counter()
                info = asyncio.run(executor.create(config))
                durations.append(time.perf_counter() - start)
                asyncio.run(executor.destroy(info.sandbox_id))
        finally:
            asyncio.run(executor.cleanup_all())

        report = {
            "metric": "sandbox_startup_seconds",
            "target": TARGET_SECONDS,
            "rounds": ROUNDS,
            "min": round(min(durations), 3),
            "avg": round(sum(durations) / len(durations), 3),
            "max": round(max(durations), 3),
            "samples": [round(d, 3) for d in durations],
            "image": config.image,
            "environment": f"{platform.system()} {platform.machine()}, Docker native",
            "measured_at": datetime.now().isoformat(timespec="seconds"),
            "passed": max(durations) < TARGET_SECONDS,
        }
        RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
        RESULT_PATH.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

        assert max(durations) < TARGET_SECONDS, (
            f"sandbox startup max {max(durations):.2f}s exceeds {TARGET_SECONDS}s "
            f"(samples: {durations})"
        )
