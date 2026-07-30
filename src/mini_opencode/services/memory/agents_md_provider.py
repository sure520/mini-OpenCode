"""AGENTS.md file-backed memory provider — zero external dependencies.

对齐 deepagents 的文件级记忆方案：记忆以标准 Markdown 存于 AGENTS.md，
经 BackendProtocol 读写；加载内容注入 system prompt 的 <agent_memory>
标签，写入前经 scan_memory_content 安全扫描。

搜索路径（先命中先用）：
- 项目级：``<project>/.mini-opencode/AGENTS.md``
- 用户级：``~/.mini-opencode/AGENTS.md``
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from mini_opencode.backends.protocol import BackendProtocol
from mini_opencode.services.memory.provider import MemoryProvider
from mini_opencode.services.memory.security import scan_memory_content

logger = logging.getLogger(__name__)

_MAX_MEMORY_CHARS = 20_000


def default_agents_md_paths(project_root: str) -> list[str]:
    """Return the default AGENTS.md search paths for ``project_root``."""
    return [
        str(Path(project_root) / ".mini-opencode" / "AGENTS.md"),
        str(Path.home() / ".mini-opencode" / "AGENTS.md"),
    ]


class AgentsMdProvider(MemoryProvider):
    """基于 AGENTS.md 文件的零依赖记忆 Provider。

    - 加载：``prefetch`` 经 Backend 读取首个存在的搜索路径
    - 注入：内容包装为 ``<agent_memory>`` 块供中间件注入 system prompt
    - 更新：智能体通过 edit/write 工具直接修改文件（无专用工具）
    """

    def __init__(
        self,
        backend: BackendProtocol,
        search_paths: list[str],
    ) -> None:
        self._backend = backend
        self._paths = search_paths
        self._cached: str | None = None

    @property
    def name(self) -> str:
        return "agents_md"

    def is_available(self) -> bool:
        return bool(self._paths)

    def _in_backend_root(self, path: str) -> bool:
        """Return True when ``path`` falls inside the backend's root scope.

        用户级路径（``~/.mini-opencode/AGENTS.md``）位于项目根之外，
        经项目根校验的 LocalBackend 读写必被拒；此类路径改用直接
        Path IO（仅读）。无 ``root_dir`` 的后端（如沙箱）自行定界。
        """
        root = getattr(self._backend, "root_dir", None)
        if root is None:
            return True
        try:
            return Path(path).resolve().is_relative_to(Path(root).resolve())
        except (OSError, ValueError):
            return False

    async def _path_exists(self, path: str) -> bool:
        if self._in_backend_root(path):
            return await self._backend.exists(path)
        return Path(path).is_file()

    async def _read_path(self, path: str) -> bytes:
        if self._in_backend_root(path):
            return await self._backend.read_file(path)
        return Path(path).read_bytes()

    async def initialize(self, session_id: str, **kwargs) -> None:
        self._cached = None

    def get_tool_schemas(self) -> list[dict[str, Any]]:
        return []

    async def load(self) -> str:
        """Load AGENTS.md content from the first existing search path.

        Content failing the injection/exfiltration scan is dropped with a
        warning rather than injected into the prompt.
        """
        for path in self._paths:
            try:
                if not await self._path_exists(path):
                    continue
                raw = (await self._read_path(path)).decode("utf-8")
            except (ValueError, OSError) as e:
                logger.warning("agents_md.read_failed path=%s error=%s", path, e)
                continue
            content = raw.strip()[:_MAX_MEMORY_CHARS]
            if not content:
                continue
            blocked = scan_memory_content(content)
            if blocked:
                logger.warning("agents_md.content_blocked path=%s reason=%s", path, blocked)
                continue
            return content
        return ""

    async def save(self, content: str) -> None:
        """Persist memory content to the first (project-level) search path."""
        if not self._paths:
            return
        blocked = scan_memory_content(content)
        if blocked:
            raise ValueError(f"Memory content rejected by security scan: {blocked}")
        await self._backend.write_file(self._paths[0], content.encode("utf-8"))
        self._cached = None

    async def prefetch(self, query: str, *, session_id: str = "") -> str:
        if self._cached is None:
            content = await self.load()
            self._cached = (
                f"<agent_memory source=\"AGENTS.md\">\n{content}\n</agent_memory>"
                if content
                else ""
            )
        return self._cached

    async def on_memory_write(
        self,
        action: str,
        target: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        # 记忆写入后使缓存失效，下一轮 prefetch 重新加载文件
        self._cached = None
