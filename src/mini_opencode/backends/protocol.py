"""Backend protocol definitions — aligned with deepagents BackendProtocol.

Two-layer protocol hierarchy:

- ``BackendProtocol``: file operations only (read/write/list/existence checks).
  Implemented by ``LocalBackend`` and future remote backends.
- ``SandboxBackendProtocol``: extends ``BackendProtocol`` with command
  execution (``execute`` / ``aexecute``). Command execution belongs only to
  the sandbox layer, never to the unified file protocol.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass
class DirEntry:
    """目录条目。"""

    name: str
    is_dir: bool
    size: int = 0


@dataclass
class CommandResult:
    """命令执行结果。"""

    stdout: str
    stderr: str
    exit_code: int


@runtime_checkable
class BackendProtocol(Protocol):
    """文件操作统一抽象 — 对齐 deepagents BackendProtocol.

    仅负责文件操作（读/写/列表/存在性检查），不包含命令执行。
    实现者：LocalBackend、（P2）RemoteBackend。
    """

    async def read_file(self, path: str) -> bytes:
        ...

    async def write_file(self, path: str, content: bytes) -> None:
        ...

    async def list_dir(self, path: str) -> list[DirEntry]:
        ...

    async def upload_files(self, files: dict[str, bytes]) -> None:
        ...

    async def exists(self, path: str) -> bool:
        ...

    async def is_dir(self, path: str) -> bool:
        ...


@runtime_checkable
class SandboxBackendProtocol(BackendProtocol, Protocol):
    """沙箱后端协议 — 继承 BackendProtocol，追加命令执行能力。

    execute 仅属于沙箱层，不属于统一文件协议。
    实现者：SandboxBackend（Docker）、（P2）RemoteSandboxBackend。
    """

    @property
    def id(self) -> str:
        """沙箱实例唯一标识。"""
        ...

    def execute(self, command: str, *, timeout: int = 30) -> CommandResult:
        """在沙箱中执行命令（同步）。

        execute/aexecute 并存，分别服务同步和异步两种调用方。
        """
        ...

    async def aexecute(self, command: str, *, timeout: int = 30) -> CommandResult:
        """在沙箱中异步执行命令。"""
        ...
