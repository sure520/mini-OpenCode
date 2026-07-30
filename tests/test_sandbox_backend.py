"""SandboxBackend 单元测试（mock 执行器）。

真实 Docker 集成测试标记为 integration/slow，在云端 Linux 全量执行；
本地仅通过 mock SandboxExecutor 验证协议适配逻辑。
"""

from __future__ import annotations

import base64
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
