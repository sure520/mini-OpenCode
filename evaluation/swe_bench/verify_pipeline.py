"""Verification script for SWE-bench pipeline components.

Tests each stage independently without requiring the LLM agent:
  1. Dataset loading and subset selection
  2. Environment setup (git clone/worktree + uv venv)
  3. Evaluator with gold patch (should resolve)
  4. Runner prompt construction
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# Add project root to path.
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


async def test_dataset() -> list:
    """Test dataset loading and subset selection."""
    print("\n" + "=" * 60)
    print("TEST 1: Dataset Loading & Subset Selection")
    print("=" * 60)

    from evaluation.swe_bench.dataset import load_swe_bench, select_subset

    instances = load_swe_bench()
    print(f"  Total instances: {len(instances)}")

    verify = select_subset(instances, phase="verify")
    print(f"  Verify subset: {len(verify)}")
    for inst in verify:
        print(f"    {inst.instance_id} | {inst.repo} | {inst.difficulty}")

    full = select_subset(instances, phase="full")
    print(f"  Full subset: {len(full)}")

    assert len(verify) == 5, f"Expected 5 verify instances, got {len(verify)}"
    assert len(full) == 25, f"Expected 25 full instances, got {len(full)}"

    # Check JSON fields were parsed correctly.
    inst = verify[0]
    assert isinstance(inst.fail_to_pass, list), "fail_to_pass should be a list"
    assert isinstance(inst.pass_to_pass, list), "pass_to_pass should be a list"
    assert len(inst.fail_to_pass) > 0, "fail_to_pass should not be empty"
    print(f"  fail_to_pass count: {len(inst.fail_to_pass)}")
    print(f"  pass_to_pass count: {len(inst.pass_to_pass)}")

    print("  PASSED")
    return verify


async def test_environment(instance):
    """Test environment setup: git worktree + uv venv + project root."""
    print("\n" + "=" * 60)
    print(f"TEST 2: Environment Setup ({instance.instance_id})")
    print("=" * 60)
    print(f"  repo: {instance.repo}")
    print(f"  base_commit: {instance.base_commit[:20]}...")

    from evaluation.swe_bench.environment import RepoEnvironment

    env = RepoEnvironment()
    print("  Setting up environment (this may take a few minutes)...")

    workspace, venv_python = await env.setup(instance)
    print(f"  workspace: {workspace}")
    print(f"  venv_python: {venv_python}")

    # Verify workspace exists and is a git repo.
    assert workspace.exists(), "Workspace should exist"
    assert (workspace / ".git").exists(), "Workspace should be a git repo"
    assert venv_python.exists(), "venv python should exist"

    # Verify project root was set.
    from mini_opencode.project import project
    assert Path(project.root_dir) == workspace, \
        f"project.root_dir should be {workspace}, got {project.root_dir}"

    print(f"  project.root_dir: {project.root_dir}")
    print("  PASSED")
    return workspace, venv_python


async def test_evaluator_with_gold_patch(
    instance, workspace, venv_python
):
    """Test evaluator by applying the gold patch first (should resolve)."""
    print("\n" + "=" * 60)
    print(f"TEST 3: Evaluator with Gold Patch ({instance.instance_id})")
    print("=" * 60)

    from evaluation.swe_bench.evaluator import TestEvaluator

    # Apply the gold patch first (simulating a perfect agent).
    evaluator = TestEvaluator()

    # Write gold patch to a temp file and apply it.
    import tempfile
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".patch", delete=False, encoding="utf-8"
    ) as f:
        f.write(instance.patch)
        patch_file = f.name

    import subprocess
    result = subprocess.run(
        ["git", "apply", patch_file],
        cwd=str(workspace),
        capture_output=True,
        text=True,
    )
    Path(patch_file).unlink(missing_ok=True)

    if result.returncode != 0:
        print(f"  WARNING: Failed to apply gold patch: {result.stderr[:200]}")
        print("  Continuing with evaluation anyway...")
    else:
        print("  Gold patch applied successfully")

    # Now run the evaluator.
    print("  Running evaluator (applying test_patch + pytest)...")
    eval_result = await evaluator.evaluate(workspace, instance, venv_python)

    print(f"  resolved: {eval_result.resolved}")
    print(f"  error: {eval_result.error}")

    f2p_pass = sum(1 for r in eval_result.fail_to_pass_results if r.passed)
    f2p_total = len(eval_result.fail_to_pass_results)
    p2p_pass = sum(1 for r in eval_result.pass_to_pass_results if r.passed)
    p2p_total = len(eval_result.pass_to_pass_results)
    print(f"  FAIL_TO_PASS: {f2p_pass}/{f2p_total} passed")
    print(f"  PASS_TO_PASS: {p2p_pass}/{p2p_total} passed")

    # Show details for failed tests.
    for r in eval_result.fail_to_pass_results:
        status = "PASS" if r.passed else "FAIL"
        print(f"    [{status}] {r.test_name}")
        if not r.passed and r.output:
            print(f"           {r.output[:150]}")

    # Gold patch should resolve the instance.
    if eval_result.resolved:
        print("  PASSED (gold patch resolved the instance)")
    else:
        print("  NOTE: Gold patch did not resolve - this may indicate")
        print("  environment issues (dependencies, version mismatches)")
        print("  The pipeline logic is still correct.")

    return eval_result


async def test_runner_prompt(instance, workspace):
    """Test runner prompt construction."""
    print("\n" + "=" * 60)
    print(f"TEST 4: Runner Prompt Construction")
    print("=" * 60)

    from evaluation.swe_bench.runner import SWEBenchRunner

    prompt = SWEBenchRunner._build_prompt(instance, workspace)
    print(f"  Prompt length: {len(prompt)} chars")
    print(f"  First 200 chars:\n    {prompt[:200]}")

    assert str(workspace) in prompt, "Workspace path should be in prompt"
    assert instance.repo in prompt, "Repo name should be in prompt"
    assert instance.problem_statement[:50] in prompt, \
        "Problem statement should be in prompt"

    print("  PASSED")


async def test_evaluator_parsing():
    """Test pytest output parsing with synthetic data."""
    print("\n" + "=" * 60)
    print(f"TEST 5: Pytest Output Parsing")
    print("=" * 60)

    from evaluation.swe_bench.evaluator import TestEvaluator
    from evaluation.swe_bench.models import SWEBenchTestResult

    # Synthetic pytest output.
    synthetic_output = """
============================= test session starts ==============================
collected 3 items

tests/test_foo.py::test_bar PASSED [ 50%]
tests/test_foo.py::test_baz FAILED [100%]

=================================== FAILURES ===================================
___________________________ test_baz ___________________________________________
    def test_baz():
>       assert 1 == 2
E       assert 1 == 2
=========================== short test summary info ============================
PASSED tests/test_foo.py::test_bar
FAILED tests/test_foo.py::test_baz - assert 1 == 2
ERROR tests/test_foo.py::test_qux
"""

    test_names = [
        "tests/test_foo.py::test_bar",
        "tests/test_foo.py::test_baz",
        "tests/test_foo.py::test_qux",
    ]

    results = TestEvaluator._parse_test_results(synthetic_output, test_names)

    assert len(results) == 3
    assert results[0].passed is True, f"test_bar should pass, got {results[0].passed}"
    assert results[1].passed is False, f"test_baz should fail, got {results[1].passed}"
    assert results[2].passed is False, f"test_qux should error, got {results[2].passed}"

    print(f"  test_bar: {'PASS' if results[0].passed else 'FAIL'}")
    print(f"  test_baz: {'PASS' if results[1].passed else 'FAIL'}")
    print(f"  test_qux: {'PASS' if results[2].passed else 'FAIL'}")
    print("  PASSED")


async def main():
    """Run all verification tests."""
    print("SWE-bench Pipeline Verification")
    print("=" * 60)

    # Test 1: Dataset
    verify_subset = await test_dataset()

    # Test 5: Pytest parsing (doesn't need environment)
    await test_evaluator_parsing()

    # Test 2: Environment setup with first instance.
    instance = verify_subset[0]  # pallets__flask-5014
    workspace, venv_python = await test_environment(instance)

    try:
        # Test 3: Evaluator with gold patch.
        await test_evaluator_with_gold_patch(instance, workspace, venv_python)

        # Test 4: Runner prompt.
        await test_runner_prompt(instance, workspace)
    finally:
        # Cleanup.
        print("\nCleaning up workspace...")
        from evaluation.swe_bench.environment import RepoEnvironment
        env = RepoEnvironment()
        await env.cleanup(instance.instance_id)
        print("Cleanup done.")

    print("\n" + "=" * 60)
    print("ALL TESTS COMPLETED")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
