"""Test-driven evaluator for SWE-bench.

Pure test-based evaluation: applies the test_patch, runs pytest for
FAIL_TO_PASS and PASS_TO_PASS test IDs, and determines whether the
instance is resolved. No LLM judge is needed.
"""

from __future__ import annotations

import asyncio
import re
import sys
import tempfile
from pathlib import Path

import structlog

from evaluation.swe_bench.models import (
    SWEBenchInstance,
    SWEBenchResult,
    SWEBenchTestResult,
)

logger = structlog.get_logger(__name__)

# Maximum time to run all tests for a single instance.
TEST_TIMEOUT = 300  # 5 minutes


class TestEvaluator:
    """Evaluate SWE-bench instances via pytest.

    The evaluator:
        1. Captures the agent's git diff (the candidate patch).
        2. Applies the ``test_patch`` (adds/modifies test files).
        3. Runs pytest for each FAIL_TO_PASS test.
        4. Runs pytest for each PASS_TO_PASS test.
        5. Determines ``resolved`` status.
    """

    async def evaluate(
        self,
        workspace: Path,
        instance: SWEBenchInstance,
        venv_python: Path,
    ) -> SWEBenchResult:
        """Run test-driven evaluation for a single instance.

        Args:
            workspace: The git worktree directory where the agent worked.
            instance: The SWE-bench instance definition.
            venv_python: Path to the venv's Python executable.

        Returns:
            A :class:`SWEBenchResult` with per-test outcomes.
        """
        try:
            # 1. Capture agent's changes.
            agent_patch = await self._git_diff(workspace)

            # 2. Apply test_patch.
            patch_applied = await self._apply_patch(
                workspace, instance.test_patch
            )
            if not patch_applied:
                return SWEBenchResult(
                    instance_id=instance.instance_id,
                    resolved=False,
                    error="Failed to apply test_patch",
                    agent_patch=agent_patch,
                )

            # 3. Run FAIL_TO_PASS tests.
            f2p_results = await self._run_tests(
                workspace, venv_python, instance.fail_to_pass
            )

            # 4. Run PASS_TO_PASS tests.
            p2p_results = await self._run_tests(
                workspace, venv_python, instance.pass_to_pass
            )

            # 5. Determine resolved.
            f2p_all_pass = all(r.passed for r in f2p_results) if f2p_results else False
            p2p_all_pass = all(r.passed for r in p2p_results) if p2p_results else True
            resolved = f2p_all_pass and p2p_all_pass

            logger.info(
                "swe_bench.evaluated",
                instance_id=instance.instance_id,
                resolved=resolved,
                f2p_pass=sum(1 for r in f2p_results if r.passed),
                f2p_total=len(f2p_results),
                p2p_pass=sum(1 for r in p2p_results if r.passed),
                p2p_total=len(p2p_results),
            )

            return SWEBenchResult(
                instance_id=instance.instance_id,
                resolved=resolved,
                fail_to_pass_results=f2p_results,
                pass_to_pass_results=p2p_results,
                agent_patch=agent_patch,
            )

        except Exception as e:
            logger.error(
                "swe_bench.eval_error",
                instance_id=instance.instance_id,
                error=str(e),
            )
            return SWEBenchResult(
                instance_id=instance.instance_id,
                resolved=False,
                error=str(e),
            )

    # ------------------------------------------------------------------
    # Git operations
    # ------------------------------------------------------------------

    async def _git_diff(self, workspace: Path) -> str:
        """Capture the agent's changes as a unified diff.

        Args:
            workspace: The git worktree directory.

        Returns:
            The ``git diff`` output (may be empty if agent made no changes).
        """
        stdout, _ = await self._run_subprocess(
            ["git", "diff", "HEAD"],
            cwd=workspace,
            timeout=30,
        )
        return stdout

    async def _apply_patch(self, workspace: Path, patch: str) -> bool:
        """Apply a unified diff patch to the workspace.

        Uses ``git apply`` — first tries a clean apply, then falls back
        to ``--reject`` for partial application if the clean apply fails.

        Args:
            workspace: The git worktree directory.
            patch: The unified diff patch text.

        Returns:
            True if the patch was applied (fully or partially), False if
            it could not be applied at all.
        """
        if not patch.strip():
            logger.warning("swe_bench.empty_test_patch")
            return True

        # Write patch to a temp file for `git apply`.
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".patch", delete=False, encoding="utf-8"
        ) as f:
            f.write(patch)
            patch_file = f.name

        try:
            # First try a clean apply.
            try:
                await self._run_subprocess(
                    ["git", "apply", "--verbose", patch_file],
                    cwd=workspace,
                    timeout=30,
                    check=True,
                )
                return True
            except RuntimeError:
                # Clean apply failed; try with --reject for partial.
                logger.warning(
                    "swe_bench.patch_clean_apply_failed",
                    patch_preview=patch[:200],
                )
                await self._run_subprocess(
                    ["git", "apply", "--reject", patch_file],
                    cwd=workspace,
                    timeout=30,
                    check=False,
                )
                logger.warning("swe_bench.patch_partial_apply")
                return True
        except Exception as e:
            logger.error("swe_bench.patch_apply_failed", error=str(e))
            return False
        finally:
            Path(patch_file).unlink(missing_ok=True)

    # ------------------------------------------------------------------
    # Test execution
    # ------------------------------------------------------------------

    async def _run_tests(
        self,
        workspace: Path,
        venv_python: Path,
        test_names: list[str],
    ) -> list[SWEBenchTestResult]:
        """Run a set of pytest tests and parse results.

        Runs all tests in a single pytest invocation for efficiency.
        Parses the output to determine per-test pass/fail status.

        Args:
            workspace: The git worktree directory.
            venv_python: Path to the venv's Python executable.
            test_names: List of pytest node IDs.

        Returns:
            A list of :class:`SWEBenchTestResult`, one per test.
        """
        if not test_names:
            return []

        # Run all tests in one invocation.
        cmd = [
            str(venv_python),
            "-m",
            "pytest",
            *test_names,
            "--tb=short",
            "-q",
            "--no-header",
            "-rA",  # Show all test outcomes per-test
        ]

        stdout, stderr = await self._run_subprocess(
            cmd,
            cwd=workspace,
            timeout=TEST_TIMEOUT,
            check=False,  # pytest returns non-zero if any test fails
        )

        combined_output = stdout + "\n" + stderr
        return self._parse_test_results(combined_output, test_names)

    @staticmethod
    def _parse_test_results(
        output: str,
        test_names: list[str],
    ) -> list[SWEBenchTestResult]:
        """Parse pytest output to determine per-test pass/fail.

        Pytest ``-rA`` output uses single-character prefixes:
            ``.`` = passed, ``F`` = failed, ``E`` = error,
            ``s`` = skipped, ``x`` = xfail, ``X`` = xpass.

        The summary lines look like::

            ====== short test summary info ======
            PASSED tests/test_foo.py::test_bar
            FAILED tests/test_foo.py::test_baz - ValueError: ...
            ERROR tests/test_foo.py::test_qux

        Args:
            output: The full pytest stdout+stderr.
            test_names: The expected test IDs.

        Returns:
            One :class:`SWEBenchTestResult` per expected test.
        """
        # Build a status map from the output.
        status_map: dict[str, bool] = {}

        # Match "PASSED <test_id>" lines.
        for match in re.finditer(r"^PASSED\s+(.+?)(?:\s+-\s+.+)?$", output, re.MULTILINE):
            status_map[match.group(1).strip()] = True

        # Match "FAILED <test_id>" lines.
        for match in re.finditer(r"^FAILED\s+(.+?)(?:\s+-\s+.+)?$", output, re.MULTILINE):
            status_map[match.group(1).strip()] = False

        # Match "ERROR <test_id>" lines.
        for match in re.finditer(r"^ERROR\s+(.+?)(?:\s+-\s+.+)?$", output, re.MULTILINE):
            status_map[match.group(1).strip()] = False

        # Also check the dot/letter summary line (e.g. ".F.s").
        # This is a fallback if -rA format isn't available.
        # The short test summary is more reliable.

        results: list[SWEBenchTestResult] = []
        for test_name in test_names:
            passed = status_map.get(test_name)
            if passed is None:
                # Try matching by the last component of the test name.
                short_name = test_name.split("::")[-1]
                for key, val in status_map.items():
                    if short_name in key:
                        passed = val
                        break

            if passed is None:
                # If we can't find the test in the output, assume it
                # wasn't collected (treat as failure).
                results.append(SWEBenchTestResult(
                    test_name=test_name,
                    passed=False,
                    output=f"Test not found in pytest output: {test_name}",
                ))
            else:
                # Extract relevant error output for failed tests.
                test_output = ""
                if not passed:
                    # Try to extract the failure message for this test.
                    pattern = re.compile(
                        rf"^(FAILED\s+{re.escape(test_name)}.*?)(?:$)",
                        re.MULTILINE,
                    )
                    m = pattern.search(output)
                    if m:
                        test_output = m.group(1)[:500]

                results.append(SWEBenchTestResult(
                    test_name=test_name,
                    passed=passed,
                    output=test_output,
                ))

        return results

    # ------------------------------------------------------------------
    # Subprocess helper
    # ------------------------------------------------------------------

    @staticmethod
    async def _run_subprocess(
        cmd: list[str],
        cwd: Path,
        timeout: int = 120,
        check: bool = True,
    ) -> tuple[str, str]:
        """Run a subprocess and return (stdout, stderr).

        Args:
            cmd: Command as a list of arguments.
            cwd: Working directory.
            timeout: Maximum wait in seconds.
            check: If True, raise on non-zero exit.

        Returns:
            Tuple of (stdout, stderr) as strings.
        """
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            raise RuntimeError(
                f"Command timed out after {timeout}s: {' '.join(cmd[:5])}"
            )

        stdout = stdout_b.decode("utf-8", errors="replace") if stdout_b else ""
        stderr = stderr_b.decode("utf-8", errors="replace") if stderr_b else ""

        if check and proc.returncode != 0:
            raise RuntimeError(
                f"Command failed (exit {proc.returncode}): "
                f"{' '.join(cmd[:5])}\nstderr: {stderr[:500]}"
            )

        return stdout, stderr
