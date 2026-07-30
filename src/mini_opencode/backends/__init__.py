"""Backend abstraction layer — file operations decoupled from execution environment.

- ``BackendProtocol`` / ``SandboxBackendProtocol``: 分层协议定义
- ``LocalBackend``: 本地文件系统默认实现
- ``SandboxBackend``: Docker 沙箱实现（文件操作 + 命令执行）
- ``get_default_backend()``: 进程级默认后端（本地项目根目录）
"""

from mini_opencode.backends.local import LocalBackend, validate_local_path
from mini_opencode.backends.protocol import (
    BackendProtocol,
    CommandResult,
    DirEntry,
    SandboxBackendProtocol,
)
from mini_opencode.backends.sandbox import (
    SandboxBackend,
    available_sandbox_providers,
    create_sandbox_backend,
    register_sandbox_provider,
)

_default_backend: LocalBackend | None = None
_backend_overridden = False


def get_default_backend() -> LocalBackend:
    """Return the process-wide default backend rooted at the project dir.

    项目根可能在 import 之后才被 ``project.set_root_dir()`` 修改（CLI 指定
    目标目录、SWE-bench 每任务切换 workspace），因此每次调用都校验缓存
    实例的根目录是否仍与当前 ``project.root_dir`` 一致，不一致则重建。
    通过 :func:`set_default_backend` 显式注入的后端不参与该校验。
    """
    global _default_backend
    if _backend_overridden and _default_backend is not None:
        return _default_backend

    from pathlib import Path

    from mini_opencode import project

    current_root = Path(project.root_dir)
    if _default_backend is None or Path(_default_backend.root_dir) != current_root:
        _default_backend = LocalBackend(current_root)
    return _default_backend


def set_default_backend(backend: LocalBackend | None) -> None:
    """Override the process-wide default backend (mainly for tests)."""
    global _default_backend, _backend_overridden
    _default_backend = backend
    _backend_overridden = backend is not None


__all__ = [
    "BackendProtocol",
    "CommandResult",
    "DirEntry",
    "LocalBackend",
    "SandboxBackend",
    "SandboxBackendProtocol",
    "available_sandbox_providers",
    "create_sandbox_backend",
    "get_default_backend",
    "register_sandbox_provider",
    "set_default_backend",
    "validate_local_path",
]
