from __future__ import annotations

from ducklake_finops.domain.models import (
    ScenarioResult,
    SnapshotRecord,
    TableFileStats,
    TeamBudget,
    UsageEvent,
)
from ducklake_finops.runner import LedgerBenchmarkRunner


class _StubGenerator:
    def generate_initial_budgets(self) -> list[TeamBudget]:
        return [TeamBudget("platform", 1000.0, 0.0, "tier-1")]

    def generate_initial_events(self, count: int = 240) -> list[UsageEvent]:
        return [UsageEvent(1, "platform", "compute", "us-east", 10.0, 1.0, 10.0, "cycle-01")]

    def generate_batch_events(
        self, start_id: int, count: int, service: str, billing_cycle: str
    ) -> list[UsageEvent]:
        return []


class _StubCatalog:
    duckdb_version = "stub-2.0"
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

    def total_usage_cost(self) -> float:
        return 10.0

    def get_team_budgets(self) -> list[TeamBudget]:
        return [TeamBudget("platform", 1000.0, 10.0, "tier-1")]

    def append_micro_batches(
        self, batches: list[list[UsageEvent]], cost_centers: dict[str, str]
    ) -> int:
        return 1

    def table_file_stats(self, table_name: str) -> TableFileStats:
        return TableFileStats(
            table_name, file_count=1, delete_file_count=0, row_count=1, total_cost_usd=10.0
        )

    def merge_adjacent_files(self) -> None:
        return None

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
        compaction=stub,
        generator=_StubGenerator(),
        scenarios=(_CustomExtensionScenario(),),
    )
    report = runner.execute(initial_event_count=1)
    assert stub.initialized is True
    assert report.all_passed is True
    assert len(report.results) == 1
    assert report.results[0].scenario_id == "99-custom-extension"
    assert report.duckdb_version == "stub-2.0"
