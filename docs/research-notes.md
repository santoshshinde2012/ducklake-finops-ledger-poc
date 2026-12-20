# Open-Source Lakehouse & AI Data Engineering Research Notes

This note compares four high-momentum open-source projects at the intersection of lakehouse data engineering and AI/ML workloads, and documents why **DuckLake 1.1** was selected for this enterprise proof of concept.

## Candidate Comparison

| Project | Core Problem Solved | Architectural Model | Local Setup Friction | Why Chosen / Deferred |
| --- | --- | --- | --- | --- |
| **DuckLake 1.1** (`duckdb/ducklake`) | Eliminates scattered JSON/Avro manifest files in lakehouse tables while keeping open Parquet storage | Metadata in a standard SQL database (SQLite WAL locally, PostgreSQL in production) + open Parquet files | **Lowest** — single Python package (`duckdb`), zero JVM, zero Docker, zero API keys | **Selected (#1)** — cleanest end-to-end proof of SQL-backed multi-table ACID transactions, time travel, row-level CDF, zero-rewrite schema evolution, data inlining, partitioning/sorting, storage lifecycle, and concurrent snapshot isolation |
| **Lance / LanceDB** (`lance-format/lance`, `lancedb/lancedb`) | Unifies columnar analytics, random access, vector search, and full-text search for multimodal AI datasets | Custom columnar file format with native vector/FTS indexes and table versioning | **Low–Medium** — local Python install, but meaningful neural embeddings require model downloads or external API keys | Strong runner-up for multimodal AI retrieval and training pipelines; deferred to keep this POC 100% deterministic with zero model weights |
| **dlt** (`dlt-hub/dlt`) | Simplifies incremental Python data ingestion with automatic schema inference and schema contracts | Python extraction/normalization pipeline writing into warehouses or lakehouses | **Low** — pure Python, works well with DuckDB and object storage | Great ingestion layer, but focuses on ETL plumbing rather than core lakehouse storage internals |
| **Apache XTable** (`apache/incubator-xtable`) | Translates table metadata between Apache Iceberg, Delta Lake, and Apache Hudi without copying Parquet data | JVM-based metadata translator reading/writing table commit logs | **Medium–High** — requires JVM/Spark tooling and multi-format catalog wiring | High operational value in multi-engine enterprises, but heavier local footprint and overlaps with existing multi-engine governance work |

## Key DuckLake 1.1 Capabilities Verified Live

1. **SQLite WAL & PostgreSQL Concurrency:** Attaching SQLite with `META_JOURNAL_MODE 'WAL'` lets `READ_ONLY, SNAPSHOT_VERSION <id>` readers stay pinned while live writers commit new batches; PostgreSQL extends the same attach interface to multi-writer clusters.
2. **Data Inlining + Partitioned/Sorted Flush:** Micro-batches under `DATA_INLINING_ROW_LIMIT` land in the SQL catalog without generating tiny Parquet files, then `ducklake_flush_inlined_data` materializes them into sorted, Hive-partitioned Parquet directories.
3. **Complete Storage Lifecycle:** Native SQL procedures cover delete-file rewriting (`ducklake_rewrite_data_files`), file compaction (`ducklake_merge_adjacent_files`), snapshot retirement (`ducklake_expire_snapshots`), and physical garbage collection (`ducklake_cleanup_old_files`).
4. **Zero-Rewrite Schema Evolution:** Both `ADD COLUMN` and `RENAME COLUMN` update only SQL catalog metadata while historical snapshots continue projecting their exact prior schemas.
