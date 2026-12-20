from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from rich.console import Console

from ducklake_finops.domain.models import (
    BenchmarkReport,
    HealthReport,
    LifecycleOutcome,
    ScenarioResult,
    TableFileStats,
)
from ducklake_finops.observability.logging import StructuredLogger
from ducklake_finops.reporting.console_renderer import RichConsoleRenderer
from ducklake_finops.reporting.manifest_exporter import ManifestExporter


def _sample_report(passed: bool = True) -> BenchmarkReport:
    return BenchmarkReport(
        correlation_id="abc123def456",
        duckdb_version="2.0.1",
        catalog_backend="sqlite",
        catalog_name="lake",
        schema_name="finops",
        results=(
            ScenarioResult(
                scenario_id="01-sample",
                title="Sample Check",
                passed=passed,
                summary="Sample summary.",
                metrics={"rows": 10, "cost_usd": Decimal("42.5000")},
                details=("Detail line 1.",),
            ),
        ),
        snapshot_count=5,
        final_usage_stats=TableFileStats("usage_events", 1, 0, 10, Decimal("42.5000")),
        final_budget_rows=4,
        final_quarantined_rows=3,
        final_adjustment_rows=1,
    )


def _sample_health() -> HealthReport:
    return HealthReport(
        healthy=True,
        duckdb_version="2.0.1",
        catalog_backend="sqlite",
        catalog_name="lake",
        schema_name="finops",
        snapshot_count=5,
        usage_rows=10,
        usage_files=1,
        usage_delete_files=0,
        quarantined_rows=3,
        adjustment_rows=1,
        budget_rows=4,
        total_spend_usd=Decimal("42.5000"),
    )


def test_console_renderer_renders_benchmark_health_and_maintenance() -> None:
    console = Console(record=True, width=116)
    renderer = RichConsoleRenderer(console=console)
    renderer.render(_sample_report(passed=True))
    renderer.render_health(_sample_health())
    renderer.render_maintenance(LifecycleOutcome(4, 1, 1, 1, 0, 2, 3, 10, Decimal("42.5000")))
    output = " ".join(console.export_text().split())
    assert "ALL SCENARIOS PASSED" in output
    assert "HEALTHY" in output
    assert "Storage Maintenance Summary" in output


def test_benchmark_report_all_passed_flag_and_structured_logger() -> None:
    assert _sample_report(passed=True).all_passed is True
    assert _sample_report(passed=False).all_passed is False
    logger = StructuredLogger(correlation_id="corr-01", enabled=False)
    rec = logger.emit("test.event", rows=10)
    assert rec["correlation_id"] == "corr-01"
    assert rec["rows"] == 10


def test_manifest_exporter_preserves_decimal_precision(tmp_path: Path) -> None:
    out = ManifestExporter().export(
        _sample_report(), _sample_health(), tmp_path / "run_manifest.json"
    )
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["schema_version"] == "1.1"
    assert payload["all_passed"] is True
    assert payload["health"]["total_spend_usd"] == "42.5000"
