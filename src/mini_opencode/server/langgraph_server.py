"""LangGraph dev-server subprocess manager (P2 T2.4).

对齐 deepagents：spawn ``langgraph dev`` 子进程 + ``RemoteGraph`` 走 LangGraph
API server，而非自研 FastAPI。本模块负责子进程生命周期管理（启动/就绪探测/
停止）。真实端到端连接需常驻 server（☁️ 云端），本地仅验证进程管理逻辑。
"""

from __future__ import annotations

import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import IO

import structlog

logger = structlog.get_logger()


class LangGraphServer:
    """Manage a ``langgraph dev`` subprocess bound to a host/port.

    子进程输出默认丢弃（DEVNULL），可选重定向到 ``log_path``；
    绝不使用无人消费的 PIPE，避免 64KB 管道缓冲写满后子进程阻塞。
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 2024,
        log_path: str | Path | None = None,
        allow_blocking: bool = True,
        reload: bool = False,
    ) -> None:
        self._host = host
        self._port = port
        self._log_path = Path(log_path) if log_path else None
        self._log_file: IO[bytes] | None = None
        self._process: subprocess.Popen[bytes] | None = None
        # 图工厂（create_coding_agent）在创建时同步读取配置/记忆文件，
        # dev server 的 blockbuster 会拒绝这类调用，默认开启官方开关放行。
        self._allow_blocking = allow_blocking
        # 受管 server 供客户端/测试常驻使用：默认关闭热重载，避免 checkpoint/
        # 日志写入触发 watchfiles 中途重启，导致进行中的请求流被中断。
        self._reload = reload

    @property
    def url(self) -> str:
        return f"http://{self._host}:{self._port}"

    @property
    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def _build_command(self) -> list[str]:
        command = [
            "langgraph",
            "dev",
            "--host",
            self._host,
            "--port",
            str(self._port),
            "--no-browser",
        ]
        if self._allow_blocking:
            command.append("--allow-blocking")
        if not self._reload:
            command.append("--no-reload")
        return command

    def start(self, *, wait: bool = True, timeout: int = 30) -> None:
        """Spawn the dev-server subprocess.

        Args:
            wait: Block until the server responds to health probes.
            timeout: Max seconds to wait for readiness.

        Raises:
            RuntimeError: If the server is already running or fails to become
                ready within ``timeout``.
        """
        if self.is_running:
            raise RuntimeError("LangGraph server is already running")
        if self._log_path is not None:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log_file = self._log_path.open("ab")
            out: IO[bytes] | int = self._log_file
        else:
            out = subprocess.DEVNULL
        self._process = subprocess.Popen(  # noqa: S603 — fixed argv, no shell
            self._build_command(),
            stdout=out,
            stderr=subprocess.STDOUT if self._log_file is not None else subprocess.DEVNULL,
        )
        logger.info("langgraph_server_starting", url=self.url)
        if wait:
            self._wait_ready(timeout=timeout)

    def _probe(self) -> bool:
        """Return True if the server answers an HTTP probe on ``/ok``."""
        try:
            with urllib.request.urlopen(f"{self.url}/ok", timeout=2) as resp:  # noqa: S310
                status = int(resp.status)
                return 200 <= status < 500
        except (urllib.error.URLError, OSError):
            return False

    def _wait_ready(self, *, timeout: int) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self.is_running:
                raise RuntimeError("LangGraph server exited before becoming ready")
            if self._probe():
                logger.info("langgraph_server_ready", url=self.url)
                return
            time.sleep(0.5)
        self.stop()
        raise RuntimeError(f"LangGraph server not ready within {timeout}s")

    def stop(self, *, timeout: int = 10) -> None:
        """Terminate the subprocess, escalating to kill on timeout."""
        if self._process is None:
            return
        self._process.terminate()
        try:
            self._process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()
        if self._log_file is not None:
            try:
                self._log_file.close()
            except OSError:
                pass
            self._log_file = None
        logger.info("langgraph_server_stopped", url=self.url)
        self._process = None
