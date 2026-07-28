"""Unit tests for the sandbox execution system (P2.3).

Tests cover:
- Sandbox type definitions
- Execution result handling
- Docker sandbox executor (with mocking)
- Sandbox manager
- Bash tool sandbox integration
"""

import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mini_opencode.tools.sandbox import (
    DEFAULT_SANDBOX_CONFIG,
    DockerSandboxExecutor,
    ExecutionResult,
    NetworkMode,
    ResourceLimits,
    SandboxConfig,
    SandboxCreationError,
    SandboxError,
    SandboxExecutionError,
    SandboxInfo,
    SandboxNotFoundError,
    SandboxProvider,
    SandboxStatus,
    SandboxTimeoutError,
)


# =============================================================================
# Type Definition Tests
# =============================================================================


class TestSandboxProvider:
    """Tests for SandboxProvider enum."""

    def test_provider_values(self) -> None:
        """Test provider enum values."""
        assert SandboxProvider.DOCKER.value == "docker"
        assert SandboxProvider.FIRECRACKER.value == "firecracker"
        assert SandboxProvider.NONE.value == "none"


class TestSandboxStatus:
    """Tests for SandboxStatus enum."""

    def test_status_values(self) -> None:
        """Test status enum values."""
        assert SandboxStatus.CREATING.value == "creating"
        assert SandboxStatus.RUNNING.value == "running"
        assert SandboxStatus.STOPPED.value == "stopped"
        assert SandboxStatus.DESTROYED.value == "destroyed"
        assert SandboxStatus.ERROR.value == "error"


class TestNetworkMode:
    """Tests for NetworkMode enum."""

    def test_network_mode_values(self) -> None:
        """Test network mode enum values."""
        assert NetworkMode.DISABLED.value == "disabled"
        assert NetworkMode.HOST.value == "host"
        assert NetworkMode.BRIDGE.value == "bridge"
        assert NetworkMode.ISOLATED.value == "isolated"


class TestResourceLimits:
    """Tests for ResourceLimits dataclass."""

    def test_default_values(self) -> None:
        """Test default resource limits."""
        limits = ResourceLimits()
        assert limits.cpu_count == 1.0
        assert limits.memory_mb == 512
        assert limits.disk_mb == 1024
        assert limits.pids_limit == 100

    def test_to_docker_config(self) -> None:
        """Test conversion to Docker config."""
        limits = ResourceLimits(cpu_count=2.0, memory_mb=1024, pids_limit=50)
        docker_config = limits.to_docker_config()

        assert docker_config["nano_cpus"] == int(2.0 * 1e9)
        assert docker_config["mem_limit"] == "1024m"
        assert docker_config["pids_limit"] == 50


class TestSandboxConfig:
    """Tests for SandboxConfig dataclass."""

    def test_default_values(self) -> None:
        """Test default sandbox configuration."""
        config = SandboxConfig()
        assert config.provider == SandboxProvider.DOCKER
        assert config.image == "python:3.12-slim"
        assert config.working_dir == "/workspace"
        assert config.network_mode == NetworkMode.DISABLED
        assert config.timeout_seconds == 60
        assert config.auto_remove is True

    def test_from_dict(self) -> None:
        """Test creating config from dictionary."""
        data = {
            "provider": "docker",
            "image": "ubuntu:22.04",
            "network": "bridge",
            "timeout": 120,
            "resource_limits": {
                "cpu": 2.0,
                "memory_mb": 1024,
            },
        }
        config = SandboxConfig.from_dict(data)

        assert config.image == "ubuntu:22.04"
        assert config.network_mode == NetworkMode.BRIDGE
        assert config.timeout_seconds == 120
        assert config.resource_limits.cpu_count == 2.0
        assert config.resource_limits.memory_mb == 1024


class TestExecutionResult:
    """Tests for ExecutionResult dataclass."""

    def test_success_result(self) -> None:
        """Test creating success result."""
        result = ExecutionResult.success_result(
            stdout="Hello, World!",
            exit_code=0,
            duration_ms=100,
        )

        assert result.success is True
        assert result.exit_code == 0
        assert result.stdout == "Hello, World!"
        assert result.duration_ms == 100
        assert result.timed_out is False

    def test_failure_result(self) -> None:
        """Test creating failure result."""
        result = ExecutionResult.failure_result(
            error_message="Command not found",
            exit_code=127,
            stderr="bash: foo: command not found",
        )

        assert result.success is False
        assert result.exit_code == 127
        assert result.error_message == "Command not found"
        assert result.stderr == "bash: foo: command not found"

    def test_timeout_result(self) -> None:
        """Test creating timeout result."""
        result = ExecutionResult.failure_result(
            error_message="Timed out",
            timed_out=True,
        )

        assert result.success is False
        assert result.timed_out is True

    def test_output_property(self) -> None:
        """Test combined output property."""
        result = ExecutionResult(
            success=False,
            stdout="Some output",
            stderr="Some error",
            error_message="Failed",
        )

        output = result.output
        assert "Some output" in output
        assert "[stderr] Some error" in output
        assert "[error] Failed" in output


class TestSandboxInfo:
    """Tests for SandboxInfo dataclass."""

    def test_creation(self) -> None:
        """Test sandbox info creation."""
        info = SandboxInfo(
            sandbox_id="test-123",
            container_id="abc123def456",
            status=SandboxStatus.RUNNING,
        )

        assert info.sandbox_id == "test-123"
        assert info.container_id == "abc123def456"
        assert info.status == SandboxStatus.RUNNING

    def test_to_dict(self) -> None:
        """Test conversion to dictionary."""
        info = SandboxInfo(
            sandbox_id="test-123",
            status=SandboxStatus.RUNNING,
        )

        data = info.to_dict()
        assert data["sandbox_id"] == "test-123"
        assert data["status"] == "running"


# =============================================================================
# Exception Tests
# =============================================================================


class TestSandboxExceptions:
    """Tests for sandbox exceptions."""

    def test_sandbox_error_hierarchy(self) -> None:
        """Test exception hierarchy."""
        assert issubclass(SandboxCreationError, SandboxError)
        assert issubclass(SandboxNotFoundError, SandboxError)
        assert issubclass(SandboxExecutionError, SandboxError)
        assert issubclass(SandboxTimeoutError, SandboxError)

    def test_exception_messages(self) -> None:
        """Test exception messages."""
        error = SandboxCreationError("Docker not available")
        assert str(error) == "Docker not available"


# =============================================================================
# Docker Executor Tests (with mocking)
# =============================================================================


class TestDockerSandboxExecutor:
    """Tests for DockerSandboxExecutor."""

    @pytest.fixture
    def executor(self) -> DockerSandboxExecutor:
        """Create executor instance."""
        return DockerSandboxExecutor()

    def test_initialization(self, executor: DockerSandboxExecutor) -> None:
        """Test executor initialization."""
        assert executor._client is None
        assert executor._sandboxes == {}
        assert executor._containers == {}

    @patch("docker.from_env")
    def test_get_client_success(
        self, mock_from_env: MagicMock, executor: DockerSandboxExecutor
    ) -> None:
        """Test successful Docker client connection."""
        mock_client = MagicMock()
        mock_from_env.return_value = mock_client

        client = executor._get_client()

        assert client is mock_client
        mock_from_env.assert_called_once()
        mock_client.ping.assert_called_once()

    @patch("docker.from_env")
    def test_get_client_failure(
        self, mock_from_env: MagicMock, executor: DockerSandboxExecutor
    ) -> None:
        """Test Docker client connection failure."""
        mock_from_env.side_effect = Exception("Connection failed")

        with pytest.raises(SandboxCreationError):
            executor._get_client()

    def test_get_network_mode(self, executor: DockerSandboxExecutor) -> None:
        """Test network mode conversion."""
        assert executor._get_network_mode(NetworkMode.HOST) == "host"
        assert executor._get_network_mode(NetworkMode.BRIDGE) == "bridge"
        assert executor._get_network_mode(NetworkMode.DISABLED) == "none"
        assert executor._get_network_mode(NetworkMode.ISOLATED) == "none"


@pytest.mark.asyncio
class TestDockerSandboxExecutorAsync:
    """Async tests for DockerSandboxExecutor."""

    async def test_create_sandbox_no_docker(self) -> None:
        """Test sandbox creation when Docker is not available."""
        executor = DockerSandboxExecutor()

        with patch.object(
            executor, "_get_client", side_effect=SandboxCreationError("No Docker")
        ):
            with pytest.raises(SandboxCreationError):
                await executor.create(SandboxConfig())

    async def test_execute_sandbox_not_found(self) -> None:
        """Test execution with non-existent sandbox."""
        executor = DockerSandboxExecutor()

        with pytest.raises(SandboxNotFoundError):
            await executor.execute("nonexistent", "echo test")

    async def test_get_info_not_found(self) -> None:
        """Test get_info for non-existent sandbox."""
        executor = DockerSandboxExecutor()

        result = await executor.get_info("nonexistent")
        assert result is None

    async def test_stop_not_found(self) -> None:
        """Test stop for non-existent sandbox."""
        executor = DockerSandboxExecutor()

        result = await executor.stop("nonexistent")
        assert result is False

    async def test_destroy_not_found(self) -> None:
        """Test destroy for non-existent sandbox."""
        executor = DockerSandboxExecutor()

        result = await executor.destroy("nonexistent")
        assert result is False

    async def test_list_sandboxes_empty(self) -> None:
        """Test listing sandboxes when none exist."""
        executor = DockerSandboxExecutor()

        sandboxes = await executor.list_sandboxes()
        assert sandboxes == []

    async def test_cleanup_all_empty(self) -> None:
        """Test cleanup when no sandboxes exist."""
        executor = DockerSandboxExecutor()

        # Mock _get_client to avoid actual Docker connection
        with patch.object(executor, "_get_client") as mock_client:
            mock_docker = MagicMock()
            mock_docker.containers.list.return_value = []
            mock_client.return_value = mock_docker

            count = await executor.cleanup_all()
            assert count == 0


# =============================================================================
# Sandbox Manager Tests
# =============================================================================


class TestSandboxManager:
    """Tests for SandboxManager."""

    def test_parse_memory_mb(self) -> None:
        """Test memory parsing for MB."""
        from mini_opencode.tools.sandbox.manager import SandboxManager

        manager = SandboxManager.__new__(SandboxManager)
        assert manager._parse_memory("512M") == 512
        assert manager._parse_memory("1024m") == 1024

    def test_parse_memory_gb(self) -> None:
        """Test memory parsing for GB."""
        from mini_opencode.tools.sandbox.manager import SandboxManager

        manager = SandboxManager.__new__(SandboxManager)
        assert manager._parse_memory("1G") == 1024
        assert manager._parse_memory("2g") == 2048

    def test_parse_memory_int(self) -> None:
        """Test memory parsing for integer."""
        from mini_opencode.tools.sandbox.manager import SandboxManager

        manager = SandboxManager.__new__(SandboxManager)
        assert manager._parse_memory(512) == 512

    def test_is_enabled_false_when_none_provider(self) -> None:
        """Test is_enabled returns False for NONE provider."""
        from mini_opencode.tools.sandbox.manager import SandboxManager

        config = SandboxConfig(provider=SandboxProvider.NONE)
        manager = SandboxManager(config=config)

        assert manager.is_enabled is False

    def test_is_enabled_true_when_docker_provider(self) -> None:
        """Test is_enabled returns True for DOCKER provider."""
        from mini_opencode.tools.sandbox.manager import SandboxManager

        config = SandboxConfig(provider=SandboxProvider.DOCKER)
        manager = SandboxManager(config=config)

        assert manager.is_enabled is True

    def test_get_stats(self) -> None:
        """Test get_stats returns correct info."""
        from mini_opencode.tools.sandbox.manager import SandboxManager

        config = SandboxConfig(
            provider=SandboxProvider.DOCKER,
            image="python:3.11",
            timeout_seconds=120,
            network_mode=NetworkMode.BRIDGE,
        )
        manager = SandboxManager(config=config)

        stats = manager.get_stats()
        assert stats["enabled"] is True
        assert stats["provider"] == "docker"
        assert stats["image"] == "python:3.11"
        assert stats["timeout"] == 120
        assert stats["network_mode"] == "bridge"


@pytest.mark.asyncio
class TestSandboxManagerAsync:
    """Async tests for SandboxManager."""

    async def test_execute_when_disabled(self) -> None:
        """Test execute returns error when disabled."""
        from mini_opencode.tools.sandbox.manager import SandboxManager

        config = SandboxConfig(provider=SandboxProvider.NONE)
        manager = SandboxManager(config=config)

        result = await manager.execute("echo test")

        assert result.success is False
        assert "not enabled" in result.error_message

    async def test_execute_direct_success(self) -> None:
        """Test direct execution fallback."""
        from mini_opencode.tools.sandbox.manager import SandboxManager

        config = SandboxConfig(provider=SandboxProvider.NONE)
        manager = SandboxManager(config=config)

        result = await manager._execute_direct("echo hello", timeout=10)

        assert result.success is True
        assert "hello" in result.stdout

    async def test_execute_direct_timeout(self) -> None:
        """Test direct execution timeout."""
        from mini_opencode.tools.sandbox.manager import SandboxManager

        config = SandboxConfig(provider=SandboxProvider.NONE)
        manager = SandboxManager(config=config)

        # Use a very short timeout
        result = await manager._execute_direct("sleep 10", timeout=1)

        # Should timeout or fail
        assert result.success is False or result.timed_out is True

    async def test_cleanup_when_no_sandbox(self) -> None:
        """Test cleanup when no sandbox exists."""
        from mini_opencode.tools.sandbox.manager import SandboxManager

        config = SandboxConfig(provider=SandboxProvider.DOCKER)
        manager = SandboxManager(config=config)
        manager._current_sandbox_id = None

        await manager.cleanup()
        # Should not raise


# =============================================================================
# Integration Tests
# =============================================================================


class TestDefaultConfig:
    """Tests for default configuration."""

    def test_default_sandbox_config_exists(self) -> None:
        """Test DEFAULT_SANDBOX_CONFIG is available."""
        assert DEFAULT_SANDBOX_CONFIG is not None
        assert isinstance(DEFAULT_SANDBOX_CONFIG, SandboxConfig)

    def test_default_config_values(self) -> None:
        """Test default config has expected values."""
        assert DEFAULT_SANDBOX_CONFIG.provider == SandboxProvider.DOCKER
        assert DEFAULT_SANDBOX_CONFIG.image == "python:3.12-slim"
        assert DEFAULT_SANDBOX_CONFIG.network_mode == NetworkMode.DISABLED


class TestBashToolSandboxIntegration:
    """Tests for bash tool sandbox integration."""

    def test_sandbox_enabled_check(self) -> None:
        """Test _is_sandbox_enabled function."""
        from mini_opencode.tools.terminal.bash import _is_sandbox_enabled

        # Reset cached value
        import mini_opencode.tools.terminal.bash as bash_module
        bash_module._sandbox_enabled = None

        # Should return False by default (no config)
        with patch(
            "mini_opencode.tools.terminal.bash.get_config_section",
            return_value=None,
        ):
            bash_module._sandbox_enabled = None
            result = _is_sandbox_enabled()
            assert result is False

    def test_sandbox_enabled_when_configured(self) -> None:
        """Test _is_sandbox_enabled returns True when enabled in config."""
        from mini_opencode.tools.terminal.bash import _is_sandbox_enabled

        import mini_opencode.tools.terminal.bash as bash_module
        bash_module._sandbox_enabled = None

        with patch(
            "mini_opencode.tools.terminal.bash.get_config_section",
            return_value={"enabled": True},
        ):
            bash_module._sandbox_enabled = None
            result = _is_sandbox_enabled()
            assert result is True


# =============================================================================
# Edge Cases
# =============================================================================


class TestEdgeCases:
    """Tests for edge cases."""

    def test_execution_result_empty_output(self) -> None:
        """Test execution result with no output."""
        result = ExecutionResult(success=True)
        assert result.output == ""

    def test_sandbox_config_empty_mounts(self) -> None:
        """Test config with no mount paths."""
        config = SandboxConfig(mount_paths={})
        assert config.mount_paths == {}

    def test_resource_limits_fractional_cpu(self) -> None:
        """Test fractional CPU limits."""
        limits = ResourceLimits(cpu_count=0.5)
        docker_config = limits.to_docker_config()
        assert docker_config["nano_cpus"] == int(0.5 * 1e9)

    def test_sandbox_info_timestamps(self) -> None:
        """Test sandbox info timestamp handling."""
        info = SandboxInfo(sandbox_id="test")
        assert isinstance(info.created_at, datetime)
        assert info.started_at is None
        assert info.stopped_at is None
