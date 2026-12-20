from __future__ import annotations

from collections.abc import Sequence

from ducklake_finops.domain.models import BenchmarkReport, ScenarioResult
from ducklake_finops.domain.protocols import (
    CompactionManager,
    LakehouseCatalog,
    LedgerDataGenerator,
    Scenario,
)


class LedgerBenchmarkRunner:
    """High-level orchestrator depending exclusively on narrow domain protocols."""

    def __init__(
        self,
        catalog: LakehouseCatalog,
        compaction: CompactionManager,
        generator: LedgerDataGenerator,
        scenarios: Sequence[Scenario],
    ) -> None:
        self._catalog = catalog
        self._compaction = compaction
        self._generator = generator
        self._scenarios = tuple(scenarios)

    def execute(self, initial_event_count: int = 240) -> BenchmarkReport:
        budgets = self._generator.generate_initial_budgets()
        events = self._generator.generate_initial_events(count=initial_event_count)
        self._catalog.initialize(budgets=budgets, events=events)

        results: list[ScenarioResult] = []
        for scenario in self._scenarios:
            results.append(scenario.run())

        final_stats = self._compaction.table_file_stats("usage_events")
        final_budgets = self._catalog.get_team_budgets()
        snapshots = self._catalog.list_snapshots()

        return BenchmarkReport(
            duckdb_version=self._catalog.duckdb_version,
            catalog_name=self._catalog.catalog_name,
            schema_name=self._catalog.schema_name,
            results=tuple(results),
            snapshot_count=len(snapshots),
            final_usage_stats=final_stats,
            final_budget_rows=len(final_budgets),
        )
