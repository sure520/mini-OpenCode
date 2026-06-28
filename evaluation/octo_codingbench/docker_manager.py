"""Docker container manager for OctoCodingBench evaluation.

Each OctoCodingBench task specifies a Docker image and workspace path.
This module manages container lifecycle: pull images, start containers,
mount workspace volumes, and cleanup.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class ContainerInfo:
    """Information about a running Docker container.

    Attributes:
        container_id: Docker container ID.
        image: Docker image name.
        workspace_path: Path to workspace inside the container.
    """

    container_id: str
    image: str
    workspace_path: str


class DockerManager:
    """Manages Docker containers for OctoCodingBench tasks.

    Provides async methods to pull images, start/stop containers,
    and execute commands inside containers.

    Args:
        network_mode: Docker network mode (``"bridge"``, ``"host"``, ``"none"``).
    """

    def __init__(self, network_mode: str = "bridge") -> None:
        self._network_mode = network_mode
        self._containers: dict[str, ContainerInfo] = {}

    async def pull_image(self, image: str) -> bool:
        """Pull a Docker image if not already available locally.

        Args:
            image: Docker image name (e.g., ``"minimaxai/feedfeed:md_course_builder"``).

        Returns:
            True if pull succeeded or image already exists.
        """
        logger.info("docker.pull_image", image=image)
        proc = await asyncio.create_subprocess_exec(
            "docker",
            "image",
            "inspect",
            image,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        if await proc.wait() == 0:
            logger.debug("docker.image_exists", image=image)
            return True

        # Pull the image
        proc = await asyncio.create_subprocess_exec(
            "docker",
            "pull",
            image,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            logger.error(
                "docker.pull_failed",
                image=image,
                stderr=stderr.decode()[:500],
            )
            return False

        logger.info("docker.pull_success", image=image)
        return True

    async def start_container(
        self,
        instance_id: str,
        image: str,
        workspace_path: str,
    ) -> ContainerInfo | None:
        """Start a Docker container for a task.

        Args:
            instance_id: Task identifier (used as container name suffix).
            image: Docker image name.
            workspace_path: Expected workspace path inside the container.

        Returns:
            :class:`ContainerInfo` or None on failure.
        """
        container_name = f"octo_eval_{instance_id.replace('/', '_').replace(':', '_')}"

        # Stop existing container if any
        await self._stop_container(container_name)

        # Start new container
        proc = await asyncio.create_subprocess_exec(
            "docker",
            "run",
            "-d",
            "--name",
            container_name,
            "--network",
            self._network_mode,
            "-w",
            workspace_path,
            image,
            "sleep",
            "3600",  # Keep alive for 1 hour
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            logger.error(
                "docker.start_failed",
                instance_id=instance_id,
                stderr=stderr.decode()[:500],
            )
            return None

        container_id = stdout.decode().strip()
        info = ContainerInfo(
            container_id=container_id,
            image=image,
            workspace_path=workspace_path,
        )
        self._containers[instance_id] = info
        logger.info(
            "docker.container_started",
            instance_id=instance_id,
            container_id=container_id[:12],
        )
        return info

    async def exec_command(
        self,
        instance_id: str,
        command: str,
        timeout: int = 60,
    ) -> tuple[int, str, str]:
        """Execute a command inside a running container.

        Args:
            instance_id: Task identifier.
            command: Shell command to execute.
            timeout: Timeout in seconds.

        Returns:
            Tuple of (return_code, stdout, stderr).
        """
        info = self._containers.get(instance_id)
        if not info:
            return -1, "", f"No container for instance {instance_id}"

        try:
            proc = await asyncio.create_subprocess_exec(
                "docker",
                "exec",
                info.container_id[:12],
                "bash",
                "-c",
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )
            return (
                proc.returncode or 0,
                stdout.decode()[:5000],
                stderr.decode()[:5000],
            )
        except asyncio.TimeoutError:
            return -1, "", f"Command timed out after {timeout}s"
        except Exception as e:
            return -1, "", str(e)

    async def stop_container(self, instance_id: str) -> None:
        """Stop and remove a container.

        Args:
            instance_id: Task identifier.
        """
        info = self._containers.pop(instance_id, None)
        if info:
            await self._stop_container(info.container_id[:12])

    async def stop_all(self) -> None:
        """Stop and remove all managed containers."""
        for instance_id in list(self._containers.keys()):
            await self.stop_container(instance_id)

    async def _stop_container(self, container_ref: str) -> None:
        """Force stop and remove a container by ID or name."""
        # Stop
        proc = await asyncio.create_subprocess_exec(
            "docker",
            "stop",
            "-t",
            "5",
            container_ref,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()

        # Remove
        proc = await asyncio.create_subprocess_exec(
            "docker",
            "rm",
            "-f",
            container_ref,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()
