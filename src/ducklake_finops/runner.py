from __future__ import annotations

from collections.abc import Sequence

from ducklake_finops.domain.models import BenchmarkReport, ScenarioResult
from ducklake_finops.domain.protocols import (
    LakehouseCatalog,
    LedgerDataGenerator,
    LifecycleManager,
    Scenario,
)
from ducklake_finops.observability.logging import StructuredLogger


class LedgerBenchmarkRunner:
    """High-level orchestrator depending exclusively on narrow domain protocols."""

    def __init__(
        self,
        catalog: LakehouseCatalog,
        lifecycle: LifecycleManager,
        generator: LedgerDataGenerator,
        scenarios: Sequence[Scenario],
        logger: StructuredLogger | None = None,
    ) -> None:
        self._catalog = catalog
        self._lifecycle = lifecycle
        self._generator = generator
        self._scenarios = tuple(scenarios)
        self._logger = logger or StructuredLogger(enabled=False)

    def execute(self, initial_event_count: int = 240) -> BenchmarkReport:
        self._logger.emit(
            "run.started",
            catalog_backend=self._catalog.catalog_backend,
            initial_event_count=initial_event_count,
        )
        budgets = self._generator.generate_initial_budgets()
        events = self._generator.generate_initial_events(count=initial_event_count)
        init_snap = self._catalog.initialize(budgets=budgets, events=events)
        self._logger.emit("catalog.initialized", snapshot_id=init_snap, rows=len(events))

        results: list[ScenarioResult] = []
        for scenario in self._scenarios:
            result = scenario.run()
            self._logger.emit(
                "scenario.completed",
                scenario_id=result.scenario_id,
                passed=result.passed,
            )
            results.append(result)

        final_stats = self._lifecycle.table_file_stats("usage_events")
        final_budgets = self._catalog.get_team_budgets()
        snapshots = self._catalog.list_snapshots()
        quarantined_rows = self._catalog.count_quarantined_rows()
        adjustment_rows = self._catalog.count_adjustment_rows()

        report = BenchmarkReport(
            correlation_id=self._logger.correlation_id,
            duckdb_version=self._catalog.duckdb_version,
            catalog_backend=self._catalog.catalog_backend,
            catalog_name=self._catalog.catalog_name,
            schema_name=self._catalog.schema_name,
            results=tuple(results),
            snapshot_count=len(snapshots),
            final_usage_stats=final_stats,
            final_budget_rows=len(final_budgets),
            final_quarantined_rows=quarantined_rows,
            final_adjustment_rows=adjustment_rows,
        )
        self._logger.emit(
            "run.completed",
            all_passed=report.all_passed,
            snapshot_count=report.snapshot_count,
            final_rows=final_stats.row_count,
        )
        return report
