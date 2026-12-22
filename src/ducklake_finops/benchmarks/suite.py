from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import duckdb

from ducklake_finops.catalog.ducklake_store import _extract_total_files_read
from ducklake_finops.data.generator import SyntheticFinOpsGenerator
from ducklake_finops.domain.models import (
    BenchmarkSuiteReport,
    CatalogLatencyBenchmark,
    CompactionBenchmark,
    InliningBenchmark,
    PruningBenchmark,
    UsageEvent,
)


def _bulk_insert_events(
    con: duckdb.DuckDBPyConnection,
    events: list[UsageEvent],
) -> None:
    if not events:
        return
    placeholders = ", ".join("(?, ?, ?, ?, ?, ?, ?, ?)" for _ in events)
    params: list[object] = []
    for ev in events:
        params.extend(
            [
                ev.event_id,
                ev.team,
                ev.service,
                ev.region,
                ev.usage_units,
                ev.unit_price_usd,
                ev.cost_usd,
                ev.billing_cycle,
            ]
        )
    con.execute(f"INSERT INTO lake.finops.usage_events VALUES {placeholders}", params)


def _dir_parquet_bytes(root: Path) -> int:
    if not root.exists():
        return 0
    return sum(p.stat().st_size for p in root.rglob("*.parquet") if p.is_file())


def _connect_sqlite_lake(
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


def _median_query_ms(con: duckdb.DuckDBPyConnection, sql: str, repeats: int = 7) -> float:
    samples: list[float] = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        con.execute(sql).fetchall()
        samples.append((time.perf_counter() - t0) * 1000.0)
    samples.sort()
    return round(samples[len(samples) // 2], 3)


def _scan_files_read(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    row = con.execute(f"EXPLAIN (ANALYZE, FORMAT JSON) {sql}").fetchone()
    if row is None:
        return 0
    return _extract_total_files_read(json.loads(str(row[1])))


class DuckLakeBenchmarkSuite:
    """Repeatable empirical benchmark suite measuring DuckLake 1.1 I/O and latency."""

    def __init__(
        self,
        work_dir: Path,
        generator: SyntheticFinOpsGenerator | None = None,
        *,
        micro_batches: int = 50,
        rows_per_batch: int = 5,
    ) -> None:
        self._work_dir = work_dir
        self._generator = generator or SyntheticFinOpsGenerator()
        self._micro_batches = micro_batches
        self._rows_per_batch = rows_per_batch

    def run_all(self) -> BenchmarkSuiteReport:
        if self._work_dir.exists():
            shutil.rmtree(self._work_dir)
        self._work_dir.mkdir(parents=True, exist_ok=True)

        inlining, compaction, catalog_lat = self._run_inlining_compaction_and_catalog()
        pruning = self._run_partition_pruning()

        return BenchmarkSuiteReport(
            duckdb_version=str(duckdb.__version__),
            catalog_backend="sqlite",
            inlining=inlining,
            compaction=compaction,
            pruning=pruning,
            catalog_latency=catalog_lat,
        )

    def _run_inlining_compaction_and_catalog(
        self,
    ) -> tuple[InliningBenchmark, CompactionBenchmark, CatalogLatencyBenchmark]:
        batches = [
            self._generator.generate_batch_events(
                start_id=1 + (idx * self._rows_per_batch),
                count=self._rows_per_batch,
                service="compute" if idx % 2 == 0 else "gpu-training",
                billing_cycle=f"cycle-{(idx % 6) + 1:02d}",
            )
            for idx in range(self._micro_batches)
        ]
        total_rows = self._micro_batches * self._rows_per_batch

        # 1A. Data Inlining ON (DATA_INLINING_ROW_LIMIT = 100)
        on_data = self._work_dir / "inlining_on" / "parquet"
        con_on = _connect_sqlite_lake(
            self._work_dir / "inlining_on" / "catalog.sqlite",
            on_data,
            inlining_limit=100,
        )
        try:
            t0 = time.perf_counter()
            for batch in batches:
                _bulk_insert_events(con_on, batch)
            inlining_on_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            row_on = con_on.execute(
                "SELECT file_count FROM ducklake_table_info('lake') "
                "WHERE table_name = 'usage_events'"
            ).fetchone()
            files_on = int(row_on[0]) if row_on else 0
            bytes_on = _dir_parquet_bytes(on_data)
        finally:
            con_on.close()

        # 1B. Data Inlining OFF (DATA_INLINING_ROW_LIMIT = 0) -> also drives compaction & catalog
        off_data = self._work_dir / "inlining_off" / "parquet"
        con_off = _connect_sqlite_lake(
            self._work_dir / "inlining_off" / "catalog.sqlite",
            off_data,
            inlining_limit=0,
        )
        try:
            t0 = time.perf_counter()
            for batch in batches:
                _bulk_insert_events(con_off, batch)
            inlining_off_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            row_off = con_off.execute(
                "SELECT file_count FROM ducklake_table_info('lake') "
                "WHERE table_name = 'usage_events'"
            ).fetchone()
            files_off = int(row_off[0]) if row_off else 0
            bytes_off = _dir_parquet_bytes(off_data)

            # 2. Compaction benchmark: query latency & files read before vs after merge
            agg_sql = (
                "SELECT team, SUM(cost_usd) "
                "FROM lake.finops.usage_events "
                "GROUP BY team ORDER BY team"
            )
            files_read_before = _scan_files_read(con_off, agg_sql)
            uncompacted_ms = _median_query_ms(con_off, agg_sql)

            con_off.execute("CALL ducklake_merge_adjacent_files('lake')")
            row_after = con_off.execute(
                "SELECT file_count FROM ducklake_table_info('lake') "
                "WHERE table_name = 'usage_events'"
            ).fetchone()
            files_after = int(row_after[0]) if row_after else 0
            files_read_after = _scan_files_read(con_off, agg_sql)
            compacted_ms = _median_query_ms(con_off, agg_sql)

            # 4. SQL Catalog metadata lookup latency across 50+ snapshots
            snap_count_row = con_off.execute(
                "SELECT COUNT(*) FROM ducklake_snapshots('lake')"
            ).fetchone()
            snapshot_count = int(snap_count_row[0]) if snap_count_row else 0
            snapshots_ms = _median_query_ms(con_off, "SELECT * FROM ducklake_snapshots('lake')")
            table_info_ms = _median_query_ms(con_off, "SELECT * FROM ducklake_table_info('lake')")
        finally:
            con_off.close()

        return (
            InliningBenchmark(
                micro_batches=self._micro_batches,
                total_rows=total_rows,
                inlining_on_ms=inlining_on_ms,
                inlining_off_ms=inlining_off_ms,
                files_inlining_on=files_on,
                files_inlining_off=files_off,
                parquet_bytes_on=bytes_on,
                parquet_bytes_off=bytes_off,
            ),
            CompactionBenchmark(
                files_before=files_off,
                files_after=files_after,
                files_read_before=files_read_before,
                files_read_after=files_read_after,
                uncompacted_query_ms=uncompacted_ms,
                compacted_query_ms=compacted_ms,
            ),
            CatalogLatencyBenchmark(
                snapshot_count=snapshot_count,
                snapshots_query_ms=snapshots_ms,
                table_info_query_ms=table_info_ms,
            ),
        )

    def _run_partition_pruning(self) -> PruningBenchmark:
        cycles = ("cycle-01", "cycle-02", "cycle-03", "cycle-04", "cycle-05", "cycle-06")
        pruned_cycle = "cycle-03"
        con = _connect_sqlite_lake(
            self._work_dir / "pruning" / "catalog.sqlite",
            self._work_dir / "pruning" / "parquet",
            inlining_limit=0,
        )
        try:
            con.execute("ALTER TABLE lake.finops.usage_events SET PARTITIONED BY (billing_cycle)")
            con.execute("ALTER TABLE lake.finops.usage_events SET SORTED BY (team, event_id)")
            for idx, cycle in enumerate(cycles):
                batch = self._generator.generate_batch_events(
                    start_id=1 + (idx * 50),
                    count=50,
                    service="gpu-training" if idx % 2 == 0 else "managed-sql",
                    billing_cycle=cycle,
                )
                _bulk_insert_events(con, batch)

            full_sql = "SELECT SUM(cost_usd) FROM lake.finops.usage_events"
            pruned_sql = (
                f"SELECT SUM(cost_usd) FROM lake.finops.usage_events "
                f"WHERE billing_cycle = '{pruned_cycle}'"
            )
            full_files = _scan_files_read(con, full_sql)
            pruned_files = _scan_files_read(con, pruned_sql)
            full_ms = _median_query_ms(con, full_sql)
            pruned_ms = _median_query_ms(con, pruned_sql)

            return PruningBenchmark(
                partition_count=len(cycles),
                pruned_cycle=pruned_cycle,
                full_scan_files_read=full_files,
                pruned_scan_files_read=pruned_files,
                full_scan_ms=full_ms,
                pruned_scan_ms=pruned_ms,
            )
        finally:
            con.close()
