from __future__ import annotations

from pathlib import Path

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.terminal_theme import TerminalTheme

from ducklake_finops.domain.models import BenchmarkReport, ScenarioResult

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
    """Renders verified DuckLake benchmark results to terminal and PNG snapshots."""

    def __init__(self, console: Console | None = None) -> None:
        self._console = console or Console(width=112)

    def render(self, report: BenchmarkReport) -> None:
        self._render_header(self._console, report)
        for result in report.results:
            self._render_scenario_panel(self._console, result)
        self._render_catalog_summary(self._console, report)

    def export_snapshots(self, report: BenchmarkReport, output_dir: Path) -> list[Path]:
        import cairosvg

        output_dir.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []

        # Snapshot 1: Scenarios 1 & 2 (ACID Rollback + Time Travel & CDF)
        c1 = Console(record=True, width=108, force_terminal=True)
        self._render_header(c1, report)
        for res in report.results[:2]:
            self._render_scenario_panel(c1, res)
        p1 = output_dir / "01-acid-and-time-travel.png"
        self._svg_to_png(
            c1.export_svg(
                title="DuckLake 1.1 — ACID Rollback & Time Travel", theme=CLEAN_LIGHT_THEME
            ),
            p1,
            cairosvg,
        )
        written.append(p1)

        # Snapshot 2: Scenarios 3 & 4 (Zero-Rewrite Schema Evolution + Compaction)
        c2 = Console(record=True, width=108, force_terminal=True)
        for res in report.results[2:4]:
            self._render_scenario_panel(c2, res)
        p2 = output_dir / "02-schema-and-compaction.png"
        self._svg_to_png(
            c2.export_svg(
                title="DuckLake 1.1 — Schema Evolution & File Compaction",
                theme=CLEAN_LIGHT_THEME,
            ),
            p2,
            cairosvg,
        )
        written.append(p2)

        # Snapshot 3: End-to-End Scorecard & SQL Catalog State
        c3 = Console(record=True, width=108, force_terminal=True)
        self._render_catalog_summary(c3, report)
        p3 = output_dir / "03-catalog-summary.png"
        self._svg_to_png(
            c3.export_svg(
                title="DuckLake 1.1 — Verified Scorecard & Catalog State", theme=CLEAN_LIGHT_THEME
            ),
            p3,
            cairosvg,
        )
        written.append(p3)

        return written

    @staticmethod
    def _svg_to_png(svg_markup: str, output_path: Path, cairosvg_mod: object) -> None:
        svg2png = cairosvg_mod.svg2png  # type: ignore[attr-defined]
        svg2png(bytestring=svg_markup.encode("utf-8"), write_to=str(output_path), scale=2.0)

    @staticmethod
    def _render_header(console: Console, report: BenchmarkReport) -> None:
        status = (
            "[bold green]ALL SCENARIOS PASSED[/bold green]"
            if report.all_passed
            else "[bold red]FAILURE DETECTED[/bold red]"
        )
        console.print(
            Panel.fit(
                f"[bold blue]DuckLake FinOps Billing Ledger POC[/bold blue]\n"
                f"Engine: DuckDB {report.duckdb_version} + DuckLake 1.1  |  "
                f"Catalog: {report.catalog_name}.{report.schema_name}\n"
                f"Status: {status}",
                border_style="blue",
                box=box.ROUNDED,
            )
        )

    @staticmethod
    def _render_scenario_panel(console: Console, result: ScenarioResult) -> None:
        badge = "[bold green]PASS[/bold green]" if result.passed else "[bold red]FAIL[/bold red]"
        table = Table(box=box.SIMPLE_HEAVY, show_header=True, header_style="bold blue", expand=True)
        table.add_column("Metric", style="cyan", ratio=2)
        table.add_column("Verified Value", style="bold", justify="right", ratio=1)
        for key, value in result.metrics.items():
            formatted = f"{value:,.2f}" if isinstance(value, float) else str(value)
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
            title="Verified DuckLake 1.1 Scenario Scorecard",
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

        stats = report.final_usage_stats
        catalog_table = Table(
            title="Final DuckLake SQL Catalog State (usage_events + team_budgets)",
            box=box.ROUNDED,
            header_style="bold blue",
            expand=True,
        )
        catalog_table.add_column("Catalog Property", style="cyan")
        catalog_table.add_column("Verified Value", justify="right", style="bold")
        catalog_table.add_row("DuckDB Engine", report.duckdb_version)
        catalog_table.add_row("Total Catalog Snapshots", str(report.snapshot_count))
        catalog_table.add_row("usage_events Row Count", str(stats.row_count))
        catalog_table.add_row("usage_events Total Spend (USD)", f"{stats.total_cost_usd:,.2f}")
        catalog_table.add_row("usage_events Parquet Data Files", str(stats.file_count))
        catalog_table.add_row("usage_events Delete Files", str(stats.delete_file_count))
        catalog_table.add_row("team_budgets Row Count", str(report.final_budget_rows))
        console.print(catalog_table)
