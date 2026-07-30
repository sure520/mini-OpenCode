"""P2 T2.3 Docker 沙箱集成测试（☁️ 云端全量）。

覆盖 SandboxBackendProtocol 在真实 Docker 上的文件操作（``list_dir() ->
list[DirEntry]``）、命令执行（sync ``execute`` / async ``aexecute``）与
多沙箱并发场景。本地仅冒烟，全量在云端 Linux 执行。
"""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from typing import Any

import pytest

from mini_opencode.backends import SandboxBackend
from mini_opencode.backends.protocol import DirEntry
from mini_opencode.backends.sandbox import (
    available_sandbox_providers,
    create_sandbox_backend,
)
from mini_opencode.models.sandbox import SandboxConfig, SandboxStatus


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


@pytest.fixture(scope="module")
def executor() -> Any:
    from mini_opencode.tools.sandbox.docker_executor import DockerSandboxExecutor

    return DockerSandboxExecutor()


@pytest.fixture(scope="module")
def sandbox_id(executor: Any) -> Generator[str, None, None]:
    info = asyncio.run(executor.create(SandboxConfig()))
    yield info.sandbox_id
    asyncio.run(executor.destroy(info.sandbox_id))


@pytest.fixture
def backend(executor: Any, sandbox_id: str) -> SandboxBackend:
    return create_sandbox_backend("docker", executor, sandbox_id)


class TestProviderRegistry:
    def test_docker_provider_registered(self) -> None:
        assert "docker" in available_sandbox_providers()

    def test_factory_builds_backend(self, executor: Any, sandbox_id: str) -> None:
        backend = create_sandbox_backend("docker", executor, sandbox_id)
        assert isinstance(backend, SandboxBackend)
        assert backend.id == sandbox_id


class TestFileOperations:
    async def test_list_dir_returns_dir_entries(self, backend: SandboxBackend) -> None:
        await backend.aexecute("mkdir -p /workspace/proj/pkg")
        await backend.write_file("/workspace/proj/main.py", b"print('hi')\n")
        entries = await backend.list_dir("/workspace/proj")
        assert all(isinstance(e, DirEntry) for e in entries)
        by_name = {e.name: e.is_dir for e in entries}
        assert by_name == {"pkg": True, "main.py": False}

    async def test_write_then_read_text(self, backend: SandboxBackend) -> None:
        content = "line1\nline2 with 中文\n".encode()
        await backend.write_file("/workspace/notes/readme.md", content)
        assert await backend.read_file("/workspace/notes/readme.md") == content

    async def test_exists_is_dir_semantics(self, backend: SandboxBackend) -> None:
        await backend.write_file("/workspace/flag.txt", b"1")
        assert await backend.exists("/workspace/flag.txt")
        assert not await backend.is_dir("/workspace/flag.txt")
        assert await backend.is_dir("/workspace")


class TestCommandExecution:
    async def test_aexecute_async_path(self, backend: SandboxBackend) -> None:
        result = await backend.aexecute("python3 -c 'print(6*7)'")
        assert result.exit_code == 0
        assert result.stdout.strip() == "42"

    def test_execute_sync_path(self, backend: SandboxBackend) -> None:
        result = backend.execute("pwd")
        assert result.exit_code == 0
        assert result.stdout.strip() == "/workspace"

    async def test_execute_inside_loop_rejected(self, backend: SandboxBackend) -> None:
        with pytest.raises(RuntimeError, match="aexecute"):
            backend.execute("echo nope")


class TestMultiSandboxConcurrency:
    async def test_concurrent_sandboxes_are_isolated(self, executor: Any) -> None:
        infos = await asyncio.gather(
            executor.create(SandboxConfig()), executor.create(SandboxConfig())
        )
        try:
            backends = [SandboxBackend(executor, i.sandbox_id) for i in infos]
            await asyncio.gather(
                backends[0].write_file("/workspace/only-a.txt", b"A"),
                backends[1].write_file("/workspace/only-b.txt", b"B"),
            )
            assert await backends[0].exists("/workspace/only-a.txt")
            assert not await backends[0].exists("/workspace/only-b.txt")
            assert await backends[1].exists("/workspace/only-b.txt")
            assert not await backends[1].exists("/workspace/only-a.txt")

            results = await asyncio.gather(
                *(b.aexecute("echo ok") for b in backends for _ in range(3))
            )
            assert all(r.exit_code == 0 and r.stdout.strip() == "ok" for r in results)

            listed = await executor.list_sandboxes()
            listed_ids = {i.sandbox_id for i in listed}
            assert {i.sandbox_id for i in infos} <= listed_ids
            assert all(
                i.status == SandboxStatus.RUNNING
                for i in listed
                if i.sandbox_id in {x.sandbox_id for x in infos}
            )
        finally:
            await asyncio.gather(*(executor.destroy(i.sandbox_id) for i in infos))

    async def test_destroy_removes_container(self, executor: Any) -> None:
        info = await executor.create(SandboxConfig())
        assert await executor.destroy(info.sandbox_id)
        assert await executor.get_info(info.sandbox_id) is None
