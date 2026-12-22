# Live Empirical Benchmarks — DuckLake 1.1 on DuckDB 2.0.1

All measurements below are generated directly by `make benchmark` (`ducklake-finops benchmark`) running live against **DuckDB 2.0.1** and **DuckLake 1.1** over a local **SQLite WAL** catalog (`META_JOURNAL_MODE 'WAL'`) with `DECIMAL(18, 4)` financial columns.

![DuckLake 1.1 Live Empirical Benchmark Suite](images/06-benchmarks.png)

---

## 1. Micro-Batch Ingestion: Data Inlining ON vs. OFF

Workload: **50 sequential FinOps micro-batches** (5 rows per batch, **250 rows total**).

| Mode | Wall Time (ms) | Parquet Files Created | Parquet Storage (bytes) | Engineering Takeaway |
| --- | ---: | ---: | ---: | --- |
| **Inlining ON** (`DATA_INLINING_ROW_LIMIT 100`) | **606.36** | **0** | **0** | Absorbs all 50 micro-batches in SQL with zero tiny-file explosion until explicit flush |
| **Inlining OFF** (`DATA_INLINING_ROW_LIMIT 0`) | **597.46** | **50** | **84,249** | Writes 50 tiny Parquet files (1.6 KB each), creating immediate small-file overhead |

---

## 2. Query Latency & Scan I/O: Uncompacted vs. Compacted Parquet

Workload: `SELECT team, SUM(cost_usd) FROM lake.finops.usage_events GROUP BY team ORDER BY team` (median of 7 executions, scan file count extracted from DuckDB `EXPLAIN (ANALYZE, FORMAT JSON)` `DUCKLAKE_SCAN`).

| Storage State | Table Parquet Files | `DUCKLAKE_SCAN` Files Read | Median Query (ms) | Improvement |
| --- | ---: | ---: | ---: | --- |
| **Before Compaction** | 50 | 50 | 8.087 | Baseline |
| **After `ducklake_merge_adjacent_files`** | **1** | **1** | **5.943** | **98.0% fewer files opened**, **26.5% lower median latency** |

---

## 3. Metadata Partition Pruning (`PARTITIONED BY (billing_cycle)`)

Workload: 6 Hive-style `billing_cycle` partitions (50 rows / 1 Parquet file per partition = 300 rows total), comparing an unfiltered aggregation against `WHERE billing_cycle = 'cycle-03'`.

| Query Pattern | `DUCKLAKE_SCAN` Files Read | Median Query (ms) | I/O Reduction |
| --- | ---: | ---: | --- |
| **Unfiltered Full Aggregation** | 6 | 5.482 | Baseline |
| **Filtered (`billing_cycle = 'cycle-03'`)** | **1** | **6.631** | **83.3% fewer Parquet files read** (5 of 6 partitions skipped) |

*Note on local vs. cloud latency:* On local SSD with 50 rows per file, DuckDB's SQL optimizer overhead dominates single-digit millisecond wall times. In production over S3 / GCS / MinIO, skipping 5 of 6 Parquet partitions directly eliminates 83% of object-storage GET requests and network transfer.

---

## 4. SQL Catalog Metadata Lookup Latency (54 Snapshots)

Workload: Median latency across 7 executions against the live SQLite WAL catalog after 54 accumulated snapshots.

| Catalog Metadata Query | Median Latency (ms) |
| --- | ---: |
| `SELECT * FROM ducklake_snapshots('lake')` | **4.865** |
| `SELECT * FROM ducklake_table_info('lake')` | **7.070** |

---

## Reproducing Locally

```bash
make benchmark
```

This runs all four benchmarks fresh, prints the live summary tables, writes `.artifacts/benchmarks.json`, and updates `docs/images/06-benchmarks.png`.
