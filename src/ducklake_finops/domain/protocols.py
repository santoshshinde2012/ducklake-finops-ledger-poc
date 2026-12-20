from __future__ import annotations

from typing import Protocol

from ducklake_finops.domain.models import (
    BenchmarkReport,
    ChangeFeedRow,
    ScenarioResult,
    SnapshotRecord,
    TableFileStats,
    TeamBudget,
    UsageEvent,
)


class LedgerDataGenerator(Protocol):
    """Generates deterministic synthetic FinOps usage and budget datasets."""

    def generate_initial_budgets(self) -> list[TeamBudget]: ...

    def generate_initial_events(self, count: int = 240) -> list[UsageEvent]: ...

    def generate_batch_events(
        self,
        start_id: int,
        count: int,
        service: str,
        billing_cycle: str,
    ) -> list[UsageEvent]: ...


class LakehouseCatalog(Protocol):
    """Lifecycle and basic inspection for a DuckLake catalog."""

    @property
    def duckdb_version(self) -> str: ...

    @property
    def catalog_name(self) -> str: ...

    @property
    def schema_name(self) -> str: ...

    def initialize(
        self,
        budgets: list[TeamBudget],
        events: list[UsageEvent],
    ) -> int: ...

    def current_snapshot_id(self) -> int: ...

    def list_snapshots(self) -> list[SnapshotRecord]: ...

    def count_usage_rows(self) -> int: ...

    def total_usage_cost(self) -> float: ...

    def get_team_budgets(self) -> list[TeamBudget]: ...

    def close(self) -> None: ...


class TransactionalWriter(Protocol):
    """Multi-table ACID write and rollback operations."""

    def commit_usage_and_budget_batch(
        self,
        events: list[UsageEvent],
    ) -> int: ...

    def attempt_atomic_batch_with_validation(
        self,
        events: list[UsageEvent],
    ) -> bool: ...


class TimeTravelReader(Protocol):
    """Snapshot time-travel queries and row-level change data feed."""

    def apply_billing_adjustments(
        self,
        reprice_service: str,
        rate_multiplier: float,
        delete_count: int,
        late_events: list[UsageEvent],
    ) -> int: ...

    def query_snapshot_summary(self, version: int) -> tuple[int, float]: ...

    def read_table_changes(
        self,
        start_version: int,
        end_version: int,
    ) -> list[ChangeFeedRow]: ...


class SchemaManager(Protocol):
    """Zero-rewrite schema evolution and historical schema inspection."""

    def add_cost_center_column(self) -> int: ...

    def insert_tagged_events(
        self,
        events: list[UsageEvent],
        cost_centers: dict[str, str],
    ) -> int: ...

    def columns_at_version(self, version: int) -> list[str]: ...

    def current_columns(self) -> list[str]: ...

    def count_null_and_tagged_cost_centers(self) -> tuple[int, int]: ...


class CompactionManager(Protocol):
    """Small-file micro-batch appends, metadata inspection, and file compaction."""

    def append_micro_batches(
        self,
        batches: list[list[UsageEvent]],
        cost_centers: dict[str, str],
    ) -> int: ...

    def table_file_stats(self, table_name: str) -> TableFileStats: ...

    def merge_adjacent_files(self) -> None: ...


class Scenario(Protocol):
    """Single executable verification scenario."""

    @property
    def scenario_id(self) -> str: ...

    @property
    def title(self) -> str: ...

    def run(self) -> ScenarioResult: ...


class ReportRenderer(Protocol):
    """Renders a completed BenchmarkReport to a human-readable destination."""

    def render(self, report: BenchmarkReport) -> None: ...
