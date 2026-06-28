"""Repository environment manager for SWE-bench evaluation.

Handles git clone (cached per repo), worktree creation per instance,
and uv-managed virtual environments. Also sets the global ``project``
singleton and shared shell cwd so the agent's tools operate in the
correct workspace directory.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import structlog

from evaluation.swe_bench.models import SWEBenchInstance

logger = structlog.get_logger(__name__)

# Base directory for all SWE-bench evaluation artifacts.
BASE_DIR = Path(r"D:\python\code\miniopencode_test\minicode_test\swe_bench")
REPOS_DIR = BASE_DIR / "repos"
WORKSPACES_DIR = BASE_DIR / "workspaces"

# HTTP proxy for git clone (China network environment).
GIT_PROXY = "http://127.0.0.1:7897"

# Per-repo additional pip constraints for SWE-bench Verified repos.
# These pin dependency versions that are compatible with the repo's
# test suite but may not be the latest available.
REPO_CONSTRAINTS: dict[str, list[str]] = {
    "pallets/flask": ["werkzeug<3"],  # Flask 2.3 uses werkzeug.__version__
    # Add more repos as discovered during testing.
}


class RepoEnvironment:
    """Manages git repositories and virtual environments for SWE-bench.

    Each unique repo is cloned once into ``REPOS_DIR``. For every
    instance, a git worktree is created at the specified ``base_commit``,
    a ``.venv`` is set up via ``uv``, and the global project/shell state
    is pointed at the workspace.
    """

    def __init__(
        self,
        base_dir: Path | str | None = None,
        git_proxy: str | None = None,
    ) -> None:
        """Initialize the environment manager.

        Args:
            base_dir: Root directory for repos/workspaces. Defaults to
                :data:`BASE_DIR`.
            git_proxy: HTTP proxy for git operations. Defaults to
                :data:`GIT_PROXY`.
        """
        self._base_dir = Path(base_dir) if base_dir else BASE_DIR
        self._repos_dir = self._base_dir / "repos"
        self._workspaces_dir = self._base_dir / "workspaces"
        self._git_proxy = git_proxy or GIT_PROXY

        self._repos_dir.mkdir(parents=True, exist_ok=True)
        self._workspaces_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def setup(self, instance: SWEBenchInstance) -> tuple[Path, Path]:
        """Prepare a workspace for the given instance.

        Steps:
            1. Ensure the repo is cloned (cached).
            2. Create a git worktree at ``base_commit``.
            3. Create a ``.venv`` via ``uv venv``.
            4. Install the repo in editable mode via ``uv pip install``.
            5. Set ``project.root_dir`` and shared shell cwd.

        Args:
            instance: The SWE-bench instance to prepare.

        Returns:
            A tuple of ``(workspace_path, venv_python_path)``.
        """
        repo_cache = self._repos_dir / instance.repo.replace("/", "__")

        # 1. Clone repo if not cached.
        if not repo_cache.exists():
            await self._clone_repo(instance.repo, repo_cache)

        # 2. Create worktree at base_commit.
        workspace = self._workspaces_dir / instance.instance_id
        if workspace.exists():
            # Clean up any leftover workspace.
            await self._run_command(
                f'git worktree remove "{workspace}" --force',
                cwd=repo_cache,
                timeout=30,
            )
            # Also prune just in case.
            await self._run_command(
                "git worktree prune",
                cwd=repo_cache,
                timeout=15,
            )

        await self._run_command(
            f'git worktree add "{workspace}" {instance.base_commit}',
            cwd=repo_cache,
            timeout=60,
        )
        logger.info("swe_bench.worktree_created", instance_id=instance.instance_id, workspace=str(workspace))

        # 3. Create venv.
        venv_path = workspace / ".venv"
        await self._run_command(
            f'uv venv "{venv_path}"',
            cwd=workspace,
            timeout=60,
        )

        # Determine the venv python executable.
        if sys.platform == "win32":
            venv_python = venv_path / "Scripts" / "python.exe"
        else:
            venv_python = venv_path / "bin" / "python"

        # 4. Install repo in editable mode + test dependencies.
        install_cmd = f'uv pip install -e . --python "{venv_python}"'
        await self._run_command(
            install_cmd,
            cwd=workspace,
            timeout=300,  # 5 min for install
        )

        # Install pytest (required for SWE-bench test-driven evaluation).
        # Pin to 7.x for compatibility with SWE-bench Verified repos,
        # which were all created before pytest 8.0's API changes
        # (e.g. monkeypatch.notset was removed in pytest 8).
        await self._run_command(
            f'uv pip install "pytest>=7,<8" --python "{venv_python}"',
            cwd=workspace,
            timeout=60,
        )

        # Apply per-repo dependency constraints (e.g. werkzeug<3 for Flask).
        constraints = REPO_CONSTRAINTS.get(instance.repo, [])
        for constraint in constraints:
            await self._run_command(
                f'uv pip install "{constraint}" --python "{venv_python}"',
                cwd=workspace,
                timeout=60,
            )

        logger.info("swe_bench.venv_ready", instance_id=instance.instance_id)

        # 5. Set project root and shell cwd.
        self._set_project_root(workspace)

        return workspace, venv_python

    async def cleanup(self, instance_id: str) -> None:
        """Remove the worktree for the given instance.

        Args:
            instance_id: The SWE-bench instance ID.
        """
        workspace = self._workspaces_dir / instance_id
        if not workspace.exists():
            return

        # Find the repo cache to remove the worktree properly.
        # We try all repos; the correct one will succeed.
        for repo_dir in self._repos_dir.iterdir():
            if not repo_dir.is_dir():
                continue
            try:
                await self._run_command(
                    f'git worktree remove "{workspace}" --force',
                    cwd=repo_dir,
                    timeout=30,
                )
                await self._run_command(
                    "git worktree prune",
                    cwd=repo_dir,
                    timeout=15,
                )
                break
            except Exception:
                continue

        # Fallback: force-remove the directory.
        if workspace.exists():
            import shutil
            shutil.rmtree(workspace, ignore_errors=True)

        logger.info("swe_bench.workspace_cleaned", instance_id=instance_id)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _clone_repo(self, repo: str, dest: Path) -> None:
        """Clone a GitHub repository (with proxy)."""
        url = f"https://github.com/{repo}.git"
        proxy_args = f'-c http.proxy="{self._git_proxy}" -c https.proxy="{self._git_proxy}"'
        cmd = f'git {proxy_args} clone --filter=blob:none {url} "{dest}"'
        logger.info("swe_bench.cloning_repo", repo=repo, dest=str(dest))
        await self._run_command(cmd, cwd=self._repos_dir, timeout=600)

    async def _run_command(
        self,
        command: str,
        cwd: Path,
        timeout: int = 120,
    ) -> str:
        """Execute a shell command and return stdout.

        Args:
            command: The command string.
            cwd: Working directory.
            timeout: Maximum wait in seconds.

        Returns:
            stdout output (string).

        Raises:
            RuntimeError: If the command exits with a non-zero code.
        """
        proc = await asyncio.create_subprocess_shell(
            command,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            raise RuntimeError(
                f"Command timed out after {timeout}s: {command[:120]}"
            )

        stdout_str = stdout.decode("utf-8", errors="replace") if stdout else ""
        stderr_str = stderr.decode("utf-8", errors="replace") if stderr else ""

        if proc.returncode != 0:
            raise RuntimeError(
                f"Command failed (exit {proc.returncode}): {command[:120]}\n"
                f"stderr: {stderr_str[:500]}"
            )

        return stdout_str

    def _set_project_root(self, workspace: Path) -> None:
        """Set the global project root and shared shell cwd.

        This ensures the agent's bash/read/write tools operate in the
        workspace directory.

        Args:
            workspace: The workspace directory path.
        """
        from mini_opencode.project import project

        project.set_root_dir(workspace)

        # Also update the shared shell's cwd.
        try:
            from mini_opencode.services.shell import get_shared_shell

            shell = get_shared_shell()
            # WindowsShell tracks cwd via cd interceptor.
            # We set _cwd directly for immediate effect.
            if hasattr(shell, "_cwd"):
                shell._cwd = str(workspace)  # type: ignore[attr-defined]
        except Exception as e:
            logger.warning("swe_bench.shell_cwd_set_failed", error=str(e))
