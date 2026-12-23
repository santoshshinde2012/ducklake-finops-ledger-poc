from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from ducklake_finops.benchmarks.scale_experiments import DeepExperimentSuite
from ducklake_finops.benchmarks.suite import DuckLakeBenchmarkSuite
from ducklake_finops.config import LedgerConfig
from ducklake_finops.container import ApplicationContainer
from ducklake_finops.e2e import EndToEndOrchestrator
from ducklake_finops.reporting.console_renderer import RichConsoleRenderer


def _add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=Path(".artifacts/lakehouse"),
        help="Directory for DuckLake catalog metadata and Parquet files.",
    )
    parser.add_argument(
        "--json-logs",
        action="store_true",
        help="Emit structured JSON log events with correlation IDs to stderr.",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ducklake-finops",
        description="Enterprise DuckLake 1.1 FinOps billing ledger CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_cmd = sub.add_parser("run", help="Run all 6 enterprise DuckLake verification scenarios.")
    _add_common_args(run_cmd)
    run_cmd.add_argument(
        "--manifest-out",
        type=Path,
        default=Path(".artifacts/run_manifest.json"),
        help="Path to write machine-readable run_manifest.json.",
    )

    verify_cmd = sub.add_parser(
        "verify",
        help="Run all 6 scenarios and fail with non-zero exit code on any check failure.",
    )
    _add_common_args(verify_cmd)
    verify_cmd.add_argument(
        "--manifest-out",
        type=Path,
        default=Path(".artifacts/run_manifest.json"),
        help="Path to write machine-readable run_manifest.json.",
    )

    health_cmd = sub.add_parser(
        "health",
        help="Inspect catalog health, row/file counts, and quarantine count (read-only).",
    )
    _add_common_args(health_cmd)

    maint_cmd = sub.add_parser(
        "maintain",
        help="Run full storage lifecycle maintenance (rewrite, merge, expire, cleanup).",
    )
    _add_common_args(maint_cmd)
    maint_cmd.add_argument(
        "--keep-snapshots",
        type=int,
        default=8,
        help="Number of most recent snapshots to retain when expiring history.",
    )

    bench_cmd = sub.add_parser(
        "benchmark",
        help="Run repeatable DuckLake 1.1 live benchmarks (inlining, compaction, pruning).",
    )
    _add_common_args(bench_cmd)
    bench_cmd.add_argument(
        "--output-png",
        type=Path,
        default=None,
        help="Optional PNG path to export live benchmark terminal output.",
    )
    bench_cmd.add_argument(
        "--json-out",
        type=Path,
        default=Path(".artifacts/benchmarks.json"),
        help="Path to write measured benchmark JSON results.",
    )

    scale_cmd = sub.add_parser(
        "scale-benchmark",
        help="Run 5k/25k/50k compaction benchmark, schema time-travel parity, and credit guard.",
    )
    _add_common_args(scale_cmd)
    scale_cmd.add_argument(
        "--tiers",
        type=str,
        default="5000,25000,50000",
        help="Comma-separated row counts for scale compaction tiers.",
    )
    scale_cmd.add_argument(
        "--batches",
        type=int,
        default=50,
        help="Number of micro-batches per scale tier.",
    )
    scale_cmd.add_argument(
        "--json-out",
        type=Path,
        default=Path(".artifacts/deep_experiments.json"),
        help="Path to write measured deep experiment JSON report.",
    )

    e2e_cmd = sub.add_parser(
        "e2e",
        help="Run full E2E workflow: scenarios, empirical benchmarks, and scale experiments.",
    )
    _add_common_args(e2e_cmd)
    e2e_cmd.add_argument(
        "--tiers",
        type=str,
        default="5000,25000,50000",
        help="Comma-separated row counts for scale compaction tiers.",
    )
    e2e_cmd.add_argument(
        "--batches",
        type=int,
        default=50,
        help="Number of micro-batches per scale tier.",
    )
    e2e_cmd.add_argument(
        "--summary-out",
        type=Path,
        default=Path(".artifacts/e2e_summary.json"),
        help="Path to write consolidated E2E JSON summary.",
    )

    snap_cmd = sub.add_parser(
        "snapshot",
        help="Run all 6 scenarios and export live terminal output as 4 crisp PNG snapshots.",
    )
    _add_common_args(snap_cmd)
    snap_cmd.add_argument(
        "--output-dir",
        type=Path,
        default=Path("docs/images"),
        help="Directory to write rendered PNG snapshots.",
    )
    snap_cmd.add_argument(
        "--manifest-out",
        type=Path,
        default=Path(".artifacts/run_manifest.json"),
        help="Path to write machine-readable run_manifest.json.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    base_cfg = LedgerConfig.from_env(work_dir=args.work_dir)
    config = LedgerConfig(
        work_dir=base_cfg.work_dir,
        catalog_backend=base_cfg.catalog_backend,
        catalog_name=base_cfg.catalog_name,
        schema_name=base_cfg.schema_name,
        postgres_dsn=base_cfg.postgres_dsn,
        data_inlining_row_limit=base_cfg.data_inlining_row_limit,
        delete_rewrite_threshold=base_cfg.delete_rewrite_threshold,
        expire_keep_recent_snapshots=base_cfg.expire_keep_recent_snapshots,
        encrypted_parquet=base_cfg.encrypted_parquet,
        json_logs=bool(args.json_logs or base_cfg.json_logs),
    )

    if args.command == "benchmark":
        suite = DuckLakeBenchmarkSuite(work_dir=args.work_dir / "benchmarks")
        bench_report = suite.run_all()
        renderer = RichConsoleRenderer()
        renderer.render_benchmarks(bench_report)
        if args.json_out:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(
                json.dumps(asdict(bench_report), indent=2) + "\n",
                encoding="utf-8",
            )
        if args.output_png:
            renderer.export_benchmark_snapshot(bench_report, args.output_png)
        return 0

    if args.command == "e2e":
        tiers = tuple(int(x.strip()) for x in str(args.tiers).split(",") if x.strip())
        orchestrator = EndToEndOrchestrator(
            config=config,
            scale_tiers=tiers,
            batch_count=int(args.batches),
        )
        summary = orchestrator.run(summary_out=args.summary_out)
        print(summary.format_report())
        return 0 if summary.all_passed else 1

    if args.command == "scale-benchmark":
        tiers = tuple(int(x.strip()) for x in str(args.tiers).split(",") if x.strip())
        deep_suite = DeepExperimentSuite(
            work_dir=args.work_dir / "deep_experiments",
            scale_tiers=tiers,
            batch_count=int(args.batches),
        )
        deep_report = deep_suite.run_all(json_out=args.json_out)
        print(deep_report.to_json())
        return 0

    if args.command == "health":
        container = ApplicationContainer(config=config, reset=False, read_only=True)
        try:
            health = container.store.health_check()
            container.renderer.render_health(health)
            return 0 if health.healthy else 1
        finally:
            container.close()

    if args.command == "maintain":
        container = ApplicationContainer(config=config, reset=False, read_only=False)
        try:
            outcome = container.store.run_full_storage_lifecycle(
                keep_recent_snapshots=int(args.keep_snapshots)
            )
            container.renderer.render_maintenance(outcome)
            return 0
        finally:
            container.close()

    container = ApplicationContainer(config=config, reset=True, read_only=False)
    try:
        report = container.runner.execute()
        health = container.store.health_check()
        container.renderer.render(report)
        container.manifest_exporter.export(report, health, args.manifest_out)
        if args.command == "snapshot":
            container.renderer.export_snapshots(report, health, args.output_dir)
        return 0 if report.all_passed else 1
    finally:
        container.close()


if __name__ == "__main__":
    sys.exit(main())
