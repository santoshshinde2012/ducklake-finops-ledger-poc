from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Protocol, TypeVar

from ducklake_finops.domain.models import (
    BenchmarkReport,
    BenchmarkSuiteReport,
    BillingAdjustment,
    ChangeFeedRow,
    ContractValidationResult,
    HealthReport,
    IsolationOutcome,
    LifecycleOutcome,
    QuarantinedEvent,
    ReplayAdjustmentOutcome,
    ResiliencePruningOutcome,
    ScenarioResult,
    SnapshotRecord,
    TableFileStats,
    TeamBudget,
    UsageEvent,
)

T = TypeVar("T")


class RetryPolicy(Protocol):
    """Retry strategy for transient catalog lock or OCC conflict errors."""

    def execute(self, operation: Callable[[], T]) -> tuple[T, int]: ...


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


class ContractValidator(Protocol):
    """Validates candidate billing events against enterprise data contracts."""

    def validate_batch(
        self,
        events: list[UsageEvent],
        existing_event_ids: set[int],
    ) -> ContractValidationResult: ...


class LakehouseCatalog(Protocol):
    """Lifecycle and basic inspection for a DuckLake catalog."""

    @property
    def duckdb_version(self) -> str: ...

    @property
    def catalog_backend(self) -> str: ...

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

    def total_usage_cost(self) -> Decimal: ...

    def existing_event_ids(self) -> set[int]: ...

    def count_quarantined_rows(self) -> int: ...

    def count_adjustment_rows(self) -> int: ...

    def get_team_budgets(self) -> list[TeamBudget]: ...

    def health_check(self) -> HealthReport: ...

    def close(self) -> None: ...


class TransactionalWriter(Protocol):
    """Multi-table ACID write, quarantine routing, and atomic rollback."""

    def commit_usage_and_budget_batch(self, events: list[UsageEvent]) -> int: ...

    def record_quarantined_events(self, events: list[QuarantinedEvent]) -> int: ...

    def attempt_atomic_batch_with_validation(self, events: list[UsageEvent]) -> bool: ...


class TimeTravelReader(Protocol):
    """Snapshot time-travel queries and row-level change data feed."""

    def apply_billing_adjustments(
        self,
        reprice_service: str,
        rate_multiplier: Decimal,
        delete_count: int,
        late_events: list[UsageEvent],
    ) -> int: ...

    def query_snapshot_summary(self, version: int) -> tuple[int, Decimal]: ...

    def read_table_changes(
        self,
        start_version: int,
        end_version: int,
    ) -> list[ChangeFeedRow]: ...


class SchemaManager(Protocol):
    """Zero-rewrite schema evolution (ADD COLUMN and RENAME COLUMN)."""

    def add_and_rename_cost_center_column(self) -> tuple[int, int]: ...

    def insert_tagged_events(
        self,
        events: list[UsageEvent],
        cost_centers: dict[str, str],
    ) -> int: ...

    def columns_at_version(self, version: int) -> list[str]: ...

    def current_columns(self) -> list[str]: ...

    def count_null_and_tagged_cost_centers(self) -> tuple[int, int]: ...


class InliningManager(Protocol):
    """Partitioning, sorting, data inlining, and explicit flush to Parquet."""

    def configure_partitioning_and_sorting(self) -> None: ...

    def append_inlined_micro_batches(
        self,
        batches: list[list[UsageEvent]],
        cost_centers: dict[str, str],
    ) -> tuple[int, int]: ...

    def flush_inlined_data(self) -> int: ...

    def table_file_stats(self, table_name: str) -> TableFileStats: ...

    def count_partition_directories(self) -> int: ...


class LifecycleManager(Protocol):
    """Delete-file rewrite, adjacent-file merge, snapshot expiration, and cleanup."""

    def run_full_storage_lifecycle(
        self,
        *,
        keep_recent_snapshots: int = 8,
    ) -> LifecycleOutcome: ...

    def table_file_stats(self, table_name: str) -> TableFileStats: ...


class IsolationVerifier(Protocol):
    """Verifies READ_ONLY snapshot-pinned isolation alongside live writer commits."""

    def verify_concurrent_snapshot_isolation(
        self,
        new_events: list[UsageEvent],
        cost_centers: dict[str, str],
    ) -> IsolationOutcome: ...


class ReplayAdjustmentManager(Protocol):
    """Idempotent replay, late-arriving credit adjustments, and exact Decimal verification."""

    def verify_idempotent_replay_and_adjustment(
        self,
        replay_events: list[UsageEvent],
        adjustment: BillingAdjustment,
        untagged_events: list[UsageEvent],
    ) -> ReplayAdjustmentOutcome: ...


class ResiliencePruningVerifier(Protocol):
    """Conflict retry recovery, orphan Parquet file GC, and live partition pruning proof."""

    def verify_conflict_retry_orphan_gc_and_pruning(
        self,
        retry_policy: RetryPolicy,
        pruned_cycle: str,
    ) -> ResiliencePruningOutcome: ...


class Scenario(Protocol):
    """Single executable verification scenario."""

    @property
    def scenario_id(self) -> str: ...

    @property
    def title(self) -> str: ...

    def run(self) -> ScenarioResult: ...


class ReportRenderer(Protocol):
    """Renders completed reports to a human-readable destination."""

    def render(self, report: BenchmarkReport) -> None: ...

    def render_health(self, report: HealthReport) -> None: ...


class BenchmarkSuite(Protocol):
    """Runs repeatable empirical benchmarks against a live DuckLake 1.1 runtime."""

    def run_all(self) -> BenchmarkSuiteReport: ...
