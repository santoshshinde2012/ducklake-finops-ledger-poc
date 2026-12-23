"""Deep scale benchmarks and parity experiments for DuckLake 1.1.

Follows SOLID principles:
- Single Responsibility: each experiment class isolates one production property.
- Open/Closed & DIP: DeepExperimentSuite composes typed experiment results cleanly.
"""

from __future__ import annotations

import json
import shutil
import statistics
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from typing import Protocol

import duckdb

QUANT = Decimal("0.0001")


class ExperimentRunner(Protocol):
    """Protocol for an isolated DuckLake experiment."""

    def run(self) -> object: ...


@dataclass(frozen=True)
class ScaleTierResult:
    """Measured comparison of uncompacted micro-batches vs inlined + compacted ledger."""

    total_rows: int
    batch_count: int
    rows_per_batch: int
    uncompacted_files: int
    uncompacted_bytes: int
    uncompacted_ingest_ms: float
    uncompacted_query_ms: float
    compacted_files: int
    compacted_bytes: int
    compacted_ingest_ms: float
    compacted_flush_merge_ms: float
    compacted_query_ms: float
    file_reduction_pct: float
    query_speedup_x: float
    rows_verified_equal: bool


@dataclass(frozen=True)
class SchemaTimeTravelParityResult:
    """Verified zero-rewrite schema evolution and historical snapshot parity."""

    snapshot_before: int
    snapshot_after_add: int
    snapshot_after_insert: int
    prior_file_count: int
    prior_files_untouched: bool
    historical_row_count: int
    latest_row_count: int
    historical_has_cost_center: bool
    latest_null_cost_center_rows: int
    latest_populated_cost_center_rows: int
    historical_spend_usd: str
    latest_prior_spend_usd: str
    spend_parity_exact: bool


@dataclass(frozen=True)
class IdempotentCreditGuardResult:
    """Verified double-billing guard and idempotent append-only credit adjustments."""

    initial_rows: int
    duplicate_replay_attempted: int
    duplicate_rows_blocked: int
    final_event_rows: int
    credit_adjustment_attempts: int
    credit_rows_committed: int
    gross_spend_usd: str
    total_credits_usd: str
    net_ledger_usd: str
    exact_decimal_parity: bool


@dataclass(frozen=True)
class DeepExperimentReport:
    """Combined machine-readable report for all deep DuckLake experiments."""

    scale_tiers: list[ScaleTierResult]
    schema_parity: SchemaTimeTravelParityResult
    credit_guard: IdempotentCreditGuardResult

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2) + "\n"


def _dir_parquet_stats(root: Path) -> tuple[int, int]:
    if not root.exists():
        return 0, 0
    files = [p for p in root.rglob("*.parquet") if p.is_file()]
    return len(files), sum(p.stat().st_size for p in files)


def _parquet_fingerprints(root: Path) -> dict[str, tuple[int, int]]:
    if not root.exists():
        return {}
    return {
        str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns)
        for p in sorted(root.rglob("*.parquet"))
        if p.is_file()
    }


def _fetch_one(con: duckdb.DuckDBPyConnection, sql: str) -> tuple[object, ...]:
    row = con.execute(sql).fetchone()
    if row is None:
        raise RuntimeError(f"Expected a row from query: {sql}")
    return row


def _median_query_ms(con: duckdb.DuckDBPyConnection, sql: str, runs: int = 7) -> float:
    # Warm-up once
    con.execute(sql).fetchall()
    samples: list[float] = []
    for _ in range(runs):
        t0 = time.perf_counter()
        con.execute(sql).fetchall()
        samples.append((time.perf_counter() - t0) * 1000.0)
    return round(statistics.median(samples), 3)


def _attach_lake(
    meta_path: Path,
    data_path: Path,
    *,
    inlining_limit: int,
) -> duckdb.DuckDBPyConnection:
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    data_path.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL ducklake; LOAD ducklake;")
    con.execute("INSTALL sqlite; LOAD sqlite;")
    con.execute(
        f"ATTACH 'ducklake:sqlite:{meta_path}' AS lake "
        f"(DATA_PATH '{data_path}', DATA_INLINING_ROW_LIMIT {inlining_limit}, "
        "META_JOURNAL_MODE 'WAL')"
    )
    con.execute("CREATE SCHEMA lake.finops")
    con.execute(
        """
        CREATE TABLE lake.finops.usage_events (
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
    return con


def _insert_deterministic_batch(
    con: duckdb.DuckDBPyConnection,
    *,
    start_id: int,
    count: int,
) -> None:
    """Insert a deterministic batch of FinOps billing rows using exact DECIMAL(18,4)."""
    end_id = start_id + count - 1
    con.execute(
        f"""
        INSERT INTO lake.finops.usage_events
        SELECT
            i AS event_id,
            CASE i % 4
                WHEN 0 THEN 'platform'
                WHEN 1 THEN 'data-eng'
                WHEN 2 THEN 'ml-infra'
                ELSE 'product-api'
            END AS team,
            CASE i % 4
                WHEN 0 THEN 'compute'
                WHEN 1 THEN 'gpu-training'
                WHEN 2 THEN 'object-storage'
                ELSE 'managed-sql'
            END AS service,
            CASE i % 3
                WHEN 0 THEN 'us-east'
                WHEN 1 THEN 'eu-west'
                ELSE 'ap-south'
            END AS region,
            CAST(((i % 25) + 1) AS DECIMAL(18, 4)) AS usage_units,
            CASE i % 4
                WHEN 0 THEN DECIMAL '1.2500'
                WHEN 1 THEN DECIMAL '4.8000'
                WHEN 2 THEN DECIMAL '0.3500'
                ELSE DECIMAL '2.1000'
            END AS unit_price_usd,
            CAST(
                CAST(((i % 25) + 1) AS DECIMAL(18, 4)) *
                CASE i % 4
                    WHEN 0 THEN DECIMAL '1.2500'
                    WHEN 1 THEN DECIMAL '4.8000'
                    WHEN 2 THEN DECIMAL '0.3500'
                    ELSE DECIMAL '2.1000'
                END AS DECIMAL(18, 4)
            ) AS cost_usd,
            'cycle-0' || CAST(((i % 3) + 1) AS VARCHAR) AS billing_cycle
        FROM range({start_id}, {end_id + 1}) AS t(i)
        """
    )


class ScaleCompactionBenchmark:
    """Measures uncompacted micro-batches vs inlined + flushed + compacted across scales."""

    def __init__(
        self,
        work_dir: Path,
        scale_tiers: Sequence[int] = (5_000, 25_000, 50_000),
        batch_count: int = 50,
    ) -> None:
        self._work_dir = work_dir
        self._scale_tiers = tuple(scale_tiers)
        self._batch_count = batch_count

    def run(self) -> list[ScaleTierResult]:
        if self._work_dir.exists():
            shutil.rmtree(self._work_dir)
        self._work_dir.mkdir(parents=True, exist_ok=True)
        return [self._run_tier(total_rows) for total_rows in self._scale_tiers]

    def _run_tier(self, total_rows: int) -> ScaleTierResult:
        rows_per_batch = max(1, total_rows // self._batch_count)
        actual_rows = rows_per_batch * self._batch_count
        tier_dir = self._work_dir / f"tier_{actual_rows}"
        agg_sql = (
            "SELECT team, service, COUNT(*) AS cnt, SUM(cost_usd) AS total_cost "
            "FROM lake.finops.usage_events "
            "GROUP BY team, service ORDER BY team, service"
        )

        # 1. Uncompacted micro-batches (inlining OFF)
        uncomp_data = tier_dir / "uncompacted" / "parquet"
        con_u = _attach_lake(
            tier_dir / "uncompacted" / "catalog.sqlite",
            uncomp_data,
            inlining_limit=0,
        )
        try:
            t0 = time.perf_counter()
            for b in range(self._batch_count):
                _insert_deterministic_batch(
                    con_u,
                    start_id=b * rows_per_batch + 1,
                    count=rows_per_batch,
                )
            uncomp_ingest_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            uncomp_files_row = con_u.execute(
                "SELECT file_count FROM ducklake_table_info('lake') "
                "WHERE table_name = 'usage_events'"
            ).fetchone()
            uncomp_files = int(uncomp_files_row[0]) if uncomp_files_row else 0
            _, uncomp_bytes = _dir_parquet_stats(uncomp_data)
            uncomp_query_ms = _median_query_ms(con_u, agg_sql)
            uncomp_res = con_u.execute(agg_sql).fetchall()
        finally:
            con_u.close()

        # 2. Inlined + Flushed + Compacted (inlining limit = rows_per_batch + 100)
        comp_data = tier_dir / "compacted" / "parquet"
        con_c = _attach_lake(
            tier_dir / "compacted" / "catalog.sqlite",
            comp_data,
            inlining_limit=rows_per_batch + 100,
        )
        try:
            t0 = time.perf_counter()
            for b in range(self._batch_count):
                _insert_deterministic_batch(
                    con_c,
                    start_id=b * rows_per_batch + 1,
                    count=rows_per_batch,
                )
            comp_ingest_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            t1 = time.perf_counter()
            con_c.execute("CALL ducklake_flush_inlined_data('lake')")
            con_c.execute("CALL ducklake_merge_adjacent_files('lake')")
            comp_flush_merge_ms = round((time.perf_counter() - t1) * 1000.0, 2)

            comp_files_row = con_c.execute(
                "SELECT file_count FROM ducklake_table_info('lake') "
                "WHERE table_name = 'usage_events'"
            ).fetchone()
            comp_files = int(comp_files_row[0]) if comp_files_row else 0
            _, comp_bytes = _dir_parquet_stats(comp_data)
            comp_query_ms = _median_query_ms(con_c, agg_sql)
            comp_res = con_c.execute(agg_sql).fetchall()
        finally:
            con_c.close()

        file_reduction_pct = (
            round(((uncomp_files - comp_files) / uncomp_files) * 100.0, 1)
            if uncomp_files > 0
            else 0.0
        )
        query_speedup_x = round(uncomp_query_ms / comp_query_ms, 2) if comp_query_ms > 0 else 1.0
        return ScaleTierResult(
            total_rows=actual_rows,
            batch_count=self._batch_count,
            rows_per_batch=rows_per_batch,
            uncompacted_files=uncomp_files,
            uncompacted_bytes=uncomp_bytes,
            uncompacted_ingest_ms=uncomp_ingest_ms,
            uncompacted_query_ms=uncomp_query_ms,
            compacted_files=comp_files,
            compacted_bytes=comp_bytes,
            compacted_ingest_ms=comp_ingest_ms,
            compacted_flush_merge_ms=comp_flush_merge_ms,
            compacted_query_ms=comp_query_ms,
            file_reduction_pct=file_reduction_pct,
            query_speedup_x=query_speedup_x,
            rows_verified_equal=(uncomp_res == comp_res),
        )


class SchemaTimeTravelParityExperiment:
    """Verifies nullable column addition without Parquet rewrite and snapshot time-travel parity."""

    def __init__(self, work_dir: Path, initial_rows: int = 1_000, new_rows: int = 250) -> None:
        self._work_dir = work_dir
        self._initial_rows = initial_rows
        self._new_rows = new_rows

    def run(self) -> SchemaTimeTravelParityResult:
        if self._work_dir.exists():
            shutil.rmtree(self._work_dir)
        data_dir = self._work_dir / "parquet"
        con = _attach_lake(
            self._work_dir / "catalog.sqlite",
            data_dir,
            inlining_limit=0,
        )
        try:
            _insert_deterministic_batch(con, start_id=1, count=self._initial_rows)
            v_before = int(
                str(_fetch_one(con, "SELECT MAX(snapshot_id) FROM ducklake_snapshots('lake')")[0])
            )
            prior_fp = _parquet_fingerprints(data_dir)
            hist_spend_before = Decimal(
                str(_fetch_one(con, "SELECT SUM(cost_usd) FROM lake.finops.usage_events")[0])
            ).quantize(QUANT)

            # Metadata-only schema evolution: add nullable cost_center
            con.execute("ALTER TABLE lake.finops.usage_events ADD COLUMN cost_center VARCHAR")
            v_after_add = int(
                str(_fetch_one(con, "SELECT MAX(snapshot_id) FROM ducklake_snapshots('lake')")[0])
            )

            # Insert post-evolution rows with cost_center populated
            start_new = self._initial_rows + 1
            end_new = self._initial_rows + self._new_rows
            con.execute(
                f"""
                INSERT INTO lake.finops.usage_events
                SELECT
                    i AS event_id,
                    'ml-infra' AS team,
                    'gpu-training' AS service,
                    'us-east' AS region,
                    DECIMAL '2.0000' AS usage_units,
                    DECIMAL '4.8000' AS unit_price_usd,
                    DECIMAL '9.6000' AS cost_usd,
                    'cycle-04' AS billing_cycle,
                    'cc-ai' AS cost_center
                FROM range({start_new}, {end_new + 1}) AS t(i)
                """
            )
            v_after_insert = int(
                str(_fetch_one(con, "SELECT MAX(snapshot_id) FROM ducklake_snapshots('lake')")[0])
            )

            after_fp = _parquet_fingerprints(data_dir)
            prior_files_untouched = all(after_fp.get(rel) == sig for rel, sig in prior_fp.items())

            # Query historical snapshot via time travel
            hist_desc = con.execute(
                f"SELECT * FROM lake.finops.usage_events AT (VERSION => {v_before}) LIMIT 0"
            ).description
            hist_cols = [d[0] for d in hist_desc]
            hist_count_raw, hist_spend_tt = _fetch_one(
                con,
                "SELECT COUNT(*), SUM(cost_usd) FROM lake.finops.usage_events "
                f"AT (VERSION => {v_before})",
            )
            hist_spend_tt_dec = Decimal(str(hist_spend_tt)).quantize(QUANT)

            # Query latest snapshot
            latest_count = int(
                str(_fetch_one(con, "SELECT COUNT(*) FROM lake.finops.usage_events")[0])
            )
            null_cc = int(
                str(
                    _fetch_one(
                        con,
                        "SELECT COUNT(*) FROM lake.finops.usage_events WHERE cost_center IS NULL",
                    )[0]
                )
            )
            pop_cc = int(
                str(
                    _fetch_one(
                        con,
                        "SELECT COUNT(*) FROM lake.finops.usage_events "
                        "WHERE cost_center IS NOT NULL",
                    )[0]
                )
            )
            latest_prior_spend = Decimal(
                str(
                    _fetch_one(
                        con,
                        "SELECT SUM(cost_usd) FROM lake.finops.usage_events "
                        f"WHERE event_id <= {self._initial_rows}",
                    )[0]
                )
            ).quantize(QUANT)

            return SchemaTimeTravelParityResult(
                snapshot_before=v_before,
                snapshot_after_add=v_after_add,
                snapshot_after_insert=v_after_insert,
                prior_file_count=len(prior_fp),
                prior_files_untouched=prior_files_untouched,
                historical_row_count=int(str(hist_count_raw)),
                latest_row_count=latest_count,
                historical_has_cost_center=("cost_center" in hist_cols),
                latest_null_cost_center_rows=null_cc,
                latest_populated_cost_center_rows=pop_cc,
                historical_spend_usd=str(hist_spend_tt_dec),
                latest_prior_spend_usd=str(latest_prior_spend),
                spend_parity_exact=(hist_spend_before == hist_spend_tt_dec == latest_prior_spend),
            )
        finally:
            con.close()


class IdempotentCreditGuardExperiment:
    """Proves double-billing prevention on event replay and idempotent credit notes."""

    def __init__(self, work_dir: Path, initial_rows: int = 500, replay_rows: int = 100) -> None:
        self._work_dir = work_dir
        self._initial_rows = initial_rows
        self._replay_rows = replay_rows

    def run(self) -> IdempotentCreditGuardResult:
        if self._work_dir.exists():
            shutil.rmtree(self._work_dir)
        con = _attach_lake(
            self._work_dir / "catalog.sqlite",
            self._work_dir / "parquet",
            inlining_limit=100,
        )
        try:
            con.execute(
                """
                CREATE TABLE lake.finops.billing_adjustments (
                    adjustment_id INTEGER,
                    original_event_id INTEGER,
                    team VARCHAR,
                    amount_usd DECIMAL(18, 4),
                    reason VARCHAR
                )
                """
            )
            _insert_deterministic_batch(con, start_id=1, count=self._initial_rows)

            # Attempt duplicate replay of event_ids 1..replay_rows guarded by anti-join
            con.execute(
                f"""
                INSERT INTO lake.finops.usage_events
                SELECT s.*
                FROM (
                    SELECT
                        i AS event_id,
                        'platform' AS team,
                        'compute' AS service,
                        'us-east' AS region,
                        DECIMAL '1.0000' AS usage_units,
                        DECIMAL '1.2500' AS unit_price_usd,
                        DECIMAL '1.2500' AS cost_usd,
                        'cycle-01' AS billing_cycle
                    FROM range(1, {self._replay_rows + 1}) AS t(i)
                ) AS s
                LEFT JOIN lake.finops.usage_events AS existing
                    ON s.event_id = existing.event_id
                WHERE existing.event_id IS NULL
                """
            )
            final_event_rows = int(
                str(_fetch_one(con, "SELECT COUNT(*) FROM lake.finops.usage_events")[0])
            )
            duplicate_rows_blocked = self._replay_rows - (final_event_rows - self._initial_rows)

            # Apply the same credit note twice (adjustment_id = 9001) with idempotent guard
            credit_amount = Decimal("-125.5000")
            for _ in range(2):
                con.execute(
                    """
                    INSERT INTO lake.finops.billing_adjustments
                    SELECT s.*
                    FROM (
                        SELECT
                            9001 AS adjustment_id,
                            1 AS original_event_id,
                            'platform' AS team,
                            DECIMAL '-125.5000' AS amount_usd,
                            'duplicate-spot-billing-credit' AS reason
                    ) AS s
                    LEFT JOIN lake.finops.billing_adjustments AS existing
                        ON s.adjustment_id = existing.adjustment_id
                    WHERE existing.adjustment_id IS NULL
                    """
                )

            credit_rows_committed = int(
                str(_fetch_one(con, "SELECT COUNT(*) FROM lake.finops.billing_adjustments")[0])
            )
            gross_spend = Decimal(
                str(_fetch_one(con, "SELECT SUM(cost_usd) FROM lake.finops.usage_events")[0])
            ).quantize(QUANT)
            total_credits = Decimal(
                str(
                    _fetch_one(
                        con,
                        "SELECT COALESCE(SUM(amount_usd), 0) FROM lake.finops.billing_adjustments",
                    )[0]
                )
            ).quantize(QUANT)
            net_ledger = (gross_spend + total_credits).quantize(QUANT)

            return IdempotentCreditGuardResult(
                initial_rows=self._initial_rows,
                duplicate_replay_attempted=self._replay_rows,
                duplicate_rows_blocked=duplicate_rows_blocked,
                final_event_rows=final_event_rows,
                credit_adjustment_attempts=2,
                credit_rows_committed=credit_rows_committed,
                gross_spend_usd=str(gross_spend),
                total_credits_usd=str(total_credits),
                net_ledger_usd=str(net_ledger),
                exact_decimal_parity=(
                    final_event_rows == self._initial_rows
                    and credit_rows_committed == 1
                    and total_credits == credit_amount
                    and net_ledger == (gross_spend + credit_amount).quantize(QUANT)
                ),
            )
        finally:
            con.close()


class DeepExperimentSuite:
    """Orchestrates all three deep DuckLake experiments and writes a JSON report."""

    def __init__(
        self,
        work_dir: Path,
        scale_tiers: Sequence[int] = (5_000, 25_000, 50_000),
        batch_count: int = 50,
    ) -> None:
        self._work_dir = work_dir
        self._scale = ScaleCompactionBenchmark(
            work_dir=work_dir / "scale_compaction",
            scale_tiers=scale_tiers,
            batch_count=batch_count,
        )
        self._schema = SchemaTimeTravelParityExperiment(
            work_dir=work_dir / "schema_parity",
        )
        self._credit = IdempotentCreditGuardExperiment(
            work_dir=work_dir / "credit_guard",
        )

    def run_all(self, json_out: Path | None = None) -> DeepExperimentReport:
        report = DeepExperimentReport(
            scale_tiers=self._scale.run(),
            schema_parity=self._schema.run(),
            credit_guard=self._credit.run(),
        )
        if json_out is not None:
            json_out.parent.mkdir(parents=True, exist_ok=True)
            json_out.write_text(report.to_json(), encoding="utf-8")
        return report
