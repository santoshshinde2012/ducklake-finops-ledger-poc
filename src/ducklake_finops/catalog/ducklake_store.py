from __future__ import annotations

import json
from collections import defaultdict
from decimal import Decimal
from typing import Any

import duckdb

from ducklake_finops.catalog.retry import TransientCatalogConflictError
from ducklake_finops.config import LedgerConfig
from ducklake_finops.domain.models import (
    BillingAdjustment,
    ChangeFeedRow,
    HealthReport,
    IsolationOutcome,
    LifecycleOutcome,
    QuarantinedEvent,
    ReplayAdjustmentOutcome,
    ResiliencePruningOutcome,
    SnapshotRecord,
    TableFileStats,
    TeamBudget,
    UsageEvent,
)
from ducklake_finops.domain.protocols import RetryPolicy

QUANT = Decimal("0.0001")
ZERO = Decimal("0.0000")


def _to_dec(value: Any) -> Decimal:
    if value is None:
        return ZERO
    if isinstance(value, Decimal):
        return value.quantize(QUANT)
    return Decimal(str(value)).quantize(QUANT)


def _extract_total_files_read(plan: Any) -> int:
    """Recursively extract DuckDB DUCKLAKE_SCAN 'Total Files Read' from EXPLAIN ANALYZE JSON."""
    if isinstance(plan, dict):
        name = str(plan.get("operator_name") or plan.get("name") or "")
        if "DUCKLAKE_SCAN" in name.upper():
            extra = plan.get("extra_info")
            if isinstance(extra, dict) and "Total Files Read" in extra:
                return int(extra["Total Files Read"])
        for val in plan.values():
            found = _extract_total_files_read(val)
            if found > 0:
                return found
    elif isinstance(plan, list):
        for item in plan:
            found = _extract_total_files_read(item)
            if found > 0:
                return found
    return 0


class LedgerInvariantError(ValueError):
    """Raised when a multi-table billing batch violates ledger invariants."""


class DuckLakeStore:
    """DuckDB + DuckLake 1.1 enterprise catalog store with exact DECIMAL(18, 4) arithmetic."""

    def __init__(self, config: LedgerConfig, *, read_only: bool = False) -> None:
        self._config = config
        self._read_only = read_only
        if not read_only:
            config.work_dir.mkdir(parents=True, exist_ok=True)
            config.data_path.mkdir(parents=True, exist_ok=True)

        self._con = duckdb.connect()
        self._con.execute("INSTALL ducklake; LOAD ducklake;")
        if config.catalog_backend == "sqlite":
            self._con.execute("INSTALL sqlite; LOAD sqlite;")
        else:
            self._con.execute("INSTALL postgres; LOAD postgres;")

        self._con.execute("SET ducklake_max_retry_count = 25")
        self._con.execute("SET ducklake_retry_backoff = 1.5")
        self._con.execute("SET ducklake_retry_wait_ms = 50")

        uri = config.build_attach_uri()
        opts = config.build_attach_options(read_only=read_only)
        self._con.execute(f"ATTACH '{uri}' AS {config.catalog_name} ({opts})")

    @property
    def duckdb_version(self) -> str:
        return str(duckdb.__version__)

    @property
    def catalog_backend(self) -> str:
        return self._config.catalog_backend

    @property
    def catalog_name(self) -> str:
        return self._config.catalog_name

    @property
    def schema_name(self) -> str:
        return self._config.schema_name

    @property
    def _usage_fqn(self) -> str:
        return f"{self.catalog_name}.{self.schema_name}.usage_events"

    @property
    def _budgets_fqn(self) -> str:
        return f"{self.catalog_name}.{self.schema_name}.team_budgets"

    @property
    def _quarantine_fqn(self) -> str:
        return f"{self.catalog_name}.{self.schema_name}.quarantined_events"

    @property
    def _adjustments_fqn(self) -> str:
        return f"{self.catalog_name}.{self.schema_name}.billing_adjustments"

    def initialize(
        self,
        budgets: list[TeamBudget],
        events: list[UsageEvent],
    ) -> int:
        self._con.execute(f"CREATE SCHEMA IF NOT EXISTS {self.catalog_name}.{self.schema_name}")
        self._con.execute(
            f"""
            CREATE TABLE {self._usage_fqn} (
                event_id INTEGER,
                team VARCHAR,
                service VARCHAR,
                region VARCHAR,
                usage_units DECIMAL(18, 4),
                unit_price_usd DECIMAL(18, 4),
                cost_usd DECIMAL(18, 4),
                billing_cycle VARCHAR
            )
            """
        )
        self._con.execute(
            f"""
            CREATE TABLE {self._budgets_fqn} (
                team VARCHAR,
                budget_cap_usd DECIMAL(18, 4),
                allocated_spend_usd DECIMAL(18, 4),
                owner_tier VARCHAR
            )
            """
        )
        self._con.execute(
            f"""
            CREATE TABLE {self._quarantine_fqn} (
                event_id INTEGER,
                team VARCHAR,
                service VARCHAR,
                cost_usd DECIMAL(18, 4),
                reason_code VARCHAR,
                reason_detail VARCHAR
            )
            """
        )
        self._con.execute(
            f"""
            CREATE TABLE {self._adjustments_fqn} (
                adjustment_id INTEGER,
                original_event_id INTEGER,
                team VARCHAR,
                service VARCHAR,
                adjustment_usd DECIMAL(18, 4),
                closed_cycle VARCHAR,
                posting_cycle VARCHAR,
                reason VARCHAR
            )
            """
        )

        spend_by_team: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for ev in events:
            spend_by_team[ev.team] += ev.cost_usd

        self._con.execute("BEGIN TRANSACTION")
        try:
            self._con.executemany(
                f"INSERT INTO {self._budgets_fqn} VALUES (?, ?, ?, ?)",
                [
                    (
                        b.team,
                        b.budget_cap_usd,
                        (b.allocated_spend_usd + spend_by_team[b.team]).quantize(QUANT),
                        b.owner_tier,
                    )
                    for b in budgets
                ],
            )
            self._con.executemany(
                f"INSERT INTO {self._usage_fqn} VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        ev.event_id,
                        ev.team,
                        ev.service,
                        ev.region,
                        ev.usage_units,
                        ev.unit_price_usd,
                        ev.cost_usd,
                        ev.billing_cycle,
                    )
                    for ev in events
                ],
            )
            self._con.execute("COMMIT")
        except Exception:
            self._con.execute("ROLLBACK")
            raise
        self._con.execute(f"CALL ducklake_flush_inlined_data('{self.catalog_name}')")
        return self.current_snapshot_id()

    def current_snapshot_id(self) -> int:
        row = self._con.execute(
            f"SELECT COALESCE(MAX(snapshot_id), 0) FROM ducklake_snapshots('{self.catalog_name}')"
        ).fetchone()
        return int(row[0]) if row is not None else 0

    def list_snapshots(self) -> list[SnapshotRecord]:
        rows = self._con.execute(
            f"""
            SELECT snapshot_id, schema_version
            FROM ducklake_snapshots('{self.catalog_name}')
            ORDER BY snapshot_id
            """
        ).fetchall()
        return [SnapshotRecord(snapshot_id=int(r[0]), schema_version=int(r[1])) for r in rows]

    def count_usage_rows(self) -> int:
        row = self._con.execute(f"SELECT COUNT(*) FROM {self._usage_fqn}").fetchone()
        return int(row[0]) if row is not None else 0

    def total_usage_cost(self) -> Decimal:
        row = self._con.execute(
            f"SELECT COALESCE(SUM(cost_usd), CAST(0 AS DECIMAL(18, 4))) FROM {self._usage_fqn}"
        ).fetchone()
        return _to_dec(row[0]) if row is not None else ZERO

    def existing_event_ids(self) -> set[int]:
        rows = self._con.execute(f"SELECT event_id FROM {self._usage_fqn}").fetchall()
        return {int(r[0]) for r in rows}

    def count_quarantined_rows(self) -> int:
        row = self._con.execute(f"SELECT COUNT(*) FROM {self._quarantine_fqn}").fetchone()
        return int(row[0]) if row is not None else 0

    def count_adjustment_rows(self) -> int:
        row = self._con.execute(f"SELECT COUNT(*) FROM {self._adjustments_fqn}").fetchone()
        return int(row[0]) if row is not None else 0

    def get_team_budgets(self) -> list[TeamBudget]:
        rows = self._con.execute(
            f"""
            SELECT team, budget_cap_usd, allocated_spend_usd, owner_tier
            FROM {self._budgets_fqn}
            ORDER BY team
            """
        ).fetchall()
        return [
            TeamBudget(
                team=str(r[0]),
                budget_cap_usd=_to_dec(r[1]),
                allocated_spend_usd=_to_dec(r[2]),
                owner_tier=str(r[3]),
            )
            for r in rows
        ]

    def health_check(self) -> HealthReport:
        stats = self.table_file_stats("usage_events")
        snapshots = self.list_snapshots()
        budgets = self.get_team_budgets()
        quarantined = self.count_quarantined_rows()
        adjustments = self.count_adjustment_rows()
        healthy = stats.row_count > 0 and len(budgets) > 0 and len(snapshots) > 0
        return HealthReport(
            healthy=healthy,
            duckdb_version=self.duckdb_version,
            catalog_backend=self.catalog_backend,
            catalog_name=self.catalog_name,
            schema_name=self.schema_name,
            snapshot_count=len(snapshots),
            usage_rows=stats.row_count,
            usage_files=stats.file_count,
            usage_delete_files=stats.delete_file_count,
            quarantined_rows=quarantined,
            adjustment_rows=adjustments,
            budget_rows=len(budgets),
            total_spend_usd=stats.total_cost_usd,
        )

    def commit_usage_and_budget_batch(self, events: list[UsageEvent]) -> int:
        self._con.execute("BEGIN TRANSACTION")
        try:
            self._insert_usage_and_update_budgets(events)
            self._con.execute("COMMIT")
        except Exception:
            self._con.execute("ROLLBACK")
            raise
        return self.current_snapshot_id()

    def record_quarantined_events(self, events: list[QuarantinedEvent]) -> int:
        if not events:
            return self.current_snapshot_id()
        self._con.execute("BEGIN TRANSACTION")
        try:
            self._con.executemany(
                f"INSERT INTO {self._quarantine_fqn} VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (
                        q.event_id,
                        q.team,
                        q.service,
                        q.cost_usd,
                        q.reason_code,
                        q.reason_detail,
                    )
                    for q in events
                ],
            )
            self._con.execute("COMMIT")
        except Exception:
            self._con.execute("ROLLBACK")
            raise
        return self.current_snapshot_id()

    def attempt_atomic_batch_with_validation(self, events: list[UsageEvent]) -> bool:
        self._con.execute("BEGIN TRANSACTION")
        try:
            self._insert_usage_and_update_budgets(events)
            negatives = self._con.execute(
                f"SELECT COUNT(*) FROM {self._usage_fqn} WHERE cost_usd < 0"
            ).fetchone()
            over_cap = self._con.execute(
                f"""
                SELECT COUNT(*)
                FROM {self._budgets_fqn}
                WHERE allocated_spend_usd > budget_cap_usd
                """
            ).fetchone()
            if (negatives and int(negatives[0]) > 0) or (over_cap and int(over_cap[0]) > 0):
                raise LedgerInvariantError(
                    "Rejected billing batch: negative cost or budget cap breach detected."
                )
            self._con.execute("COMMIT")
            return True
        except LedgerInvariantError:
            self._con.execute("ROLLBACK")
            return False

    def _insert_usage_and_update_budgets(self, events: list[UsageEvent]) -> None:
        self._con.executemany(
            f"INSERT INTO {self._usage_fqn} VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    ev.event_id,
                    ev.team,
                    ev.service,
                    ev.region,
                    ev.usage_units,
                    ev.unit_price_usd,
                    ev.cost_usd,
                    ev.billing_cycle,
                )
                for ev in events
            ],
        )
        spend_by_team: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for ev in events:
            spend_by_team[ev.team] += ev.cost_usd
        for team, delta in spend_by_team.items():
            self._con.execute(
                f"""
                UPDATE {self._budgets_fqn}
                SET allocated_spend_usd = allocated_spend_usd + ?
                WHERE team = ?
                """,
                [delta.quantize(QUANT), team],
            )

    def apply_billing_adjustments(
        self,
        reprice_service: str,
        rate_multiplier: Decimal,
        delete_count: int,
        late_events: list[UsageEvent],
    ) -> int:
        self._con.execute(
            f"""
            UPDATE {self._usage_fqn}
            SET unit_price_usd = ROUND(unit_price_usd * ?, 4),
                cost_usd = ROUND(cost_usd * ?, 4)
            WHERE event_id IN (
                SELECT event_id
                FROM {self._usage_fqn}
                WHERE service = ?
                ORDER BY event_id
                LIMIT 6
            )
            """,
            [rate_multiplier, rate_multiplier, reprice_service],
        )
        self._con.execute(
            f"""
            DELETE FROM {self._usage_fqn}
            WHERE event_id IN (
                SELECT event_id
                FROM {self._usage_fqn}
                WHERE service = 'object-storage'
                ORDER BY event_id
                LIMIT ?
            )
            """,
            [delete_count],
        )
        self._con.execute("BEGIN TRANSACTION")
        try:
            self._con.executemany(
                f"INSERT INTO {self._usage_fqn} VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        ev.event_id,
                        ev.team,
                        ev.service,
                        ev.region,
                        ev.usage_units,
                        ev.unit_price_usd,
                        ev.cost_usd,
                        ev.billing_cycle,
                    )
                    for ev in late_events
                ],
            )
            self._con.execute("COMMIT")
        except Exception:
            self._con.execute("ROLLBACK")
            raise
        return self.current_snapshot_id()

    def query_snapshot_summary(self, version: int) -> tuple[int, Decimal]:
        row = self._con.execute(
            f"""
            SELECT COUNT(*), COALESCE(SUM(cost_usd), CAST(0 AS DECIMAL(18, 4)))
            FROM {self._usage_fqn} AT (VERSION => {int(version)})
            """
        ).fetchone()
        if row is None:
            return (0, ZERO)
        return (int(row[0]), _to_dec(row[1]))

    def read_table_changes(
        self,
        start_version: int,
        end_version: int,
    ) -> list[ChangeFeedRow]:
        rows = self._con.execute(
            f"""
            SELECT snapshot_id, change_type, event_id, team, service, cost_usd
            FROM ducklake_table_changes(
                '{self.catalog_name}',
                '{self.schema_name}',
                'usage_events',
                {int(start_version)},
                {int(end_version)}
            )
            ORDER BY snapshot_id, event_id, change_type
            """
        ).fetchall()
        return [
            ChangeFeedRow(
                snapshot_id=int(r[0]),
                change_type=str(r[1]),
                event_id=int(r[2]),
                team=str(r[3]),
                service=str(r[4]),
                cost_usd=_to_dec(r[5]),
            )
            for r in rows
        ]

    def add_and_rename_cost_center_column(self) -> tuple[int, int]:
        self._con.execute(f"ALTER TABLE {self._usage_fqn} ADD COLUMN billing_tag VARCHAR")
        v_add = self.current_snapshot_id()
        self._con.execute(f"ALTER TABLE {self._usage_fqn} RENAME COLUMN billing_tag TO cost_center")
        v_rename = self.current_snapshot_id()
        return (v_add, v_rename)

    def insert_tagged_events(
        self,
        events: list[UsageEvent],
        cost_centers: dict[str, str],
    ) -> int:
        self._con.execute("BEGIN TRANSACTION")
        try:
            self._con.executemany(
                f"INSERT INTO {self._usage_fqn} VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        ev.event_id,
                        ev.team,
                        ev.service,
                        ev.region,
                        ev.usage_units,
                        ev.unit_price_usd,
                        ev.cost_usd,
                        ev.billing_cycle,
                        cost_centers.get(ev.team, "cc-unallocated"),
                    )
                    for ev in events
                ],
            )
            self._con.execute("COMMIT")
        except Exception:
            self._con.execute("ROLLBACK")
            raise
        return self.current_snapshot_id()

    def columns_at_version(self, version: int) -> list[str]:
        rel = self._con.execute(
            f"SELECT * FROM {self._usage_fqn} AT (VERSION => {int(version)}) LIMIT 0"
        )
        return [str(desc[0]) for desc in rel.description] if rel.description else []

    def current_columns(self) -> list[str]:
        rel = self._con.execute(f"SELECT * FROM {self._usage_fqn} LIMIT 0")
        return [str(desc[0]) for desc in rel.description] if rel.description else []

    def count_null_and_tagged_cost_centers(self) -> tuple[int, int]:
        row = self._con.execute(
            f"""
            SELECT
                COUNT(*) FILTER (WHERE cost_center IS NULL),
                COUNT(*) FILTER (WHERE cost_center IS NOT NULL)
            FROM {self._usage_fqn}
            """
        ).fetchone()
        if row is None:
            return (0, 0)
        return (int(row[0]), int(row[1]))

    def configure_partitioning_and_sorting(self) -> None:
        self._con.execute(f"ALTER TABLE {self._usage_fqn} SET PARTITIONED BY (billing_cycle)")
        self._con.execute(f"ALTER TABLE {self._usage_fqn} SET SORTED BY (team, event_id)")

    def append_inlined_micro_batches(
        self,
        batches: list[list[UsageEvent]],
        cost_centers: dict[str, str],
    ) -> tuple[int, int]:
        self._con.execute(f"CALL ducklake_flush_inlined_data('{self.catalog_name}')")
        files_before = self.table_file_stats("usage_events").file_count
        for batch in batches:
            self.insert_tagged_events(batch, cost_centers)
        files_during_inlining = self.table_file_stats("usage_events").file_count
        return (files_before, files_during_inlining)

    def flush_inlined_data(self) -> int:
        rows = self._con.execute(
            f"CALL ducklake_flush_inlined_data('{self.catalog_name}')"
        ).fetchall()
        return sum(int(r[2]) for r in rows) if rows else 0

    def count_partition_directories(self) -> int:
        table_root = self._config.data_path / self.schema_name / "usage_events"
        if not table_root.exists():
            return 0
        return sum(
            1 for p in table_root.iterdir() if p.is_dir() and p.name.startswith("billing_cycle=")
        )

    def run_full_storage_lifecycle(
        self,
        *,
        keep_recent_snapshots: int = 8,
    ) -> LifecycleOutcome:
        self._con.execute(f"CALL ducklake_flush_inlined_data('{self.catalog_name}')")
        before = self.table_file_stats("usage_events")

        rewritten = self._con.execute(
            f"""
            CALL ducklake_rewrite_data_files(
                '{self.catalog_name}',
                'usage_events',
                schema => '{self.schema_name}',
                delete_threshold => {self._config.delete_rewrite_threshold}
            )
            """
        ).fetchall()
        files_rewritten = sum(int(r[2]) for r in rewritten) if rewritten else 0

        self._con.execute(f"CALL ducklake_merge_adjacent_files('{self.catalog_name}')")

        snapshots = self.list_snapshots()
        expirable = [s.snapshot_id for s in snapshots[:-keep_recent_snapshots] if s.snapshot_id > 0]
        snapshots_expired = 0
        if expirable:
            id_list = ", ".join(str(sid) for sid in expirable)
            expired_rows = self._con.execute(
                f"CALL ducklake_expire_snapshots('{self.catalog_name}', versions => [{id_list}])"
            ).fetchall()
            snapshots_expired = len(expired_rows)

        cleaned = self._con.execute(
            f"CALL ducklake_cleanup_old_files('{self.catalog_name}', cleanup_all => true)"
        ).fetchall()

        after = self.table_file_stats("usage_events")
        return LifecycleOutcome(
            files_before=before.file_count,
            delete_files_before=before.delete_file_count,
            files_rewritten=files_rewritten,
            files_after_merge=after.file_count,
            delete_files_after=after.delete_file_count,
            snapshots_expired=snapshots_expired,
            old_files_cleaned=len(cleaned),
            rows_preserved=after.row_count,
            total_cost_usd=after.total_cost_usd,
        )

    def verify_concurrent_snapshot_isolation(
        self,
        new_events: list[UsageEvent],
        cost_centers: dict[str, str],
    ) -> IsolationOutcome:
        self._con.execute(f"CALL ducklake_flush_inlined_data('{self.catalog_name}')")
        pinned_version = self.current_snapshot_id()

        pinned_reader = duckdb.connect()
        fresh_reader = duckdb.connect()
        try:
            pinned_reader.execute("LOAD ducklake;")
            fresh_reader.execute("LOAD ducklake;")
            if self._config.catalog_backend == "sqlite":
                pinned_reader.execute("LOAD sqlite;")
                fresh_reader.execute("LOAD sqlite;")
            else:
                pinned_reader.execute("LOAD postgres;")
                fresh_reader.execute("LOAD postgres;")

            uri = self._config.build_attach_uri()
            pin_opts = self._config.build_attach_options(
                read_only=True,
                snapshot_version=pinned_version,
            )
            pinned_reader.execute(f"ATTACH '{uri}' AS ro_pinned ({pin_opts})")

            ro_fqn = f"ro_pinned.{self.schema_name}.usage_events"
            p_before = pinned_reader.execute(
                f"SELECT COUNT(*), COALESCE(SUM(cost_usd), CAST(0 AS DECIMAL(18, 4))) FROM {ro_fqn}"
            ).fetchone()
            pinned_rows_before = int(p_before[0]) if p_before else 0
            pinned_cost_before = _to_dec(p_before[1]) if p_before else ZERO

            self.insert_tagged_events(new_events, cost_centers)
            self._con.execute(f"CALL ducklake_flush_inlined_data('{self.catalog_name}')")
            writer_rows = self.count_usage_rows()
            writer_cost = self.total_usage_cost()

            p_after = pinned_reader.execute(
                f"SELECT COUNT(*), COALESCE(SUM(cost_usd), CAST(0 AS DECIMAL(18, 4))) FROM {ro_fqn}"
            ).fetchone()
            pinned_rows_after = int(p_after[0]) if p_after else 0
            pinned_cost_after = _to_dec(p_after[1]) if p_after else ZERO

            write_blocked = False
            try:
                pinned_reader.execute(
                    f"INSERT INTO {ro_fqn} VALUES "
                    "(99999, 'platform', 'compute', 'us-east', "
                    "1.0, 1.0, 1.0, 'cycle-06', 'cc-core')"
                )
            except duckdb.Error:
                write_blocked = True

            latest_opts = self._config.build_attach_options(read_only=True)
            fresh_reader.execute(f"ATTACH '{uri}' AS ro_latest ({latest_opts})")
            f_row = fresh_reader.execute(
                f"SELECT COUNT(*), COALESCE(SUM(cost_usd), CAST(0 AS DECIMAL(18, 4))) "
                f"FROM ro_latest.{self.schema_name}.usage_events"
            ).fetchone()
            fresh_rows = int(f_row[0]) if f_row else 0
            fresh_cost = _to_dec(f_row[1]) if f_row else ZERO

            return IsolationOutcome(
                pinned_snapshot=pinned_version,
                pinned_rows_before_write=pinned_rows_before,
                pinned_cost_before_write=pinned_cost_before,
                writer_rows_after_commit=writer_rows,
                writer_cost_after_commit=writer_cost,
                pinned_rows_after_write=pinned_rows_after,
                pinned_cost_after_write=pinned_cost_after,
                fresh_reader_rows=fresh_rows,
                fresh_reader_cost=fresh_cost,
                read_only_write_blocked=write_blocked,
            )
        finally:
            fresh_reader.close()
            pinned_reader.close()

    def verify_idempotent_replay_and_adjustment(
        self,
        replay_events: list[UsageEvent],
        adjustment: BillingAdjustment,
        untagged_events: list[UsageEvent],
    ) -> ReplayAdjustmentOutcome:
        rows_before = self.count_usage_rows()
        cost_before = self.total_usage_cost()
        existing_ids = self.existing_event_ids()

        # 1. Idempotent replay: filter out already-committed event_ids so re-delivery is a no-op
        new_from_replay = [ev for ev in replay_events if ev.event_id not in existing_ids]
        skipped = len(replay_events) - len(new_from_replay)
        if new_from_replay:
            self.insert_tagged_events(new_from_replay, {})

        rows_after_replay = self.count_usage_rows()
        cost_after_replay = self.total_usage_cost()
        replay_drift = (cost_after_replay - cost_before).quantize(QUANT)

        # 2. Append-only late-arriving credit adjustment for a closed cycle (no historical mutation)
        closed_before = self._con.execute(
            f"""
            SELECT COALESCE(SUM(cost_usd), CAST(0 AS DECIMAL(18, 4)))
            FROM {self._usage_fqn}
            WHERE billing_cycle = ?
            """,
            [adjustment.closed_cycle],
        ).fetchone()
        closed_cost_before = _to_dec(closed_before[0]) if closed_before else ZERO

        budget_before_row = self._con.execute(
            f"SELECT allocated_spend_usd FROM {self._budgets_fqn} WHERE team = ?",
            [adjustment.team],
        ).fetchone()
        budget_before = _to_dec(budget_before_row[0]) if budget_before_row else ZERO

        self._con.execute("BEGIN TRANSACTION")
        try:
            self._con.execute(
                f"INSERT INTO {self._adjustments_fqn} VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    adjustment.adjustment_id,
                    adjustment.original_event_id,
                    adjustment.team,
                    adjustment.service,
                    adjustment.adjustment_usd,
                    adjustment.closed_cycle,
                    adjustment.posting_cycle,
                    adjustment.reason,
                ],
            )
            self._con.execute(
                f"""
                UPDATE {self._budgets_fqn}
                SET allocated_spend_usd = allocated_spend_usd + ?
                WHERE team = ?
                """,
                [adjustment.adjustment_usd, adjustment.team],
            )
            self._con.execute("COMMIT")
        except Exception:
            self._con.execute("ROLLBACK")
            raise

        closed_after = self._con.execute(
            f"""
            SELECT COALESCE(SUM(cost_usd), CAST(0 AS DECIMAL(18, 4)))
            FROM {self._usage_fqn}
            WHERE billing_cycle = ?
            """,
            [adjustment.closed_cycle],
        ).fetchone()
        closed_cost_after = _to_dec(closed_after[0]) if closed_after else ZERO
        closed_mutated = 0 if closed_cost_before == closed_cost_after else 1

        budget_after_row = self._con.execute(
            f"SELECT allocated_spend_usd FROM {self._budgets_fqn} WHERE team = ?",
            [adjustment.team],
        ).fetchone()
        budget_after = _to_dec(budget_after_row[0]) if budget_after_row else ZERO
        budget_delta = (budget_after - budget_before).quantize(QUANT)

        # 3. Untagged resource fallback hygiene -> routes to 'cc-unallocated'
        if untagged_events:
            self.insert_tagged_events(untagged_events, {})
        unalloc_row = self._con.execute(
            f"SELECT COUNT(*) FROM {self._usage_fqn} WHERE cost_center = 'cc-unallocated'"
        ).fetchone()
        unallocated_rows = int(unalloc_row[0]) if unalloc_row else 0

        # 4. Exact DECIMAL(18, 4) penny-free arithmetic proof inside DuckLake SQL
        dec_row = self._con.execute(
            "SELECT CAST(0.1000 AS DECIMAL(18, 4)) + CAST(0.2000 AS DECIMAL(18, 4)) "
            "= CAST(0.3000 AS DECIMAL(18, 4))"
        ).fetchone()
        exact_dec_ok = bool(dec_row[0]) if dec_row else False

        return ReplayAdjustmentOutcome(
            replayed_rows_submitted=len(replay_events),
            duplicate_rows_skipped=skipped,
            rows_inserted_on_replay=rows_after_replay - rows_before,
            spend_drift_on_replay_usd=replay_drift,
            closed_cycle_rows_mutated=closed_mutated,
            adjustment_recorded_usd=adjustment.adjustment_usd,
            budget_delta_applied_usd=budget_delta,
            exact_decimal_check_passed=exact_dec_ok,
            unallocated_fallback_rows=unallocated_rows,
        )

    def verify_conflict_retry_orphan_gc_and_pruning(
        self,
        retry_policy: RetryPolicy,
        pruned_cycle: str,
    ) -> ResiliencePruningOutcome:
        # 1. Exercise ExponentialBackoffRetryPolicy across 2 transient OCC conflicts + live flush
        attempts_seen = 0

        def _flaky_commit() -> int:
            nonlocal attempts_seen
            attempts_seen += 1
            if attempts_seen < 3:
                raise TransientCatalogConflictError(
                    "TransactionContext Error: simulated concurrent snapshot conflict"
                )
            self._con.execute(f"CALL ducklake_flush_inlined_data('{self.catalog_name}')")
            return self.current_snapshot_id()

        _, attempts_used = retry_policy.execute(_flaky_commit)

        # 2. Simulate crashed writer leaving an untracked orphan Parquet file
        orphan_dir = (
            self._config.data_path
            / self.schema_name
            / "usage_events"
            / f"billing_cycle={pruned_cycle}"
        )
        orphan_dir.mkdir(parents=True, exist_ok=True)
        orphan_file = orphan_dir / "orphan-crashed-writer.parquet"
        orphan_file.write_bytes(b"PAR1untracked_orphan_parquetPAR1")

        deleted_orphans = self._con.execute(
            f"CALL ducklake_delete_orphaned_files('{self.catalog_name}', cleanup_all => true)"
        ).fetchall()

        # 3. Verify live metadata-level partition pruning via EXPLAIN (ANALYZE, FORMAT JSON)
        full_raw = self._con.execute(
            f"EXPLAIN (ANALYZE, FORMAT JSON) SELECT SUM(cost_usd) FROM {self._usage_fqn}"
        ).fetchone()
        pruned_raw = self._con.execute(
            f"EXPLAIN (ANALYZE, FORMAT JSON) SELECT SUM(cost_usd) FROM {self._usage_fqn} "
            f"WHERE billing_cycle = '{pruned_cycle}'"
        ).fetchone()

        full_files = _extract_total_files_read(json.loads(str(full_raw[1]))) if full_raw else 0
        pruned_files = (
            _extract_total_files_read(json.loads(str(pruned_raw[1]))) if pruned_raw else 0
        )

        return ResiliencePruningOutcome(
            retry_attempts_used=attempts_used,
            retry_recovered=attempts_used == 3,
            orphan_files_deleted=len(deleted_orphans),
            full_scan_files_read=full_files,
            pruned_scan_files_read=pruned_files,
            files_pruned=max(0, full_files - pruned_files),
            pruned_cycle=pruned_cycle,
            rows_preserved=self.count_usage_rows(),
        )

    def table_file_stats(self, table_name: str) -> TableFileStats:
        rows = self._con.execute(
            f"""
            SELECT table_name, file_count, delete_file_count
            FROM ducklake_table_info('{self.catalog_name}')
            WHERE table_name = ?
            """,
            [table_name],
        ).fetchall()
        if not rows:
            msg = f"Table not found in DuckLake catalog: {table_name}"
            raise KeyError(msg)
        _, file_count, delete_file_count = rows[0]
        row_count = (
            self.count_usage_rows()
            if table_name == "usage_events"
            else len(self.get_team_budgets())
        )
        total_cost = self.total_usage_cost() if table_name == "usage_events" else ZERO
        return TableFileStats(
            table_name=str(table_name),
            file_count=int(file_count),
            delete_file_count=int(delete_file_count),
            row_count=row_count,
            total_cost_usd=total_cost,
        )

    def close(self) -> None:
        self._con.close()
