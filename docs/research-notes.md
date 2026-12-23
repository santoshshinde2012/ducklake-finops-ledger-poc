# Open-Source Lakehouse Research & Architectural Comparison

This document captures the technical research behind choosing **DuckLake 1.1** for the FinOps Billing Ledger proof of concept, compares DuckLake honestly against **Apache Iceberg (v3)** and **Delta Lake (4.0)**, details the current engine interoperability landscape, and evaluates DuckLake's supported SQL metadata catalog backends.

---

## 1. Candidate Shortlist Evaluated

| Project | Core Problem Solved | Architectural Model | Local Setup Friction | Decision |
| --- | --- | --- | --- | --- |
| **DuckLake 1.1** (`duckdb/ducklake`) | Eliminates scattered JSON/Avro manifest files while keeping open Parquet storage | Metadata in a standard SQL RDBMS (SQLite WAL locally, PostgreSQL in production) + open Parquet files | **Lowest** — single Python package (`duckdb`), zero JVM, zero Docker, zero API keys | **Selected (#1)** — cleanest end-to-end proof of SQL-backed multi-table ACID, time travel, CDF, data inlining, lifecycle GC, and concurrent snapshot isolation |
| **Lance / LanceDB** (`lance-format/lance`, `lancedb/lancedb`) | Unifies columnar analytics, random access, vector search, and full-text search for multimodal AI | Custom columnar format with native vector/FTS indexes and table versioning | **Low–Medium** — local Python install, but realistic neural embeddings require model weights or API keys | Strong runner-up for multimodal AI retrieval; deferred to keep this POC 100% deterministic with zero model downloads |
| **dlt** (`dlt-hub/dlt`) | Simplifies incremental Python ingestion with automatic schema inference and contracts | Python extraction/normalization layer writing to warehouses or lakehouses | **Low** — pure Python | Strong ingestion layer, but focuses on ETL plumbing rather than core lakehouse storage internals |
| **Apache XTable** (`apache/incubator-xtable`) | Translates table metadata between Iceberg, Delta Lake, and Hudi without copying Parquet data | JVM metadata translator over commit logs | **Medium–High** — requires JVM/Spark tooling | High value in multi-format enterprise estates, but heavier local footprint |

---

## 2. DuckLake 1.1 vs. Apache Iceberg (v3) vs. Delta Lake (4.0)

| Dimension | DuckLake 1.1 | Apache Iceberg (v3) | Delta Lake (4.0) |
| --- | --- | --- | --- |
| **Metadata Storage** | Standard SQL database (PostgreSQL, SQLite WAL, or DuckDB file) | Immutable `metadata.json` → manifest list → Avro manifest tree in object storage | Ordered JSON commit log (`_delta_log`) + Parquet checkpoints in object storage |
| **Multi-Table ACID Transactions** | **Native** — standard SQL `BEGIN TRANSACTION ... COMMIT` across multiple tables in one catalog snapshot | Supported via **Iceberg REST Catalog** `POST /v1/{prefix}/transactions/commit` (`CommitTransactionRequest`); not built into file-only catalogs | Single-table commit scope by default; **Coordinated Commits** (preview Commit Coordinator) paves the way for multi-table transactions |
| **Delete Handling & Updates** | Parquet delete files + `ducklake_rewrite_data_files` compaction | **v3 Puffin binary deletion vectors** (Roaring bitmaps) + row lineage (`_row_id`, `_last_updated_sequence_number`) | **GA Deletion Vectors** (Reader v3 / Writer v7) + Liquid Clustering |
| **Small-File / Streaming Ingestion** | **Built-in SQL Data Inlining** (`DATA_INLINING_ROW_LIMIT`, default `10`) absorbs micro-batches before flushing sorted, partitioned Parquet | Relies on frequent compaction jobs or external streaming buffers | Relies on auto-compaction / `OPTIMIZE` jobs or Liquid Clustering |
| **Rich Data Types & Catalog Objects** | Nested schemas, views (with column comments), scalar/table macros, `GEOMETRY` (bounding-box stats), `VARIANT` (inlining in Postgres/SQLite) | `Variant`, OGC `Geometry`/`Geography`, column default values, hidden partitioning | `Variant`, Liquid Clustering, **UniForm** (Iceberg & Hudi metadata compatibility) |
| **Catalog & Planning Latency** | Single indexed SQL query against the metadata database | Object-storage manifest tree traversal (or REST catalog caching) | JSON log + checkpoint listing/replay in object storage |
| **Operational Dependency** | Requires operating a SQL metadata database (e.g. managed PostgreSQL HA) | Object storage only (plus optional REST catalog) | Object storage only (plus optional Unity Catalog / Hive Metastore) |

---

## 3. Engine Interoperability Landscape (Honest Current Status)

| Engine | DuckLake Integration Status | Maturity & Scope |
| --- | --- | --- |
| **DuckDB** | Official reference implementation (`ducklake` extension) | **Production-ready (full read/write, DuckLake 1.1)** |
| **Polars** | Community `polars-ducklake` + `ducklake-sdk` | Read-only scans with predicate/projection pushdown, time travel, schema evolution, partitioning (`polars-ducklake`); Python read/write via `ducklake-sdk` |
| **Apache Spark** | MotherDuck `ducklake-spark` DataSource V2 connector | Write-only / append-only on Spark 3.x (no full read/merge/schema-evolution parity yet) |
| **Trino** | Community connectors (`awitten1/trino-ducklake`, `brikk/trino-ducklake`) | Community read-only and experimental read/write; **no official Trino connector yet** |
| **Apache DataFusion** | Community `datafusion-ducklake` crate | Alpha read/write across SQLite, PostgreSQL, MySQL, and DuckDB catalogs |
| **Apache Flink** | None shipped | No official Flink connector |
| **ClickHouse** | Open feature request | Not yet implemented |
| **Snowflake** | None | No native DuckLake support |

### When NOT to Use DuckLake

Enterprise architects should **not** choose DuckLake when:

1. **Broad multi-engine read/write parity is mandatory:** If your platform depends heavily on Apache Flink streaming sinks, full Spark read/write/merge pipelines, ClickHouse, or managed Snowflake/Databricks native governance, **Apache Iceberg** or **Delta Lake** is the safer default.
2. **Zero-database object-storage-only architecture is required:** DuckLake shifts metadata from object storage into a SQL database. If your team cannot operate or fund a resilient PostgreSQL metadata catalog, a pure object-storage table format avoids that dependency.
3. **Storage-layer row/column security or native primary keys are required:** DuckLake delegates access control to catalog and bucket permissions rather than engine-enforced row-level security, and does not enforce `UNIQUE` / primary-key indexes natively (requiring application-level contracts as demonstrated in this repository).

---

## 4. Metadata Catalog Backend Comparison

| Catalog Backend | Concurrency Model | Operational Overhead | Backup & PITR | Recommended Use Case |
| --- | --- | --- | --- | --- |
| **SQLite (`META_JOURNAL_MODE 'WAL'`)** | Multiple concurrent local readers + single writer with automatic conflict retry (**single-host only**; never over NFS/EFS) | **Zero** — embedded single file | File snapshot / copy after WAL checkpoint | **Local dev, local test runs, single-host embedded analytics** (default in this POC) |
| **DuckDB file (`.ducklake`)** | Single-process only (exclusive file lock unless all processes attach `READ_ONLY`) | **Zero** — embedded single file | File snapshot / copy | Single-process notebooks and standalone batch scripts |
| **PostgreSQL (12+)** | **Full remote multi-writer concurrency** with MVCC snapshots and OCC retries | Medium — managed RDS / Cloud SQL / HA cluster | **Native WAL archiving + Point-in-Time Recovery (PITR)** and standby failover | **Enterprise multi-writer production lakehouse** |
| **MySQL (8+)** | Remote multi-writer (technically supported) | Medium | Native binlog PITR | **Not recommended** due to known DuckDB MySQL connector caveats |
