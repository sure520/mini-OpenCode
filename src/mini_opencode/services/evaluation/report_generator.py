"""Report generation for evaluation results in Markdown and JSON formats."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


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
