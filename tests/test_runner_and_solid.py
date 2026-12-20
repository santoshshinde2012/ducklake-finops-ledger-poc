from __future__ import annotations

from decimal import Decimal

from ducklake_finops.domain.models import (
    HealthReport,
    LifecycleOutcome,
    ScenarioResult,
    SnapshotRecord,
    TableFileStats,
    TeamBudget,
    UsageEvent,
)
from ducklake_finops.runner import LedgerBenchmarkRunner


class _StubGenerator:
    def generate_initial_budgets(self) -> list[TeamBudget]:
        return [TeamBudget("platform", Decimal("1000.0000"), Decimal("0.0000"), "tier-1")]

    def generate_initial_events(self, count: int = 240) -> list[UsageEvent]:
        return [
            UsageEvent(
                1,
                "platform",
                "compute",
                "us-east",
                Decimal("10.0000"),
                Decimal("1.0000"),
                Decimal("10.0000"),
                "cycle-01",
            )
        ]

    def generate_batch_events(
        self, start_id: int, count: int, service: str, billing_cycle: str
    ) -> list[UsageEvent]:
        return []


class _StubCatalog:
    duckdb_version = "stub-2.0"
    catalog_backend = "sqlite"
    catalog_name = "stub_lake"
    schema_name = "stub_finops"

    def __init__(self) -> None:
        self.initialized = False

    def initialize(self, budgets: list[TeamBudget], events: list[UsageEvent]) -> int:
        self.initialized = True
        return 1

    def current_snapshot_id(self) -> int:
        return 1

    def list_snapshots(self) -> list[SnapshotRecord]:
        return [SnapshotRecord(0, 0), SnapshotRecord(1, 1)]

    def count_usage_rows(self) -> int:
        return 1

    def total_usage_cost(self) -> Decimal:
        return Decimal("10.0000")

    def existing_event_ids(self) -> set[int]:
        return {1}

    def count_quarantined_rows(self) -> int:
        return 0

    def count_adjustment_rows(self) -> int:
        return 0

    def get_team_budgets(self) -> list[TeamBudget]:
        return [TeamBudget("platform", Decimal("1000.0000"), Decimal("10.0000"), "tier-1")]

    def health_check(self) -> HealthReport:
        return HealthReport(
            True,
            "stub-2.0",
            "sqlite",
            "stub_lake",
            "stub_finops",
            2,
            1,
            1,
            0,
            0,
            0,
            1,
            Decimal("10.0000"),
        )

    def run_full_storage_lifecycle(self, *, keep_recent_snapshots: int = 8) -> LifecycleOutcome:
        return LifecycleOutcome(1, 0, 0, 1, 0, 0, 0, 1, Decimal("10.0000"))

    def table_file_stats(self, table_name: str) -> TableFileStats:
        return TableFileStats(table_name, 1, 0, 1, Decimal("10.0000"))

    def close(self) -> None:
        return None


class _CustomExtensionScenario:
    """Demonstrates Open/Closed: new scenario plugs into runner with zero runner edits."""

    scenario_id = "99-custom-extension"
    title = "Custom Plug-In Scenario"

    def run(self) -> ScenarioResult:
        return ScenarioResult(
            scenario_id=self.scenario_id,
            title=self.title,
            passed=True,
            summary="Plug-in scenario succeeded via Protocol.",
            metrics={"checked": 1},
        )


def test_runner_depends_only_on_protocols_and_is_open_for_extension() -> None:
    stub = _StubCatalog()
    runner = LedgerBenchmarkRunner(
        catalog=stub,
        lifecycle=stub,
        generator=_StubGenerator(),
        scenarios=(_CustomExtensionScenario(),),
    )
    report = runner.execute(initial_event_count=1)
    assert stub.initialized is True
    assert report.all_passed is True
    assert len(report.results) == 1
    assert report.results[0].scenario_id == "99-custom-extension"
    assert report.duckdb_version == "stub-2.0"
