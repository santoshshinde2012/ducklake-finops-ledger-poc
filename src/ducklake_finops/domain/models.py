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

    duckdb_version: str
    catalog_name: str
    schema_name: str
    results: tuple[ScenarioResult, ...]
    snapshot_count: int
    final_usage_stats: TableFileStats
    final_budget_rows: int

    @property
    def all_passed(self) -> bool:
        return all(item.passed for item in self.results)
