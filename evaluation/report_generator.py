"""Report generation for evaluation results in Markdown and JSON formats."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from evaluation.models import EvalSuiteResult


class ReportGenerator:
    """Generate evaluation reports in Markdown and JSON formats."""

    @staticmethod
    def generate_task_report(
        suite_result: dict[str, Any],
        title: str = "Agent Evaluation Report",
        output_dir: str | Path | None = None,
    ) -> str:
        """Generate a Markdown report from task evaluation results.

        Args:
            suite_result: The result dict from TaskEvaluator.evaluate_suite().
            title: Report title.
            output_dir: Optional directory to write the report file.

        Returns:
            The markdown report string.
        """
        now = datetime.now().isoformat()[:19]
        lines = [
            f"# {title}",
            "",
            f"Generated: {now}",
            "",
            "## Summary",
            "",
            "| Metric | Value |",
            "|--------|-------|",
            f"| Total Tasks | {suite_result.get('total_tasks', 0)} |",
            f"| Passed | {suite_result.get('passed', 0)} |",
            f"| Failed | {suite_result.get('failed', 0)} |",
            f"| Pass Rate | {suite_result.get('pass_rate', 0):.1%} |",
            f"| Avg Score | {suite_result.get('avg_score', 0):.2f} |",
            f"| Total Time | {suite_result.get('total_elapsed_ms', 0):.0f}ms |",
            "",
            "## Task Results",
            "",
        ]

        results = suite_result.get("results", [])
        for r in results:
            status = "PASS" if r.get("success") else "FAIL"
            score = r.get("score", 0)
            name = r.get("task_name", "Unknown")
            elapsed = r.get("elapsed_ms", 0)
            tool_calls = r.get("tool_calls_count", 0)
            lines.append(f"### {name} — {status} (score: {score:.2f})")
            lines.append("")
            lines.append(f"- Elapsed: {elapsed:.0f}ms")
            lines.append(f"- Tool calls: {tool_calls}")
            error_analyses = r.get("error_analyses", [])
            if error_analyses:
                lines.append(f"- Errors analyzed: {len(error_analyses)}")
            output = r.get("output_summary", "")
            if output:
                lines.append("")
                lines.append("```")
                lines.append(output[:500])
                lines.append("```")
            lines.append("")

        report = "\n".join(lines)

        if output_dir:
            out_path = Path(output_dir)
            out_path.mkdir(parents=True, exist_ok=True)
            date_str = now[:10].replace("-", "")
            report_path = out_path / f"eval_{date_str}.md"
            report_path.write_text(report, encoding="utf-8")

        return report

    # ==================== End-to-End Eval Reports ====================

    @staticmethod
    def generate_eval_report(
        suite_result: EvalSuiteResult,
        output_dir: str | Path | None = None,
    ) -> str:
        """生成端到端评测的 Markdown 报告。

        Args:
            suite_result: 评测套件汇总结果
            output_dir: 可选输出目录

        Returns:
            Markdown 格式报告字符串
        """
        lines = [
            f"## 评测报告: {suite_result.dataset_name}",
            "",
            f"- 时间: {suite_result.timestamp.isoformat()[:19]}",
            f"- 通过率: {suite_result.passed}/{suite_result.total_tasks} "
            f"({suite_result.pass_rate:.1%})",
            f"- 平均分: {suite_result.avg_composite_score:.3f}",
            f"- Judge 总 token: {suite_result.total_judge_tokens}",
            f"- Judge 总成本: ${suite_result.total_judge_cost_usd:.4f}",
            "",
            "### 详细结果",
            "",
            "| 任务 | 类别 | 综合分 | 规则通过 | LLM评分 | 耗时 | 状态 |",
            "|------|------|--------|----------|---------|------|------|",
        ]

        for r in suite_result.results:
            status = "PASS" if r.composite_score >= 0.6 else "FAIL"
            rule_passed = sum(1 for v in r.rule_results.values() if v)
            rule_total = len(r.rule_results)
            llm_avg = (
                sum(r.llm_scores.values()) / len(r.llm_scores)
                if r.llm_scores
                else 0
            )
            lines.append(
                f"| {r.task_name} | {r.category} | "
                f"{r.composite_score:.3f} | "
                f"{rule_passed}/{rule_total} | "
                f"{llm_avg:.1f}/5 | "
                f"{r.elapsed_ms / 1000:.1f}s | "
                f"{status} |"
            )

        # LLM 评判详情
        lines.extend([
            "",
            "### LLM 评判详情",
            "",
        ])

        for r in suite_result.results:
            lines.append(f"**{r.task_name}** (综合分: {r.composite_score:.3f})")
            lines.append("")
            if r.llm_scores:
                for dim, score in r.llm_scores.items():
                    lines.append(f"- {dim}: {score}/5")
            if r.llm_reasoning:
                lines.append(f"- 总评: {r.llm_reasoning[:300]}")
            lines.append("")

        report = "\n".join(lines)

        if output_dir:
            out_path = Path(output_dir)
            out_path.mkdir(parents=True, exist_ok=True)
            date_str = suite_result.timestamp.strftime("%Y%m%d")
            report_path = out_path / f"eval_{suite_result.dataset_name}_{date_str}.md"
            report_path.write_text(report, encoding="utf-8")

        return report

    @staticmethod
    def generate_eval_json_report(
        suite_result: EvalSuiteResult,
        output_dir: str | Path | None = None,
    ) -> str:
        """生成 JSON 格式的评测报告（用于 CI/CD 集成）。

        Args:
            suite_result: 评测套件汇总结果
            output_dir: 可选输出目录

        Returns:
            JSON 字符串
        """
        json_str = json.dumps(
            suite_result.to_dict(),
            ensure_ascii=False,
            indent=2,
            default=str,
        )

        if output_dir:
            out_path = Path(output_dir)
            out_path.mkdir(parents=True, exist_ok=True)
            date_str = suite_result.timestamp.strftime("%Y%m%d")
            report_path = (
                out_path / f"eval_{suite_result.dataset_name}_{date_str}.json"
            )
            report_path.write_text(json_str, encoding="utf-8")

        return json_str

    @staticmethod
    def generate_json_report(
        suite_result: dict[str, Any],
        output_dir: str | Path | None = None,
    ) -> str:
        """Generate a JSON evaluation report.

        Args:
            suite_result: The result dict from TaskEvaluator.evaluate_suite().
            output_dir: Optional directory to write the report file.

        Returns:
            JSON string of the report.
        """
        now = datetime.now().isoformat()[:19]
        report = {
            "generated_at": now,
            "type": "evaluation_report",
            "summary": {
                "total_tasks": suite_result.get("total_tasks", 0),
                "passed": suite_result.get("passed", 0),
                "failed": suite_result.get("failed", 0),
                "pass_rate": suite_result.get("pass_rate", 0),
                "avg_score": suite_result.get("avg_score", 0),
                "total_elapsed_ms": suite_result.get("total_elapsed_ms", 0),
            },
            "results": suite_result.get("results", []),
        }

        json_str = json.dumps(report, indent=2, ensure_ascii=False)

        if output_dir:
            out_path = Path(output_dir)
            out_path.mkdir(parents=True, exist_ok=True)
            date_str = now[:10].replace("-", "")
            report_path = out_path / f"eval_{date_str}.json"
            report_path.write_text(json_str, encoding="utf-8")

        return json_str

    @staticmethod
    def generate_ab_report(
        ab_suite_result: dict[str, Any],
        output_dir: str | Path | None = None,
    ) -> str:
        """Generate a Markdown A/B comparison report."""
        now = datetime.now().isoformat()[:19]
        lines = [
            "# A/B Comparison Report",
            "",
            f"Generated: {now}",
            "",
            "## Summary",
            "",
            "| Metric | Value |",
            "|--------|-------|",
            f"| Config A | {ab_suite_result.get('a_name', 'A')} |",
            f"| Config B | {ab_suite_result.get('b_name', 'B')} |",
            f"| A Wins | {ab_suite_result.get('a_wins', 0)} |",
            f"| B Wins | {ab_suite_result.get('b_wins', 0)} |",
            f"| Ties | {ab_suite_result.get('ties', 0)} |",
            (
                "| Overall Winner | "
                f"{ab_suite_result.get('overall_winner', 'tie').upper()} |"
            ),
            "",
            "## Per-Task Results",
            "",
        ]

        results = ab_suite_result.get("results", [])
        for r in results:
            name = r.get("task_name", "Unknown")
            winner = r.get("winner", "tie").upper()
            delta = r.get("score_delta", 0)
            lines.append(f"### {name} — Winner: {winner} (delta: {delta:+.2f})")
            lines.append("")
            analysis = r.get("analysis", "")
            if analysis:
                lines.append(f"{analysis}")
            lines.append("")

        report = "\n".join(lines)

        if output_dir:
            out_path = Path(output_dir)
            out_path.mkdir(parents=True, exist_ok=True)
            date_str = now[:10].replace("-", "")
            report_path = out_path / f"ab_comparison_{date_str}.md"
            report_path.write_text(report, encoding="utf-8")

        return report
