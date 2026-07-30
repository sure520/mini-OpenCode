"""BackendProtocol / SandboxBackendProtocol 协议合规性测试。"""

from __future__ import annotations

from mini_opencode.backends import (
    BackendProtocol,
    CommandResult,
    DirEntry,
    LocalBackend,
    SandboxBackend,
    SandboxBackendProtocol,
)


class _StubExecutor:
    pass


def _make_sandbox_backend() -> SandboxBackend:
    return SandboxBackend(_StubExecutor(), "sandbox-123")  # type: ignore[arg-type]


class TestProtocolCompliance:
    def test_local_backend_satisfies_backend_protocol(self, tmp_path) -> None:
        backend = LocalBackend(str(tmp_path))
        assert isinstance(backend, BackendProtocol)

    def test_local_backend_is_not_sandbox_backend(self, tmp_path) -> None:
        backend = LocalBackend(str(tmp_path))
        assert not isinstance(backend, SandboxBackendProtocol)

    def test_sandbox_backend_satisfies_both_protocols(self) -> None:
        backend = _make_sandbox_backend()
        assert isinstance(backend, BackendProtocol)
        assert isinstance(backend, SandboxBackendProtocol)

    def test_sandbox_protocol_extends_backend_protocol(self) -> None:
        file_methods = {"read_file", "write_file", "list_dir", "upload_files", "exists", "is_dir"}
        sandbox_only = {"execute", "aexecute"}
        for method in file_methods | sandbox_only:
            assert hasattr(SandboxBackendProtocol, method)
        for method in sandbox_only:
            assert not hasattr(LocalBackend, method), (
                "execute 仅属于沙箱层，不属于统一文件协议"
            )

    def test_local_backend_has_no_execute(self, tmp_path) -> None:
        backend = LocalBackend(str(tmp_path))
        assert not hasattr(backend, "execute")
        assert not hasattr(backend, "aexecute")

    def test_sandbox_backend_exposes_id(self) -> None:
        backend = _make_sandbox_backend()
        assert backend.id == "sandbox-123"


class TestDataTypes:
    def test_dir_entry_defaults(self) -> None:
        entry = DirEntry(name="a.py", is_dir=False)
        assert entry.size == 0

    def test_dir_entry_fields(self) -> None:
        entry = DirEntry(name="src", is_dir=True, size=0)
        assert entry.name == "src"
        assert entry.is_dir is True

    def test_command_result_fields(self) -> None:
        result = CommandResult(stdout="ok", stderr="", exit_code=0)
        assert result.stdout == "ok"
        assert result.exit_code == 0

    def test_command_result_error(self) -> None:
        result = CommandResult(stdout="", stderr="not found", exit_code=127)
        assert result.exit_code == 127
        assert result.stderr == "not found"
