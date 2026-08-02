"""SandboxBackend 单元测试（mock 执行器）+ Docker 集成测试。

真实 Docker 集成测试标记为 integration/slow，在云端 Linux 全量执行；
本地仅通过 mock SandboxExecutor 验证协议适配逻辑。
"""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from mini_opencode.backends import SandboxBackend
from mini_opencode.models.sandbox import ExecutionResult


def _exec_result(stdout: str = "", stderr: str = "", exit_code: int = 0) -> ExecutionResult:
    return ExecutionResult(
        success=exit_code == 0, exit_code=exit_code, stdout=stdout, stderr=stderr
    )


@pytest.fixture
def executor() -> MagicMock:
    mock = MagicMock()
    mock.execute = AsyncMock(return_value=_exec_result())
    return mock


@pytest.fixture
def backend(executor: MagicMock) -> SandboxBackend:
    return SandboxBackend(executor, "sb-42")


class TestExecution:
    async def test_aexecute_maps_result(self, backend: SandboxBackend, executor: MagicMock) -> None:
        executor.execute.return_value = _exec_result(stdout="hi", exit_code=0)
        result = await backend.aexecute("echo hi", timeout=10)
        assert result.stdout == "hi"
        assert result.exit_code == 0
        executor.execute.assert_awaited_once_with("sb-42", "echo hi", timeout=10)

    async def test_aexecute_error_uses_error_message(
        self, backend: SandboxBackend, executor: MagicMock
    ) -> None:
        failed = ExecutionResult(
            success=False, exit_code=1, stdout="", stderr="", error_message="boom"
        )
        executor.execute.return_value = failed
        result = await backend.aexecute("false")
        assert result.exit_code == 1
        assert result.stderr == "boom"

    def test_execute_sync_outside_loop(self, backend: SandboxBackend, executor: MagicMock) -> None:
        executor.execute.return_value = _exec_result(stdout="ok")
        result = backend.execute("echo ok")
        assert result.stdout == "ok"

    async def test_execute_sync_inside_loop_raises(self, backend: SandboxBackend) -> None:
        with pytest.raises(RuntimeError, match="aexecute"):
            backend.execute("echo x")


class TestFileOperations:
    async def test_read_file_decodes_base64(
        self, backend: SandboxBackend, executor: MagicMock
    ) -> None:
        encoded = base64.b64encode(b"file content").decode()
        executor.execute.return_value = _exec_result(stdout=encoded)
        assert await backend.read_file("/app/x.txt") == b"file content"

    async def test_read_file_error_raises(
        self, backend: SandboxBackend, executor: MagicMock
    ) -> None:
        executor.execute.return_value = _exec_result(stderr="No such file", exit_code=1)
        with pytest.raises(ValueError, match="Error reading"):
            await backend.read_file("/app/missing.txt")

    async def test_write_file_sends_base64(
        self, backend: SandboxBackend, executor: MagicMock
    ) -> None:
        await backend.write_file("/app/dir/y.txt", b"hello")
        command: str = executor.execute.await_args.args[1]
        assert base64.b64encode(b"hello").decode() in command
        assert "mkdir -p" in command
        assert "base64 -d" in command

    async def test_list_dir_parses_ls_output(
        self, backend: SandboxBackend, executor: MagicMock
    ) -> None:
        executor.execute.return_value = _exec_result(stdout="src/\nmain.py\n.env\n")
        entries = await backend.list_dir("/app")
        by_name: dict[str, Any] = {e.name: e for e in entries}
        assert by_name["src"].is_dir is True
        assert by_name["main.py"].is_dir is False
        assert by_name[".env"].is_dir is False

    async def test_exists_true_false(self, backend: SandboxBackend, executor: MagicMock) -> None:
        executor.execute.return_value = _exec_result(exit_code=0)
        assert await backend.exists("/app")
        executor.execute.return_value = _exec_result(exit_code=1)
        assert not await backend.exists("/nope")

    async def test_is_dir(self, backend: SandboxBackend, executor: MagicMock) -> None:
        executor.execute.return_value = _exec_result(exit_code=0)
        assert await backend.is_dir("/app")

    async def test_upload_files_writes_each(
        self, backend: SandboxBackend, executor: MagicMock
    ) -> None:
        await backend.upload_files({"/a.txt": b"1", "/b.txt": b"2"})
        assert executor.execute.await_count == 2


# ====================================================================
# Docker 集成测试（P0 T0.3 ☁️ 云端全量）
# ====================================================================


def _docker_available() -> bool:
    try:
        import docker

        docker.from_env().ping()
        return True
    except Exception:
        return False


requires_docker = pytest.mark.skipif(
    not _docker_available(), reason="Docker daemon not available"
)


@pytest.fixture(scope="module")
def docker_sandbox() -> Generator[tuple[Any, str], None, None]:
    if not _docker_available():
        pytest.skip("Docker daemon not available")
    from mini_opencode.models.sandbox import SandboxConfig
    from mini_opencode.tools.sandbox.docker_executor import DockerSandboxExecutor

    executor = DockerSandboxExecutor()
    info = asyncio.run(executor.create(SandboxConfig()))
    yield executor, info.sandbox_id
    asyncio.run(executor.destroy(info.sandbox_id))


@pytest.fixture
def docker_backend(docker_sandbox: tuple[Any, str]) -> SandboxBackend:
    executor, sandbox_id = docker_sandbox
    return SandboxBackend(executor, sandbox_id)


@requires_docker
@pytest.mark.integration
@pytest.mark.slow
class TestDockerIntegration:
    """真实 Docker 容器上的 SandboxBackend 基本功能验证。"""

    async def test_aexecute_stdout_and_exit_code(self, docker_backend: SandboxBackend) -> None:
        result = await docker_backend.aexecute("echo hello-sandbox")
        assert result.exit_code == 0
        assert result.stdout.strip() == "hello-sandbox"

    async def test_aexecute_nonzero_exit(self, docker_backend: SandboxBackend) -> None:
        result = await docker_backend.aexecute("ls /definitely-missing-dir")
        assert result.exit_code != 0
        assert result.stderr

    async def test_write_read_roundtrip_binary(self, docker_backend: SandboxBackend) -> None:
        payload = bytes(range(256))
        await docker_backend.write_file("/workspace/deep/dir/blob.bin", payload)
        assert await docker_backend.read_file("/workspace/deep/dir/blob.bin") == payload

    async def test_read_missing_file_raises(self, docker_backend: SandboxBackend) -> None:
        with pytest.raises(ValueError, match="Error reading"):
            await docker_backend.read_file("/workspace/no-such-file.txt")

    async def test_list_dir_marks_directories(self, docker_backend: SandboxBackend) -> None:
        await docker_backend.aexecute("mkdir -p /workspace/ls-target/subdir")
        await docker_backend.write_file("/workspace/ls-target/file.txt", b"x")
        entries = {e.name: e for e in await docker_backend.list_dir("/workspace/ls-target")}
        assert entries["subdir"].is_dir is True
        assert entries["file.txt"].is_dir is False

    async def test_exists_and_is_dir(self, docker_backend: SandboxBackend) -> None:
        assert await docker_backend.exists("/workspace")
        assert await docker_backend.is_dir("/workspace")
        assert not await docker_backend.exists("/workspace/ghost")

    async def test_upload_files_multiple(self, docker_backend: SandboxBackend) -> None:
        await docker_backend.upload_files(
            {"/workspace/up/a.txt": b"AAA", "/workspace/up/b.txt": b"BBB"}
        )
        assert await docker_backend.read_file("/workspace/up/a.txt") == b"AAA"
        assert await docker_backend.read_file("/workspace/up/b.txt") == b"BBB"

    def test_execute_sync_outside_loop(self, docker_backend: SandboxBackend) -> None:
        result = docker_backend.execute("echo sync-path")
        assert result.exit_code == 0
        assert result.stdout.strip() == "sync-path"

    async def test_command_timeout_reports_failure(self, docker_backend: SandboxBackend) -> None:
        result = await docker_backend.aexecute("sleep 5", timeout=1)
        assert result.exit_code != 0
        assert "timed out" in result.stderr.lower()

