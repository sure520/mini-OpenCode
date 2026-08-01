"""L1 offline unit tests for the unified report schema (plan step 0-2/0-3)."""

from __future__ import annotations

import json

from evaluation.metrics.report_schema import (
    PILLARS_DIR,
    build_report,
    is_valid_report,
    mean_metric,
    proportion_metric,
    validate_report,
    write_report,
)


class TestMetricBuilders:
    def test_proportion_metric_fields(self):
        m = proportion_metric(8, 10)
        assert set(m) == {"value", "ci_low", "ci_high", "n", "saturated"}
        assert m["value"] == 0.8
        assert m["n"] == 10
        assert m["ci_low"] <= m["value"] <= m["ci_high"]
        assert m["saturated"] is False

    def test_proportion_metric_saturated(self):
        assert proportion_metric(20, 20)["saturated"] is True

    def test_proportion_metric_zero_n(self):
        m = proportion_metric(0, 0)
        assert m["value"] == 0.0
        assert m["n"] == 0

    def test_mean_metric_no_saturation_by_default(self):
        m = mean_metric([0.98, 0.99, 1.0])
        assert m["saturated"] is False
        assert m["n"] == 3

    def test_mean_metric_saturation_when_threshold_given(self):
        m = mean_metric([0.98, 0.99], saturation_threshold=0.95)
        assert m["saturated"] is True


class TestBuildReport:
    def test_minimal_report_conforms(self):
        report = build_report(
            pillar="demo",
            metrics={"acc": proportion_metric(9, 10)},
            n_samples=10,
        )
        assert is_valid_report(report)
        assert report["model"] == "deepseek-v4-flash"
        assert report["saturated"] is False
        assert "timestamp" in report

    def test_top_level_saturation_or(self):
        report = build_report(
            pillar="demo",
            metrics={
                "a": proportion_metric(1, 10),
                "b": proportion_metric(10, 10),
            },
            n_samples=10,
        )
        assert report["saturated"] is True

    def test_optional_sections(self):
        report = build_report(
            pillar="demo",
            metrics={"acc": proportion_metric(5, 10)},
            n_samples=10,
            thresholds={"acc": 0.8},
            stratified={"literal": {"recall": 1.0}},
            passed=False,
            model="deepseek-v4-flash",
            extra={"note": "smoke"},
        )
        assert report["thresholds"] == {"acc": 0.8}
        assert report["stratified"]["literal"]["recall"] == 1.0
        assert report["passed"] is False
        assert report["note"] == "smoke"


class TestValidation:
    def test_missing_keys_reported(self):
        problems = validate_report({"pillar": "x"})
        assert any("metrics" in p for p in problems)

    def test_bad_metric_reported(self):
        report = {
            "pillar": "x",
            "timestamp": "t",
            "model": "m",
            "n_samples": 1,
            "saturated": False,
            "metrics": {"bad": {"value": 0.5}},
        }
        problems = validate_report(report)
        assert any("missing key" in p for p in problems)

    def test_ci_inversion_reported(self):
        report = build_report("x", {"a": proportion_metric(5, 10)}, 10)
        report["metrics"]["a"]["ci_low"] = 0.9
        report["metrics"]["a"]["ci_high"] = 0.1
        assert any("ci_low > ci_high" in p for p in validate_report(report))


class TestWriteReport:
    def test_write_and_reload(self, tmp_path):
        report = build_report("demo", {"acc": proportion_metric(7, 10)}, 10)
        out = write_report(report, prefix="demo", out_dir=tmp_path)
        assert out.exists()
        assert out.name.startswith("demo_")
        reloaded = json.loads(out.read_text(encoding="utf-8"))
        assert reloaded["pillar"] == "demo"

    def test_pillars_dir_under_evaluation_module(self):
        # Results dir must live inside the evaluation package (plan step 0-4).
        assert PILLARS_DIR.parent.name == "evaluation_results"
        assert PILLARS_DIR.parent.parent.name == "evaluation"
