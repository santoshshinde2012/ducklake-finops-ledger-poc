from __future__ import annotations

import json
from pathlib import Path

from ducklake_finops.benchmarks.suite import DuckLakeBenchmarkSuite
from ducklake_finops.cli import main


def test_benchmark_suite_measures_inlining_compaction_pruning_and_catalog(
    tmp_path: Path,
) -> None:
    suite = DuckLakeBenchmarkSuite(
        work_dir=tmp_path / "bench",
        micro_batches=12,
        rows_per_batch=5,
    )
    report = suite.run_all()

    assert report.inlining.micro_batches == 12
    assert report.inlining.total_rows == 60
    assert report.inlining.files_inlining_on == 0
    assert report.inlining.files_inlining_off > 0
    assert report.inlining.parquet_bytes_on == 0
    assert report.inlining.parquet_bytes_off > 0

    assert report.compaction.files_before > report.compaction.files_after
    assert report.compaction.files_read_before > report.compaction.files_read_after

    assert report.pruning.partition_count == 6
    assert report.pruning.full_scan_files_read == 6
    assert report.pruning.pruned_scan_files_read == 1

    assert report.catalog_latency.snapshot_count >= 12
    assert report.catalog_latency.snapshots_query_ms >= 0.0
    assert report.catalog_latency.table_info_query_ms >= 0.0


def test_cli_benchmark_exports_json_and_png(tmp_path: Path) -> None:
    out_png = tmp_path / "06-benchmarks.png"
    out_json = tmp_path / "benchmarks.json"
    exit_code = main(
        [
            "benchmark",
            "--work-dir",
            str(tmp_path / "lake"),
            "--output-png",
            str(out_png),
            "--json-out",
            str(out_json),
        ]
    )
    assert exit_code == 0
    assert out_png.exists()
    assert out_png.stat().st_size > 10_000
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert payload["inlining"]["files_inlining_on"] == 0
    assert payload["pruning"]["pruned_scan_files_read"] == 1
