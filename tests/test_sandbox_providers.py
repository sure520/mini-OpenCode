"""P2 T2.3 多沙箱提供商测试：注册表、工厂、协议继承、Docker 内置。"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from mini_opencode.backends import (
    BackendProtocol,
    SandboxBackend,
    SandboxBackendProtocol,
    available_sandbox_providers,
    create_sandbox_backend,
    register_sandbox_provider,
)
from mini_opencode.backends.sandbox import _SANDBOX_PROVIDERS
from mini_opencode.models.sandbox import ExecutionResult


@pytest.fixture
def executor() -> MagicMock:
    mock = MagicMock()
    mock.execute = AsyncMock(
        return_value=ExecutionResult(success=True, exit_code=0, stdout="", stderr="")
    )
    return mock


class TestProviderProtocolInheritance:
    def test_sandbox_protocol_is_backend_protocol(self) -> None:
        # SandboxBackendProtocol 继承 BackendProtocol
        assert issubclass(SandboxBackendProtocol, BackendProtocol)

    def test_docker_backend_satisfies_both(self, executor: MagicMock) -> None:
        backend = SandboxBackend(executor, "sb-1")
        assert isinstance(backend, BackendProtocol)
        assert isinstance(backend, SandboxBackendProtocol)


class TestProviderRegistry:
    def test_docker_registered_by_default(self) -> None:
        assert "docker" in available_sandbox_providers()

    def test_create_docker_backend(self, executor: MagicMock) -> None:
        backend = create_sandbox_backend("docker", executor, "sb-2")
        assert isinstance(backend, SandboxBackend)
        assert backend.id == "sb-2"

    def test_unknown_provider_raises(self, executor: MagicMock) -> None:
        with pytest.raises(ValueError, match="Unknown sandbox provider"):
            create_sandbox_backend("nonexistent", executor, "sb-3")

    def test_register_custom_provider(self, executor: MagicMock) -> None:
        marker = MagicMock()

        def factory(ex, sid):
            marker.called = True
            return SandboxBackend(ex, sid)

        original = dict(_SANDBOX_PROVIDERS)
        try:
            register_sandbox_provider("custom", factory)
            assert "custom" in available_sandbox_providers()
            backend = create_sandbox_backend("custom", executor, "sb-4")
            assert marker.called is True
            assert isinstance(backend, SandboxBackend)
        finally:
            _SANDBOX_PROVIDERS.clear()
            _SANDBOX_PROVIDERS.update(original)

    def test_error_lists_available_providers(self, executor: MagicMock) -> None:
        with pytest.raises(ValueError, match="docker"):
            create_sandbox_backend("modal", executor, "sb-5")
