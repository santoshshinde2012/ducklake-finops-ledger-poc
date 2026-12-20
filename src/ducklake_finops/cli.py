from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ducklake_finops.container import ApplicationContainer


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ducklake-finops",
        description="Run end-to-end DuckLake 1.1 FinOps billing ledger verification scenarios.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_cmd = sub.add_parser("run", help="Execute all four DuckLake verification scenarios.")
    run_cmd.add_argument(
        "--work-dir",
        type=Path,
        default=Path(".artifacts/lakehouse"),
        help="Directory for DuckLake catalog metadata and Parquet files.",
    )
    run_cmd.add_argument(
        "--json-out",
        type=Path,
        default=Path(".artifacts/results.json"),
        help="Optional path to write structured JSON results.",
    )

    snap_cmd = sub.add_parser(
        "snapshot",
        help="Run all scenarios and export live terminal output as crisp PNG snapshots.",
    )
    snap_cmd.add_argument(
        "--work-dir",
        type=Path,
        default=Path(".artifacts/lakehouse"),
        help="Directory for DuckLake catalog metadata and Parquet files.",
    )
    snap_cmd.add_argument(
        "--output-dir",
        type=Path,
        default=Path("docs/images"),
        help="Directory to write rendered PNG snapshots.",
    )
    snap_cmd.add_argument(
        "--json-out",
        type=Path,
        default=Path(".artifacts/results.json"),
        help="Path to write structured JSON results.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    container = ApplicationContainer(work_dir=args.work_dir, reset=True)
    try:
        report = container.runner.execute()
        container.renderer.render(report)
        if args.json_out:
            container.json_exporter.export(report, args.json_out)
        if args.command == "snapshot":
            container.renderer.export_snapshots(report, args.output_dir)
        return 0 if report.all_passed else 1
    finally:
        container.close()


if __name__ == "__main__":
    sys.exit(main())
