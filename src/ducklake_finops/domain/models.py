from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class UsageEvent:
    """Single synthetic cloud usage billing event."""

    event_id: int
    team: str
    service: str
    region: str
    usage_units: float
    unit_price_usd: float
    cost_usd: float
    billing_cycle: str


@dataclass(frozen=True, slots=True)
class QuarantinedEvent:
    """Invalid billing event routed to the dead-letter quarantine table."""

    event_id: int
    team: str
    service: str
    cost_usd: float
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
    budget_cap_usd: float
    allocated_spend_usd: float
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
    total_cost_usd: float


@dataclass(frozen=True, slots=True)
class ChangeFeedRow:
    """Row-level change emitted by ducklake_table_changes."""

    snapshot_id: int
    change_type: str
    event_id: int
    team: str
    service: str
    cost_usd: float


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
    total_cost_usd: float


@dataclass(frozen=True, slots=True)
class IsolationOutcome:
    """Verified metrics from concurrent writer and READ_ONLY snapshot reader."""

    pinned_snapshot: int
    pinned_rows_before_write: int
    pinned_cost_before_write: float
    writer_rows_after_commit: int
    writer_cost_after_commit: float
    pinned_rows_after_write: int
    pinned_cost_after_write: float
    fresh_reader_rows: int
    fresh_reader_cost: float
    read_only_write_blocked: bool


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
    budget_rows: int
    total_spend_usd: float


@dataclass(frozen=True, slots=True)
class ScenarioResult:
    """Structured outcome of a single verified DuckLake scenario."""

    scenario_id: str
    title: str
    passed: bool
    summary: str
    metrics: dict[str, str | int | float] = field(default_factory=dict)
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

    @property
    def all_passed(self) -> bool:
        return all(item.passed for item in self.results)
