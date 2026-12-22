from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class UsageEvent:
    """Single synthetic cloud usage billing event with exact fixed-point USD amounts."""

    event_id: int
    team: str
    service: str
    region: str
    usage_units: Decimal
    unit_price_usd: Decimal
    cost_usd: Decimal
    billing_cycle: str


@dataclass(frozen=True, slots=True)
class BillingAdjustment:
    """Append-only credit or debit correction referencing an earlier finalized event."""

    adjustment_id: int
    original_event_id: int
    team: str
    service: str
    adjustment_usd: Decimal
    closed_cycle: str
    posting_cycle: str
    reason: str


@dataclass(frozen=True, slots=True)
class QuarantinedEvent:
    """Invalid billing event routed to the dead-letter quarantine table."""

    event_id: int
    team: str
    service: str
    cost_usd: Decimal
    reason_code: str
    reason_detail: str


@dataclass(frozen=True, slots=True)
class ContractValidationResult:
    """Result of pre-commit FinOps data contract validation."""

    valid_events: tuple[UsageEvent, ...]
    quarantined_events: tuple[QuarantinedEvent, ...]


@dataclass(frozen=True, slots=True)
class TeamBudget:
    """Budget cap and tracked spend for one engineering team."""

    team: str
    budget_cap_usd: Decimal
    allocated_spend_usd: Decimal
    owner_tier: str


@dataclass(frozen=True, slots=True)
class SnapshotRecord:
    """Metadata row returned from DuckLake's SQL snapshot table."""

    snapshot_id: int
    schema_version: int


@dataclass(frozen=True, slots=True)
class TableFileStats:
    """Storage statistics for a single table in the DuckLake catalog."""

    table_name: str
    file_count: int
    delete_file_count: int
    row_count: int
    total_cost_usd: Decimal


@dataclass(frozen=True, slots=True)
class ChangeFeedRow:
    """Row-level change emitted by ducklake_table_changes."""

    snapshot_id: int
    change_type: str
    event_id: int
    team: str
    service: str
    cost_usd: Decimal


@dataclass(frozen=True, slots=True)
class LifecycleOutcome:
    """Verified metrics from storage rewrite, merge, expiration, and cleanup."""

    files_before: int
    delete_files_before: int
    files_rewritten: int
    files_after_merge: int
    delete_files_after: int
    snapshots_expired: int
    old_files_cleaned: int
    rows_preserved: int
    total_cost_usd: Decimal


@dataclass(frozen=True, slots=True)
class IsolationOutcome:
    """Verified metrics from concurrent writer and READ_ONLY snapshot reader."""

    pinned_snapshot: int
    pinned_rows_before_write: int
    pinned_cost_before_write: Decimal
    writer_rows_after_commit: int
    writer_cost_after_commit: Decimal
    pinned_rows_after_write: int
    pinned_cost_after_write: Decimal
    fresh_reader_rows: int
    fresh_reader_cost: Decimal
    read_only_write_blocked: bool


@dataclass(frozen=True, slots=True)
class ReplayAdjustmentOutcome:
    """Verified metrics for idempotent export replay, credit adjustment, and exact Decimal math."""

    replayed_rows_submitted: int
    duplicate_rows_skipped: int
    rows_inserted_on_replay: int
    spend_drift_on_replay_usd: Decimal
    closed_cycle_rows_mutated: int
    adjustment_recorded_usd: Decimal
    budget_delta_applied_usd: Decimal
    exact_decimal_check_passed: bool
    unallocated_fallback_rows: int


@dataclass(frozen=True, slots=True)
class ResiliencePruningOutcome:
    """Verified metrics for transient conflict retry, orphan GC, and partition pruning."""

    retry_attempts_used: int
    retry_recovered: bool
    orphan_files_deleted: int
    full_scan_files_read: int
    pruned_scan_files_read: int
    files_pruned: int
    pruned_cycle: str
    rows_preserved: int


@dataclass(frozen=True, slots=True)
class HealthReport:
    """Operational health check summary for an existing DuckLake catalog."""

    healthy: bool
    duckdb_version: str
    catalog_backend: str
    catalog_name: str
    schema_name: str
    snapshot_count: int
    usage_rows: int
    usage_files: int
    usage_delete_files: int
    quarantined_rows: int
    adjustment_rows: int
    budget_rows: int
    total_spend_usd: Decimal


@dataclass(frozen=True, slots=True)
class ScenarioResult:
    """Structured outcome of a single verified DuckLake scenario."""

    scenario_id: str
    title: str
    passed: bool
    summary: str
    metrics: dict[str, str | int | float | Decimal] = field(default_factory=dict)
    details: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class BenchmarkReport:
    """Aggregated result across all scenarios plus final catalog state."""

    correlation_id: str
    duckdb_version: str
    catalog_backend: str
    catalog_name: str
    schema_name: str
    results: tuple[ScenarioResult, ...]
    snapshot_count: int
    final_usage_stats: TableFileStats
    final_budget_rows: int
    final_quarantined_rows: int
    final_adjustment_rows: int

    @property
    def all_passed(self) -> bool:
        return all(item.passed for item in self.results)


@dataclass(frozen=True, slots=True)
class InliningBenchmark:
    """Measured micro-batch ingestion with Data Inlining ON vs OFF."""

    micro_batches: int
    total_rows: int
    inlining_on_ms: float
    inlining_off_ms: float
    files_inlining_on: int
    files_inlining_off: int
    parquet_bytes_on: int
    parquet_bytes_off: int


@dataclass(frozen=True, slots=True)
class CompactionBenchmark:
    """Measured query latency and scan I/O before vs after adjacent-file compaction."""

    files_before: int
    files_after: int
    files_read_before: int
    files_read_after: int
    uncompacted_query_ms: float
    compacted_query_ms: float


@dataclass(frozen=True, slots=True)
class PruningBenchmark:
    """Measured unfiltered vs partition-filtered scan latency and files read."""

    partition_count: int
    pruned_cycle: str
    full_scan_files_read: int
    pruned_scan_files_read: int
    full_scan_ms: float
    pruned_scan_ms: float


@dataclass(frozen=True, slots=True)
class CatalogLatencyBenchmark:
    """Measured SQL metadata catalog lookup latency across accumulated snapshots."""

    snapshot_count: int
    snapshots_query_ms: float
    table_info_query_ms: float


@dataclass(frozen=True, slots=True)
class BenchmarkSuiteReport:
    """Aggregated live empirical benchmark results on DuckDB + DuckLake 1.1."""

    duckdb_version: str
    catalog_backend: str
    inlining: InliningBenchmark
    compaction: CompactionBenchmark
    pruning: PruningBenchmark
    catalog_latency: CatalogLatencyBenchmark
