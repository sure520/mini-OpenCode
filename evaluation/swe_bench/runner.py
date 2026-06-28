"""SWEBenchRunner — orchestrates end-to-end SWE-bench evaluation.

Coordinates RepoEnvironment (git/uv setup), AgentBridge (agent invocation),
TestEvaluator (pytest-based scoring), TrajectoryAnalyzer, and optional
HybridJudge into a single pipeline.
Supports incremental persistence for resume capability.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import structlog

from evaluation.agent_bridge import AgentBridge
from evaluation.swe_bench.environment import RepoEnvironment
from evaluation.swe_bench.evaluator import TestEvaluator
from evaluation.swe_bench.models import (
    SWEBenchInstance,
    SWEBenchResult,
    SWEBenchSuiteResult,
)
from evaluation.swe_bench.trajectory_analyzer import TrajectoryAnalyzer

logger = structlog.get_logger(__name__)

# Default agent timeout: 30 minutes per instance.
DEFAULT_TIMEOUT = 1800


class SWEBenchRunner:
    """End-to-end SWE-bench evaluation runner.

    For each instance:
        1. RepoEnvironment.setup — clone, worktree, venv, project root.
        2. AgentBridge.invoke — agent works in the repo.
        3. TestEvaluator.evaluate — apply test_patch, run pytest.
        4. RepoEnvironment.cleanup — remove worktree.

    Results are persisted after each instance for resume capability.
    """

    def __init__(
        self,
        agent_bridge: AgentBridge,
        env_manager: RepoEnvironment,
        test_evaluator: TestEvaluator,
        results_dir: Path | str | None = None,
        agent_timeout: int = DEFAULT_TIMEOUT,
        trajectory_analyzer: TrajectoryAnalyzer | None = None,
        hybrid_judge: Any | None = None,
    ) -> None:
        """Initialize the runner.

        Args:
            agent_bridge: The AgentBridge for invoking the LangGraph agent.
            env_manager: The RepoEnvironment for git/venv management.
            test_evaluator: The TestEvaluator for test-driven scoring.
            results_dir: Directory for persisting results.
            agent_timeout: Per-instance agent timeout in seconds.
            trajectory_analyzer: Optional TrajectoryAnalyzer for trajectory metrics.
                If None, a default instance is created when trajectory analysis is
                enabled via :meth:`run_subset` or :meth:`run_single`.
            hybrid_judge: Optional HybridJudge for semantic evaluation.
                When provided, each instance also gets LLM-as-Judge scoring.
        """
        self._bridge = agent_bridge
        self._env = env_manager
        self._evaluator = test_evaluator
        self._results_dir = Path(results_dir) if results_dir else Path("swe_bench_results")
        self._agent_timeout = agent_timeout
        self._results_dir.mkdir(parents=True, exist_ok=True)
        self._trajectory_analyzer = trajectory_analyzer
        self._hybrid_judge = hybrid_judge

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def run_subset(
        self,
        instances: list[SWEBenchInstance],
        phase: str = "full",
        resume: bool = False,
        enable_trajectory: bool = True,
        enable_judge: bool = False,
    ) -> SWEBenchSuiteResult:
        """Run evaluation for a subset of instances.

        Args:
            instances: The instances to evaluate.
            phase: Phase label for result file naming (e.g. "verify", "full").
            resume: If True, skip instances already in the results file.
            enable_trajectory: If True, run TrajectoryAnalyzer on each instance.
            enable_judge: If True, run HybridJudge on each instance (requires
                ``hybrid_judge`` to be set in the constructor).

        Returns:
            Aggregated :class:`SWEBenchSuiteResult`.
        """
        results: list[SWEBenchResult] = []

        # Resume: load existing results.
        if resume:
            results = self._load_existing_results(phase)
        completed_ids = {r.instance_id for r in results}
        pending = [i for i in instances if i.instance_id not in completed_ids]

        logger.info(
            "swe_bench.run_start",
            phase=phase,
            total=len(instances),
            pending=len(pending),
            completed=len(completed_ids),
        )

        # SWE-bench must run sequentially (project global singleton).
        for i, instance in enumerate(pending, 1):
            logger.info(
                "swe_bench.instance_start",
                phase=phase,
                progress=f"{i}/{len(pending)}",
                instance_id=instance.instance_id,
                repo=instance.repo,
                difficulty=instance.difficulty,
            )

            try:
                result = await self.run_single(
                    instance,
                    enable_trajectory=enable_trajectory,
                    enable_judge=enable_judge,
                )
            except Exception as e:
                logger.error(
                    "swe_bench.instance_error",
                    instance_id=instance.instance_id,
                    error=str(e),
                )
                result = SWEBenchResult(
                    instance_id=instance.instance_id,
                    resolved=False,
                    error=str(e),
                )

            results.append(result)
            self._persist_incremental(results, phase)

            status = "RESOLVED" if result.resolved else "UNRESOLVED"
            if result.error:
                status = f"ERROR: {result.error[:80]}"
            logger.info(
                "swe_bench.instance_done",
                instance_id=instance.instance_id,
                status=status,
                elapsed_ms=round(result.elapsed_ms, 0),
            )

        return self._aggregate(results, phase)

    async def run_single(
        self,
        instance: SWEBenchInstance,
        enable_trajectory: bool = True,
        enable_judge: bool = False,
    ) -> SWEBenchResult:
        """Run evaluation for a single SWE-bench instance.

        Args:
            instance: The instance to evaluate.
            enable_trajectory: If True, analyze the agent's tool trajectory.
            enable_judge: If True, run HybridJudge for semantic scoring.

        Returns:
            A :class:`SWEBenchResult` with test outcomes and optional
            trajectory / judge data.
        """
        # 1. Environment setup.
        workspace, venv_python = await self._env.setup(instance)

        try:
            # 2. Construct prompt.
            prompt = self._build_prompt(instance, workspace)

            # 3. Invoke agent.
            bridge_result = await self._bridge.invoke(
                prompt=prompt,
                timeout_seconds=self._agent_timeout,
            )

            if bridge_result.error:
                logger.warning(
                    "swe_bench.agent_error",
                    instance_id=instance.instance_id,
                    error=bridge_result.error,
                )

            # 4. Test evaluation.
            result = await self._evaluator.evaluate(
                workspace, instance, venv_python
            )

            # Attach agent metadata.
            result.agent_output = bridge_result.output
            result.tool_trace = bridge_result.tool_trace
            result.elapsed_ms = bridge_result.elapsed_ms

            # 5. Trajectory analysis (default ON).
            if enable_trajectory:
                await self._run_trajectory_analysis(
                    result, instance, bridge_result, workspace
                )

            # 6. HybridJudge evaluation (optional).
            if enable_judge and self._hybrid_judge is not None:
                await self._run_hybrid_judge(
                    result, instance, bridge_result
                )

            return result

        finally:
            # 7. Cleanup (always, even on error).
            await self._env.cleanup(instance.instance_id)

    # ------------------------------------------------------------------
    # Trajectory analysis
    # ------------------------------------------------------------------

    async def _run_trajectory_analysis(
        self,
        result: SWEBenchResult,
        instance: SWEBenchInstance,
        bridge_result: Any,
        workspace: Path,
    ) -> None:
        """Run TrajectoryAnalyzer and attach metrics to result.

        Args:
            result: The SWEBenchResult to enrich.
            instance: The SWE-bench instance.
            bridge_result: The AgentBridge result with tool_trace.
            workspace: The git workspace for diff extraction.
        """
        analyzer = self._trajectory_analyzer or TrajectoryAnalyzer()

        # Try to get git diff for modification metrics.
        git_diff = result.agent_patch or ""
        if not git_diff:
            try:
                proc = await asyncio.create_subprocess_exec(
                    "git", "diff", "HEAD",
                    cwd=workspace,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
                git_diff = stdout.decode("utf-8", errors="replace")
            except Exception:
                pass

        metrics = analyzer.analyze(
            tool_trace=bridge_result.tool_trace,
            agent_output=bridge_result.output,
            elapsed_ms=bridge_result.elapsed_ms,
            git_diff=git_diff,
        )

        result.trajectory = metrics.to_dict()

        logger.info(
            "swe_bench.trajectory_analyzed",
            instance_id=instance.instance_id,
            tool_calls=metrics.tool_calls_count,
            exploration_ratio=metrics.exploration_ratio,
            modification_ratio=metrics.modification_ratio,
        )

    # ------------------------------------------------------------------
    # HybridJudge integration
    # ------------------------------------------------------------------

    async def _run_hybrid_judge(
        self,
        result: SWEBenchResult,
        instance: SWEBenchInstance,
        bridge_result: Any,
    ) -> None:
        """Run HybridJudge and attach scores to result.

        Constructs a TaskDefinition from the SWE-bench instance so that
        the existing HybridJudge (RuleJudge + LLMJudge) can evaluate the
        agent's output quality beyond just test pass/fail.

        Args:
            result: The SWEBenchResult to enrich.
            instance: The SWE-bench instance.
            bridge_result: The AgentBridge result.
        """
        from evaluation.models import TaskDefinition, RubricItem, RuleCheck

        # Build TaskDefinition from SWE-bench instance.
        task_def = TaskDefinition(
            name=instance.instance_id,
            description=f"Fix issue in {instance.repo}: {instance.problem_statement[:200]}",
            prompt=instance.problem_statement,
            category="bug_fix",
            difficulty=instance.difficulty or "medium",
            reference=instance.patch,
            rubric=[
                RubricItem(
                    name="correctness",
                    description="Does the patch correctly fix the described issue?",
                    weight=0.4,
                    scale=5,
                ),
                RubricItem(
                    name="minimal",
                    description="Is the change minimal and focused on the issue?",
                    weight=0.3,
                    scale=5,
                ),
                RubricItem(
                    name="no_side_effects",
                    description="Does the fix avoid introducing side effects or regressions?",
                    weight=0.3,
                    scale=5,
                ),
            ],
            rule_checks=[
                RuleCheck(
                    name="has_patch",
                    check_type="contains",
                    params={"pattern": "diff --git"},
                    critical=False,
                ),
            ],
        )

        try:
            judge_result = await self._hybrid_judge.judge(
                task=task_def,
                agent_output=bridge_result.output,
                tool_trace=bridge_result.tool_trace,
            )

            result.judge_scores = judge_result.llm_scores
            result.judge_reasoning = judge_result.llm_reasoning
            result.rule_check_results = [
                {"name": r.name, "passed": r.passed, "details": r.details}
                for r in judge_result.rule_results
            ]

            logger.info(
                "swe_bench.judge_completed",
                instance_id=instance.instance_id,
                composite=judge_result.composite_score,
                rule_score=judge_result.rule_score,
            )

        except Exception as e:
            logger.error(
                "swe_bench.judge_error",
                instance_id=instance.instance_id,
                error=str(e),
            )

    # ------------------------------------------------------------------
    # Prompt construction
    # ------------------------------------------------------------------

    @staticmethod
    def _build_prompt(instance: SWEBenchInstance, workspace: Path) -> str:
        """Construct the agent prompt from the problem statement.

        Args:
            instance: The SWE-bench instance.
            workspace: The workspace directory path.

        Returns:
            A prompt string combining instructions and the problem statement.
        """
        return (
            f"You are working on the repository at: {workspace}\n"
            f"The repository is: {instance.repo} (version {instance.version})\n\n"
            f"The following issue has been reported and needs to be fixed:\n\n"
            f"{instance.problem_statement}\n\n"
            f"Instructions:\n"
            f"- Analyze the issue and locate the relevant source code\n"
            f"- Make minimal, correct changes to fix the issue\n"
            f"- Do not modify any test files\n"
            f"- Use `git diff` to verify your changes before finishing\n"
        )

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _persist_incremental(
        self, results: list[SWEBenchResult], phase: str
    ) -> None:
        """Persist results after each instance (overwrite with full set).

        Args:
            results: All results collected so far.
            phase: Phase label for file naming.
        """
        out_path = self._results_dir / f"swe_bench_{phase}.json"
        data = [r.to_dict() for r in results]
        try:
            out_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as e:
            logger.error("swe_bench.persist_failed", error=str(e))

    def _load_existing_results(self, phase: str) -> list[SWEBenchResult]:
        """Load existing results for resume.

        Args:
            phase: Phase label for file naming.

        Returns:
            A list of :class:`SWEBenchResult` objects.
        """
        out_path = self._results_dir / f"swe_bench_{phase}.json"
        if not out_path.exists():
            return []

        try:
            data = json.loads(out_path.read_text(encoding="utf-8"))
            return [SWEBenchResult.from_dict(d) for d in data]
        except Exception as e:
            logger.warning("swe_bench.load_existing_failed", error=str(e))
            return []

    # ------------------------------------------------------------------
    # Aggregation
    # ------------------------------------------------------------------

    @staticmethod
    def _aggregate(
        results: list[SWEBenchResult],
        phase: str,
    ) -> SWEBenchSuiteResult:
        """Aggregate per-instance results into a suite result.

        Args:
            results: All per-instance results.
            phase: Phase label.

        Returns:
            A :class:`SWEBenchSuiteResult` with summary statistics.
        """
        total = len(results)
        if total == 0:
            return SWEBenchSuiteResult(
                total=0,
                resolved=0,
                unresolved=0,
                resolve_rate=0.0,
                results=[],
                timestamp=datetime.now().isoformat(),
            )

        resolved_count = sum(1 for r in results if r.resolved)
        return SWEBenchSuiteResult(
            total=total,
            resolved=resolved_count,
            unresolved=total - resolved_count,
            resolve_rate=resolved_count / total,
            results=results,
            timestamp=datetime.now().isoformat(),
        )
