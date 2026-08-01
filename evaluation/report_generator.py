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

    @staticmethod
    async def generate_llm_summary_report(
        experiment_results: dict[str, Any],
        dataset_name: str,
        output_dir: str | Path | None = None,
    ) -> str:
        """用 LLM 从结构化评测数据中生成分析性 Markdown 报告。

        Args:
            experiment_results: ``client.evaluate()`` 返回的 ``ExperimentResults`` 字典。
            dataset_name: 数据集名称。
            output_dir: 可选输出目录，写入 ``eval_{dataset}_{date}_llm.md``。

        Returns:
            LLM 生成的 Markdown 报告字符串。
        """
        metrics = _extract_metrics(experiment_results)

        from mini_opencode.models import init_chat_model

        model = init_chat_model()
        prompt = _build_summary_prompt(dataset_name, metrics)
        response = await model.ainvoke(prompt)
        report = response.content if hasattr(response, "content") else str(response)

        if output_dir:
            out_path = Path(output_dir)
            out_path.mkdir(parents=True, exist_ok=True)
            date_str = datetime.now().strftime("%Y%m%d")
            report_path = out_path / f"eval_{dataset_name}_{date_str}_llm.md"
            report_path.write_text(report, encoding="utf-8")
            print(f"LLM summary report saved: {report_path}")

        return report


# ==================== Helpers ====================


def _extract_metrics(experiment_results: Any) -> dict[str, Any]:
    """从 ExperimentResults 中提取结构化指标。

    LangSmith 的 ExperimentResults 不是 dict，是专用对象（v0.3+），
    提供 .to_pandas() 和 .experiment_name 属性。
    """
    # ExperimentResults 是一个纯类，不是 dict，不能用 .get()
    # 接口: .experiment_name, .to_pandas(), .wait()

    # 尝试通过 to_pandas() 提取结果
    df = None
    try:
        df = experiment_results.to_pandas()
    except Exception:
        pass

    # 尝试从内部 _results 属性提取
    results_raw = getattr(experiment_results, "_results", None)
    if results_raw is None:
        results_raw = getattr(experiment_results, "results", None)

    # 计算汇总统计
    total = 0
    feedback_scores: dict[str, list[float]] = {}
    examples: list[dict[str, Any]] = []

    if df is not None and not df.empty:
        total = len(df)
        # 从 DataFrame 提取 feedback 列
        for col in df.columns:
            if col.startswith("feedback."):
                key = col.replace("feedback.", "")
                values = df[col].dropna().tolist()
                if values:
                    feedback_scores[key] = [float(v) for v in values]

        # 提取每行作为 example
        for _, row in df.iterrows():
            examples.append({
                "input_prompt": str(row.get("input.prompt", ""))[:200],
                "output": str(row.get("output.output", ""))[:300],
                "error": row.get("error", None),
            })
    elif isinstance(results_raw, list):
        total = len(results_raw)
        for r in results_raw:
            if hasattr(r, "feedback_stats") and r.feedback_stats:
                for k, v in r.feedback_stats.items():
                    if k not in feedback_scores:
                        feedback_scores[k] = []
                    feedback_scores[k].append(float(v) if hasattr(v, "avg") else float(v))
            examples.append({
                "input_prompt": str(getattr(getattr(r, "inputs", {}), "get", lambda k: "")("prompt", ""))[:200],
                "output": str(getattr(getattr(r, "outputs", {}), "get", lambda k: "")("output", ""))[:300],
                "error": getattr(r, "error", None),
            })

    # 汇总统计
    feedback_stats = {}
    for k, vals in feedback_scores.items():
        if vals:
            feedback_stats[k] = {
                "avg": round(sum(vals) / len(vals), 4),
                "count": len(vals),
            }

    return {
        "total_examples": total,
        "experiment_name": getattr(experiment_results, "experiment_name", "unknown"),
        "feedback_stats": feedback_stats,
        "run_stats": {},
        "examples": examples[:20],
    }


def _build_summary_prompt(dataset_name: str, metrics: dict[str, Any]) -> list[dict[str, str]]:
    """构建 LLM 报告生成的 prompt。"""
    import json as _json

    summary_json = _json.dumps(
        {
            "dataset": dataset_name,
            "total_examples": metrics["total_examples"],
            "feedback_stats": metrics["feedback_stats"],
            "run_stats": metrics["run_stats"],
        },
        ensure_ascii=False,
        indent=2,
    )

    examples_json = _json.dumps(
        [
            {
                "input_prompt": str(e.get("input_prompt", ""))[:200],
                "output_preview": str(e.get("output", ""))[:300],
                "error": e.get("error"),
                "feedback": e.get("feedback", {}),
            }
            for e in metrics["examples"]
        ],
        ensure_ascii=False,
        indent=2,
    )

    return [
        {
            "role": "system",
            "content": (
                "你是 AI 编程助手的评测分析师。请根据下方结构化评测数据，"
                "生成一份专业的 Markdown 评测报告。"
                "\n\n要求：\n"
                "1. 用自然段落叙述，不要仅列表格\n"
                "2. 报告需包含：整体表现总结、各指标分析、亮点与不足、改进建议\n"
                "3. 对评分异常的任务做重点分析\n"
                "4. 使用中文撰写\n"
                "5. 纯 Markdown 输出，不要包裹代码块"
            ),
        },
        {
            "role": "user",
            "content": (
                f"## 数据集: {dataset_name}\n\n"
                f"### 汇总指标\n```json\n{summary_json}\n```\n\n"
                f"### 各任务详情\n```json\n{examples_json}\n```\n\n"
                "请生成完整的 Markdown 评测报告。"
            ),
        },
    ]

# ==================== Component-level summary (plan step 5-1) ====================

_COMPONENT_PILLARS = ("tool_calling", "intent", "context", "context_e2e", "retrieval")


def _fmt_metric(entry: dict[str, Any]) -> str:
    """Render a metric entry as ``value CI[lo,hi] (n=..)`` with a saturation tag."""
    val = entry.get("value", 0.0)
    lo = entry.get("ci_low", 0.0)
    hi = entry.get("ci_high", 0.0)
    n = entry.get("n", 0)
    tag = " [SATURATED]" if entry.get("saturated") else ""
    return f"{val:.3f} CI[{lo:.3f},{hi:.3f}] (n={n}){tag}"


def _load_latest_reports(pillars_dir: Path) -> dict[str, dict[str, Any]]:
    """Load the newest JSON report per pillar from a results directory."""
    latest: dict[str, dict[str, Any]] = {}
    if not pillars_dir.exists():
        return latest
    for pillar in _COMPONENT_PILLARS:
        matches = sorted(pillars_dir.glob(f"{pillar}_*.json"))
        if pillar == "context":
            # Avoid matching the sibling ``context_e2e_*`` reports.
            matches = [m for m in matches if not m.name.startswith("context_e2e")]
        if matches:
            try:
                latest[pillar] = json.loads(matches[-1].read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
    return latest


def generate_component_report(
    reports: dict[str, dict[str, Any]] | None = None,
    pillars_dir: str | Path | None = None,
    output_dir: str | Path | None = None,
) -> str:
    """Generate a one-page component-level evaluation summary (Markdown).

    Presents, per component, its three-layer data completeness, core metrics
    with CIs, saturation flags, and the paired end-to-end result. Sourced either
    from an explicit ``reports`` mapping or by loading the newest per-pillar JSON
    from ``pillars_dir``.

    Args:
        reports: Optional mapping of pillar -> report dict.
        pillars_dir: Directory of ``<pillar>_<ts>.json`` results (used when
            ``reports`` is not given).
        output_dir: Optional directory to write ``component_report.md``.

    Returns:
        The Markdown report string.
    """
    if reports is None:
        base = Path(pillars_dir) if pillars_dir else Path("evaluation/evaluation_results/pillars")
        reports = _load_latest_reports(base)

    now = datetime.now().isoformat()[:19]
    lines = [
        "# Component-Level Evaluation Summary",
        "",
        f"Generated: {now}",
        "",
        "Three-layer evaluation: external benchmark + adversarial/held-out + ablation. "
        "Every metric carries a 95% CI; values >= 0.95 are flagged as saturated.",
        "",
        "| Component | Model | n | Core metrics | Saturated |",
        "|-----------|-------|---|--------------|-----------|",
    ]
    for pillar in _COMPONENT_PILLARS:
        rep = reports.get(pillar)
        if not rep:
            lines.append(f"| {pillar} | — | — | (no result) | — |")
            continue
        metrics = rep.get("metrics", {})
        top = ", ".join(f"{k}={metrics[k].get('value', 0):.3f}" for k in list(metrics)[:3])
        lines.append(
            f"| {pillar} | {rep.get('model', '?')} | {rep.get('n_samples', 0)} "
            f"| {top} | {'yes' if rep.get('saturated') else 'no'} |"
        )

    for pillar in _COMPONENT_PILLARS:
        rep = reports.get(pillar)
        if not rep:
            continue
        lines += ["", f"## {pillar}", ""]
        for name, entry in rep.get("metrics", {}).items():
            if isinstance(entry, dict):
                lines.append(f"- **{name}**: {_fmt_metric(entry)}")
        strat = rep.get("stratified", {})
        if isinstance(strat, dict) and strat:
            layers = ", ".join(str(k) for k in strat.keys())
            lines.append(f"- data layers: {layers}")
        if "relative_gain_withheld" in rep and rep["relative_gain_withheld"]:
            lines.append(f"- relative-gain conclusion withheld: {rep.get('saturation_note', '')}")
        if pillar == "context_e2e" and "token_cost_reduction" in rep:
            lines.append(
                f"- pass_rate_delta={rep.get('pass_rate_delta', 0):+.3f}, "
                f"token_cost_reduction={rep.get('token_cost_reduction', 0) * 100:.1f}%"
            )

    report = "\n".join(lines) + "\n"
    if output_dir:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "component_report.md").write_text(report, encoding="utf-8")
    return report
