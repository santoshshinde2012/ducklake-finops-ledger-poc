from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.terminal_theme import TerminalTheme

from ducklake_finops.domain.models import (
    BenchmarkReport,
    HealthReport,
    LifecycleOutcome,
    ScenarioResult,
)

CLEAN_LIGHT_THEME = TerminalTheme(
    background=(255, 255, 255),
    foreground=(24, 32, 48),
    normal=[
        (24, 32, 48),
        (192, 42, 42),
        (22, 128, 68),
        (168, 108, 10),
        (15, 63, 125),
        (124, 58, 178),
        (14, 116, 144),
        (100, 116, 139),
    ],
    bright=[
        (71, 85, 105),
        (220, 38, 38),
        (21, 128, 61),
        (202, 138, 4),
        (29, 78, 216),
        (147, 51, 234),
        (8, 145, 178),
        (148, 163, 184),
    ],
)


class RichConsoleRenderer:
    """Renders enterprise DuckLake benchmark, health, and maintenance reports."""

    def __init__(self, console: Console | None = None) -> None:
        self._console = console or Console(width=116)

    def render(self, report: BenchmarkReport) -> None:
        self._render_header(self._console, report)
        for result in report.results:
            self._render_scenario_panel(self._console, result)
        self._render_catalog_summary(self._console, report)

    def render_health(self, report: HealthReport) -> None:
        self._render_health_table(self._console, report)

    def render_maintenance(self, outcome: LifecycleOutcome) -> None:
        table = Table(
            title="DuckLake 1.1 Storage Maintenance Summary",
            box=box.ROUNDED,
            header_style="bold blue",
            expand=True,
        )
        table.add_column("Maintenance Metric", style="cyan")
        table.add_column("Verified Value", justify="right", style="bold")
        table.add_row("Parquet Files Before", str(outcome.files_before))
        table.add_row("Delete Files Before", str(outcome.delete_files_before))
        table.add_row("Files Rewritten", str(outcome.files_rewritten))
        table.add_row("Parquet Files After Merge", str(outcome.files_after_merge))
        table.add_row("Delete Files After", str(outcome.delete_files_after))
        table.add_row("Snapshots Expired", str(outcome.snapshots_expired))
        table.add_row("Old Parquet Files Cleaned", str(outcome.old_files_cleaned))
        table.add_row("Rows Preserved", str(outcome.rows_preserved))
        table.add_row("Total Spend Preserved (USD)", f"{outcome.total_cost_usd:,.4f}")
        self._console.print(table)

    def export_snapshots(
        self,
        report: BenchmarkReport,
        health: HealthReport,
        output_dir: Path,
    ) -> list[Path]:
        import cairosvg

        output_dir.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []

        # Snapshot 1: Scenarios 1 & 2
        c1 = Console(record=True, width=116, force_terminal=True)
        self._render_header(c1, report)
        for res in report.results[0:2]:
            self._render_scenario_panel(c1, res)
        p1 = output_dir / "01-acid-and-time-travel.png"
        self._svg_to_png(
            c1.export_svg(
                title="DuckLake 1.1 — Contracts, ACID Rollback & Time Travel",
                theme=CLEAN_LIGHT_THEME,
            ),
            p1,
            cairosvg,
        )
        written.append(p1)

        # Snapshot 2: Scenarios 3 & 4
        c2 = Console(record=True, width=116, force_terminal=True)
        for res in report.results[2:4]:
            self._render_scenario_panel(c2, res)
        p2 = output_dir / "02-schema-and-inlining.png"
        self._svg_to_png(
            c2.export_svg(
                title="DuckLake 1.1 — Schema Evolution, Partitioning & Data Inlining",
                theme=CLEAN_LIGHT_THEME,
            ),
            p2,
            cairosvg,
        )
        written.append(p2)

        # Snapshot 3: Scenarios 5 & 6
        c3 = Console(record=True, width=116, force_terminal=True)
        for res in report.results[4:6]:
            self._render_scenario_panel(c3, res)
        p3 = output_dir / "03-lifecycle-and-isolation.png"
        self._svg_to_png(
            c3.export_svg(
                title="DuckLake 1.1 — Storage Lifecycle & READ_ONLY Isolation",
                theme=CLEAN_LIGHT_THEME,
            ),
            p3,
            cairosvg,
        )
        written.append(p3)

        # Snapshot 4: Scenarios 7 & 8 (Forum Hardening: Replay/Decimal + Retry/Orphan/Pruning)
        c4 = Console(record=True, width=116, force_terminal=True)
        for res in report.results[6:8]:
            self._render_scenario_panel(c4, res)
        p4 = output_dir / "04-replay-and-resilience.png"
        self._svg_to_png(
            c4.export_svg(
                title="DuckLake 1.1 — Idempotent Replay, Retry, Orphan GC & Pruning",
                theme=CLEAN_LIGHT_THEME,
            ),
            p4,
            cairosvg,
        )
        written.append(p4)

        # Snapshot 5: Full 8-Scenario Scorecard + Operational Catalog Health
        c5 = Console(record=True, width=116, force_terminal=True)
        self._render_catalog_summary(c5, report)
        self._render_health_table(c5, health)
        p5 = output_dir / "05-scorecard-and-health.png"
        self._svg_to_png(
            c5.export_svg(
                title="DuckLake 1.1 — Enterprise 8-Scenario Scorecard & Health",
                theme=CLEAN_LIGHT_THEME,
            ),
            p5,
            cairosvg,
        )
        written.append(p5)

        return written

    @staticmethod
    def _svg_to_png(svg_markup: str, output_path: Path, cairosvg_mod: Any) -> None:
        cairosvg_mod.svg2png(
            bytestring=svg_markup.encode("utf-8"),
            write_to=str(output_path),
            scale=2.0,
        )

    @staticmethod
    def _render_header(console: Console, report: BenchmarkReport) -> None:
        status = (
            "[bold green]ALL SCENARIOS PASSED[/bold green]"
            if report.all_passed
            else "[bold red]FAILURE DETECTED[/bold red]"
        )
        console.print(
            Panel.fit(
                f"[bold blue]DuckLake 1.1 Enterprise FinOps Billing Ledger POC[/bold blue]\n"
                f"Engine: DuckDB {report.duckdb_version} + DuckLake 1.1  |  "
                f"Backend: {report.catalog_backend.upper()} (WAL)  |  "
                f"Precision: DECIMAL(18,4)\n"
                f"Catalog: {report.catalog_name}.{report.schema_name}  |  Status: {status}",
                border_style="blue",
                box=box.ROUNDED,
            )
        )

    @staticmethod
    def _render_scenario_panel(console: Console, result: ScenarioResult) -> None:
        badge = "[bold green]PASS[/bold green]" if result.passed else "[bold red]FAIL[/bold red]"
        table = Table(
            box=box.SIMPLE_HEAVY,
            show_header=True,
            header_style="bold blue",
            expand=True,
        )
        table.add_column("Metric", style="cyan", ratio=2)
        table.add_column("Verified Value", style="bold", justify="right", ratio=1)
        for key, value in result.metrics.items():
            if isinstance(value, Decimal):
                formatted = f"{value:,.4f}"
            elif isinstance(value, float):
                formatted = f"{value:,.2f}"
            else:
                formatted = str(value)
            table.add_row(key.replace("_", " "), formatted)

        detail_lines = "\n".join(f"• {line}" for line in result.details)
        console.print(
            Panel(
                f"{result.summary}\n\n{detail_lines}",
                title=f"{badge}  {result.scenario_id}: {result.title}",
                border_style="green" if result.passed else "red",
                box=box.ROUNDED,
            )
        )
        console.print(table)

    @staticmethod
    def _render_catalog_summary(console: Console, report: BenchmarkReport) -> None:
        scorecard = Table(
            title="Verified DuckLake 1.1 Enterprise 8-Scenario Scorecard",
            box=box.ROUNDED,
            header_style="bold blue",
            expand=True,
        )
        scorecard.add_column("Scenario", style="cyan")
        scorecard.add_column("Status", justify="center")
        scorecard.add_column("Outcome Summary")
        for res in report.results:
            badge = "[bold green]PASS[/bold green]" if res.passed else "[bold red]FAIL[/bold red]"
            scorecard.add_row(f"{res.scenario_id} — {res.title}", badge, res.summary)
        console.print(scorecard)

    @staticmethod
    def _render_health_table(console: Console, report: HealthReport) -> None:
        badge = (
            "[bold green]HEALTHY[/bold green]"
            if report.healthy
            else "[bold red]UNHEALTHY[/bold red]"
        )
        table = Table(
            title=f"DuckLake Operational Catalog Health ({report.catalog_backend.upper()} WAL)",
            box=box.ROUNDED,
            header_style="bold blue",
            expand=True,
        )
        table.add_column("Catalog Health Property", style="cyan")
        table.add_column("Verified Value", justify="right", style="bold")
        table.add_row("Overall Status", badge)
        table.add_row("DuckDB Engine", report.duckdb_version)
        table.add_row("Active Catalog Snapshots", str(report.snapshot_count))
        table.add_row("usage_events Row Count", str(report.usage_rows))
        table.add_row("usage_events Total Spend (USD)", f"{report.total_spend_usd:,.4f}")
        table.add_row("usage_events Parquet Data Files", str(report.usage_files))
        table.add_row("usage_events Delete Files", str(report.usage_delete_files))
        table.add_row("quarantined_events Dead-Letter Rows", str(report.quarantined_rows))
        table.add_row("billing_adjustments Credit/Debit Rows", str(report.adjustment_rows))
        table.add_row("team_budgets Row Count", str(report.budget_rows))
        console.print(table)
