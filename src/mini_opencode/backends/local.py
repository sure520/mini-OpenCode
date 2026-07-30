"""Local filesystem backend — the default BackendProtocol implementation.

封装现有的路径安全验证和文件操作逻辑。同步内核 + 异步协议门面：
协议方法为 async（对齐 BackendProtocol），同步内核方法（``*_sync``）供
现有同步工具（TextEditor、ls/tree 工具）直接复用，避免在无事件循环的
工具线程里做异步桥接。
"""

from __future__ import annotations

from pathlib import Path

from mini_opencode.backends.protocol import DirEntry


def validate_local_path(path: str | Path, root_dir: str | Path) -> Path:
    """路径安全验证，防止目录遍历与越界访问。

    Args:
        path: 待校验路径（必须为绝对路径）。
        root_dir: 允许访问的根目录。

    Returns:
        解析后的绝对路径。

    Raises:
        ValueError: 路径非绝对、包含遍历符或超出允许目录。
    """
    _path = Path(path)
    if not _path.is_absolute():
        suggested = Path.cwd().resolve() / _path
        raise ValueError(
            f"The path {path} is not an absolute path. Do you mean {suggested}?"
        )

    if ".." in str(_path):
        raise ValueError(f"Path contains directory traversal attempts: {path}")

    try:
        resolved = _path.resolve()
    except Exception as e:
        raise ValueError(f"Invalid path: {path}. Error: {e}")

    allowed = Path(root_dir)
    if not resolved.is_relative_to(allowed):
        raise ValueError(
            f"Path {path} is outside the allowed project directory: {allowed}. "
            f"Files can only be accessed within {allowed}."
        )
    return resolved


class LocalBackend:
    """本地文件系统后端 — BackendProtocol 默认实现（不含 execute）。"""

    def __init__(self, root_dir: str | Path) -> None:
        self._root = Path(root_dir)

    @property
    def root_dir(self) -> Path:
        return self._root

    # ==================== 同步内核 ====================

    def _validate_path(self, path: str | Path) -> Path:
        return validate_local_path(path, self._root)

    def read_file_sync(self, path: str) -> bytes:
        validated = self._validate_path(path)
        return validated.read_bytes()

    def write_file_sync(self, path: str, content: bytes) -> None:
        validated = self._validate_path(path)
        validated.parent.mkdir(parents=True, exist_ok=True)
        validated.write_bytes(content)

    def list_dir_sync(self, path: str) -> list[DirEntry]:
        validated = self._validate_path(path)
        if not validated.is_dir():
            raise ValueError(f"Path is not a directory: {path}")
        entries: list[DirEntry] = []
        for item in validated.iterdir():
            # 悬空符号链接等会使 is_dir/stat 抛 OSError，不应击穿整个列表
            try:
                is_dir = item.is_dir()
                size = 0 if is_dir else item.stat().st_size
            except OSError:
                is_dir = False
                size = 0
            entries.append(DirEntry(name=item.name, is_dir=is_dir, size=size))
        return entries

    def exists_sync(self, path: str) -> bool:
        try:
            return self._validate_path(path).exists()
        except ValueError:
            return False

    def is_dir_sync(self, path: str) -> bool:
        try:
            return self._validate_path(path).is_dir()
        except ValueError:
            return False

    # ==================== BackendProtocol（异步门面）====================

    async def read_file(self, path: str) -> bytes:
        return self.read_file_sync(path)

    async def write_file(self, path: str, content: bytes) -> None:
        self.write_file_sync(path, content)

    async def list_dir(self, path: str) -> list[DirEntry]:
        return self.list_dir_sync(path)

    async def upload_files(self, files: dict[str, bytes]) -> None:
        for path, content in files.items():
            self.write_file_sync(path, content)

    async def exists(self, path: str) -> bool:
        return self.exists_sync(path)

    async def is_dir(self, path: str) -> bool:
        return self.is_dir_sync(path)
