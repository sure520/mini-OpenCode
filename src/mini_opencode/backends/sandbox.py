"""Docker sandbox backend — SandboxBackendProtocol implementation.

在 BackendProtocol 文件操作之上追加 execute/aexecute 命令执行能力。
文件操作通过容器内 shell 命令实现（base64 编解码规避引号转义问题）。
"""

from __future__ import annotations

import asyncio
import base64
import shlex
from collections.abc import Callable
from typing import TYPE_CHECKING

from mini_opencode.backends.protocol import CommandResult, DirEntry

if TYPE_CHECKING:
    from mini_opencode.tools.sandbox.executor import SandboxExecutor


class SandboxBackend:
    """Docker 沙箱后端 — 实现 SandboxBackendProtocol。

    组合现有 SandboxExecutor（Docker）与 sandbox_id，将文件操作与命令
    执行统一暴露为 Backend 接口。
    """

    def __init__(self, executor: SandboxExecutor, sandbox_id: str) -> None:
        self._executor = executor
        self._sandbox_id = sandbox_id

    @property
    def id(self) -> str:
        return self._sandbox_id

    # ==================== 命令执行 ====================

    async def aexecute(self, command: str, *, timeout: int = 30) -> CommandResult:
        result = await self._executor.execute(
            self._sandbox_id, command, timeout=timeout
        )
        return CommandResult(
            stdout=result.stdout,
            stderr=result.stderr or result.error_message,
            exit_code=result.exit_code,
        )

    def execute(self, command: str, *, timeout: int = 30) -> CommandResult:
        """同步执行入口 — 供无事件循环的同步调用方使用。

        在已运行的事件循环内请改用 :meth:`aexecute`。
        """
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.aexecute(command, timeout=timeout))
        raise RuntimeError(
            "SandboxBackend.execute() cannot be called from a running event "
            "loop; use aexecute() instead."
        )

    # ==================== BackendProtocol 文件操作 ====================

    async def read_file(self, path: str) -> bytes:
        result = await self.aexecute(f"base64 {shlex.quote(path)}")
        if result.exit_code != 0:
            raise ValueError(f"Error reading {path}: {result.stderr}")
        return base64.b64decode(result.stdout)

    async def write_file(self, path: str, content: bytes) -> None:
        quoted = shlex.quote(path)
        # rpartition 区分“含目录前缀”与“纯文件名”：后者不得 mkdir，
        # 否则会先创建同名目录导致重定向报 "Is a directory"。
        directory, sep, _ = str(path).rpartition("/")
        mkdir_prefix = (
            f"mkdir -p {shlex.quote(directory or '/')} && " if sep else ""
        )
        encoded = base64.b64encode(content).decode()
        result = await self.aexecute(
            f"{mkdir_prefix}echo {encoded} | base64 -d > {quoted}"
        )
        if result.exit_code != 0:
            raise ValueError(f"Error writing to {path}: {result.stderr}")

    async def list_dir(self, path: str) -> list[DirEntry]:
        # -A 列出隐藏项（不含 . / ..），-p 为目录追加斜杠标记
        result = await self.aexecute(f"ls -Ap {shlex.quote(path)}")
        if result.exit_code != 0:
            raise ValueError(f"Error listing {path}: {result.stderr}")
        entries: list[DirEntry] = []
        for line in result.stdout.splitlines():
            name = line.strip()
            if not name:
                continue
            is_dir = name.endswith("/")
            entries.append(DirEntry(name=name.rstrip("/"), is_dir=is_dir))
        return entries

    async def upload_files(self, files: dict[str, bytes]) -> None:
        for path, content in files.items():
            await self.write_file(path, content)

    async def exists(self, path: str) -> bool:
        result = await self.aexecute(f"test -e {shlex.quote(path)}")
        return result.exit_code == 0

    async def is_dir(self, path: str) -> bool:
        result = await self.aexecute(f"test -d {shlex.quote(path)}")
        return result.exit_code == 0


# ====================================================================
# 多沙箱提供商注册表（P2 T2.3）
#
# 对齐 deepagents：沙箱本身就是一个 Backend。提供商工厂以
# provider 名为 key 注册，config 的 ``sandbox.provider`` 选择具体实现。
# Docker 已实现；Modal / Daytona 为未来扩展点（未注册时报错）。
# ====================================================================

SandboxBackendFactory = Callable[["SandboxExecutor", str], SandboxBackend]

_SANDBOX_PROVIDERS: dict[str, SandboxBackendFactory] = {}


def register_sandbox_provider(name: str, factory: SandboxBackendFactory) -> None:
    """Register a sandbox backend factory under a provider name."""
    _SANDBOX_PROVIDERS[name] = factory


def available_sandbox_providers() -> list[str]:
    """Return the registered sandbox provider names."""
    return sorted(_SANDBOX_PROVIDERS)


def create_sandbox_backend(
    provider: str,
    executor: SandboxExecutor,
    sandbox_id: str,
) -> SandboxBackend:
    """Construct a sandbox backend for ``provider``.

    Raises:
        ValueError: If ``provider`` is not registered.
    """
    factory = _SANDBOX_PROVIDERS.get(provider)
    if factory is None:
        raise ValueError(
            f"Unknown sandbox provider {provider!r}. "
            f"Available: {available_sandbox_providers() or ['<none>']}. "
            "Register one via register_sandbox_provider()."
        )
    return factory(executor, sandbox_id)


# Docker is the built-in provider (P0 SandboxBackend wraps the Docker executor).
register_sandbox_provider("docker", lambda executor, sid: SandboxBackend(executor, sid))
