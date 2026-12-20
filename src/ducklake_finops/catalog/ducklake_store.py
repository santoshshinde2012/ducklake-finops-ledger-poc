from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import duckdb

from ducklake_finops.domain.models import (
    ChangeFeedRow,
    SnapshotRecord,
    TableFileStats,
    TeamBudget,
    UsageEvent,
)


class LedgerInvariantError(ValueError):
    """Raised when a multi-table billing batch violates ledger invariants."""


class DuckLakeStore:
    """DuckDB + DuckLake 1.1 implementation of the lakehouse protocols."""

    def __init__(
        self,
        metadata_path: Path,
        data_path: Path,
        catalog_name: str = "lake",
        schema_name: str = "finops",
    ) -> None:
        self._metadata_path = metadata_path
        self._data_path = data_path
        self._catalog_name = catalog_name
        self._schema_name = schema_name
        self._metadata_path.parent.mkdir(parents=True, exist_ok=True)
        self._data_path.mkdir(parents=True, exist_ok=True)

        self._con = duckdb.connect()
        self._con.execute("INSTALL ducklake; LOAD ducklake;")
        self._con.execute(
            f"ATTACH 'ducklake:{self._metadata_path}' AS {self._catalog_name} "
            f"(DATA_PATH '{self._data_path}', DATA_INLINING_ROW_LIMIT 0)"
        )

    @property
    def duckdb_version(self) -> str:
        return duckdb.__version__

    @property
    def catalog_name(self) -> str:
        return self._catalog_name

    @property
    def schema_name(self) -> str:
        return self._schema_name

    @property
    def _usage_fqn(self) -> str:
        return f"{self._catalog_name}.{self._schema_name}.usage_events"

    @property
    def _budgets_fqn(self) -> str:
        return f"{self._catalog_name}.{self._schema_name}.team_budgets"

    def initialize(
        self,
        budgets: list[TeamBudget],
        events: list[UsageEvent],
    ) -> int:
        self._con.execute(f"CREATE SCHEMA IF NOT EXISTS {self._catalog_name}.{self._schema_name}")
        self._con.execute(
            f"""
            CREATE TABLE {self._usage_fqn} (
                event_id INTEGER,
                team VARCHAR,
                service VARCHAR,
                region VARCHAR,
                usage_units DOUBLE,
                unit_price_usd DOUBLE,
                cost_usd DOUBLE,
                billing_cycle VARCHAR
            )
            """
        )
        self._con.execute(
            f"""
            CREATE TABLE {self._budgets_fqn} (
                team VARCHAR,
                budget_cap_usd DOUBLE,
                allocated_spend_usd DOUBLE,
                owner_tier VARCHAR
            )
            """
        )

        spend_by_team: dict[str, float] = defaultdict(float)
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
                        round(b.allocated_spend_usd + spend_by_team[b.team], 2),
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
        return self.current_snapshot_id()

    def current_snapshot_id(self) -> int:
        row = self._con.execute(
            f"SELECT COALESCE(MAX(snapshot_id), 0) FROM ducklake_snapshots('{self._catalog_name}')"
        ).fetchone()
        return int(row[0]) if row is not None else 0

    def list_snapshots(self) -> list[SnapshotRecord]:
        rows = self._con.execute(
            f"""
            SELECT snapshot_id, schema_version
            FROM ducklake_snapshots('{self._catalog_name}')
            ORDER BY snapshot_id
            """
        ).fetchall()
        return [SnapshotRecord(snapshot_id=int(r[0]), schema_version=int(r[1])) for r in rows]

    def count_usage_rows(self) -> int:
        row = self._con.execute(f"SELECT COUNT(*) FROM {self._usage_fqn}").fetchone()
        return int(row[0]) if row is not None else 0

    def total_usage_cost(self) -> float:
        row = self._con.execute(
            f"SELECT ROUND(COALESCE(SUM(cost_usd), 0.0), 2) FROM {self._usage_fqn}"
        ).fetchone()
        return float(row[0]) if row is not None else 0.0

    def get_team_budgets(self) -> list[TeamBudget]:
        rows = self._con.execute(
            f"""
            SELECT team, budget_cap_usd, ROUND(allocated_spend_usd, 2), owner_tier
            FROM {self._budgets_fqn}
            ORDER BY team
            """
        ).fetchall()
        return [
            TeamBudget(
                team=str(r[0]),
                budget_cap_usd=float(r[1]),
                allocated_spend_usd=float(r[2]),
                owner_tier=str(r[3]),
            )
            for r in rows
        ]

    def commit_usage_and_budget_batch(self, events: list[UsageEvent]) -> int:
        self._con.execute("BEGIN TRANSACTION")
        try:
            self._insert_usage_and_update_budgets(events)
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
            if (negatives and negatives[0] > 0) or (over_cap and over_cap[0] > 0):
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
        spend_by_team: dict[str, float] = defaultdict(float)
        for ev in events:
            spend_by_team[ev.team] += ev.cost_usd
        for team, delta in spend_by_team.items():
            self._con.execute(
                f"""
                UPDATE {self._budgets_fqn}
                SET allocated_spend_usd = ROUND(allocated_spend_usd + ?, 2)
                WHERE team = ?
                """,
                [round(delta, 2), team],
            )

    def apply_billing_adjustments(
        self,
        reprice_service: str,
        rate_multiplier: float,
        delete_count: int,
        late_events: list[UsageEvent],
    ) -> int:
        self._con.execute(
            f"""
            UPDATE {self._usage_fqn}
            SET unit_price_usd = ROUND(unit_price_usd * ?, 2),
                cost_usd = ROUND(cost_usd * ?, 2)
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

    def query_snapshot_summary(self, version: int) -> tuple[int, float]:
        row = self._con.execute(
            f"""
            SELECT COUNT(*), ROUND(COALESCE(SUM(cost_usd), 0.0), 2)
            FROM {self._usage_fqn} AT (VERSION => {int(version)})
            """
        ).fetchone()
        if row is None:
            return (0, 0.0)
        return (int(row[0]), float(row[1]))

    def read_table_changes(
        self,
        start_version: int,
        end_version: int,
    ) -> list[ChangeFeedRow]:
        rows = self._con.execute(
            f"""
            SELECT snapshot_id, change_type, event_id, team, service, ROUND(cost_usd, 2)
            FROM ducklake_table_changes(
                '{self._catalog_name}',
                '{self._schema_name}',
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
                cost_usd=float(r[5]),
            )
            for r in rows
        ]

    def add_cost_center_column(self) -> int:
        self._con.execute(f"ALTER TABLE {self._usage_fqn} ADD COLUMN cost_center VARCHAR")
        return self.current_snapshot_id()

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
                        cost_centers.get(ev.team, "cc-unassigned"),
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
        return [desc[0] for desc in rel.description] if rel.description else []

    def current_columns(self) -> list[str]:
        rel = self._con.execute(f"SELECT * FROM {self._usage_fqn} LIMIT 0")
        return [desc[0] for desc in rel.description] if rel.description else []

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

    def append_micro_batches(
        self,
        batches: list[list[UsageEvent]],
        cost_centers: dict[str, str],
    ) -> int:
        for batch in batches:
            self.insert_tagged_events(batch, cost_centers)
        return self.current_snapshot_id()

    def table_file_stats(self, table_name: str) -> TableFileStats:
        rows = self._con.execute(
            f"""
            SELECT table_name, file_count, delete_file_count
            FROM ducklake_table_info('{self._catalog_name}')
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
        total_cost = self.total_usage_cost() if table_name == "usage_events" else 0.0
        return TableFileStats(
            table_name=str(table_name),
            file_count=int(file_count),
            delete_file_count=int(delete_file_count),
            row_count=row_count,
            total_cost_usd=total_cost,
        )

    def merge_adjacent_files(self) -> None:
        self._con.execute(f"CALL ducklake_merge_adjacent_files('{self._catalog_name}')")

    def close(self) -> None:
        self._con.close()
