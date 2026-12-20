from __future__ import annotations

from pathlib import Path

from rich.console import Console

from ducklake_finops.domain.models import BenchmarkReport, ScenarioResult, TableFileStats
from ducklake_finops.reporting.console_renderer import RichConsoleRenderer
from ducklake_finops.reporting.json_exporter import JsonReportExporter


def _sample_report(passed: bool = True) -> BenchmarkReport:
    return BenchmarkReport(
        duckdb_version="2.0.1",
        catalog_name="lake",
        schema_name="finops",
        results=(
            ScenarioResult(
                scenario_id="01-sample",
                title="Sample Check",
                passed=passed,
                summary="Sample summary.",
                metrics={"rows": 10, "cost_usd": 42.5},
                details=("Detail line 1.",),
            ),
        ),
        snapshot_count=5,
        final_usage_stats=TableFileStats("usage_events", 1, 0, 10, 42.5),
        final_budget_rows=4,
    )


def test_console_renderer_outputs_summary_without_error() -> None:
    console = Console(record=True, width=112)
    renderer = RichConsoleRenderer(console=console)
    renderer.render(_sample_report(passed=True))
    output = " ".join(console.export_text().split())
    assert "ALL SCENARIOS PASSED" in output
    assert "01-sample" in output


def test_benchmark_report_all_passed_flag_reflects_failures() -> None:
    assert _sample_report(passed=True).all_passed is True
    assert _sample_report(passed=False).all_passed is False


def test_json_exporter_writes_expected_keys(tmp_path: Path) -> None:
    out = JsonReportExporter().export(_sample_report(passed=True), tmp_path / "out.json")
    text = out.read_text(encoding="utf-8")
    assert '"all_passed": true' in text
    assert '"duckdb_version": "2.0.1"' in text
