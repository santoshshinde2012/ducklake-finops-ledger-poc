from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ducklake_finops.config import LedgerConfig
from ducklake_finops.container import ApplicationContainer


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
