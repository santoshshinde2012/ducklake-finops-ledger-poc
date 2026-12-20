# Open-Source Lakehouse & AI Data Engineering Research Notes

This note compares four high-momentum open-source projects at the intersection of lakehouse data engineering and AI/ML workloads, and documents why **DuckLake** was selected for this proof of concept.

## Candidate Comparison

| Project | Core Problem Solved | Architectural Model | Local Setup Friction | Why Chosen / Deferred |
| --- | --- | --- | --- | --- |
| **DuckLake** (`duckdb/ducklake`) | Eliminates scattered JSON/Avro manifest files in lakehouse tables while keeping open Parquet storage | Metadata in a standard SQL database (DuckDB, SQLite, or PostgreSQL) + data in open Parquet files | **Lowest** — single Python package (`duckdb`), zero JVM, zero Docker, zero API keys | **Selected (#1)** — cleanest end-to-end proof of SQL-backed ACID multi-table transactions, time travel, row-level Change Data Feed, zero-rewrite schema evolution, and file compaction |
| **Lance / LanceDB** (`lance-format/lance`, `lancedb/lancedb`) | Unifies columnar analytics, random access, vector search, and full-text search for multimodal AI datasets | Custom columnar file format with native vector/FTS indexes and table versioning | **Low–Medium** — local Python install, but meaningful neural embeddings require model downloads or external API keys | Strong runner-up for multimodal AI retrieval and training pipelines; deferred to keep this POC 100% deterministic with zero model weights |
| **dlt** (`dlt-hub/dlt`) | Simplifies incremental Python data ingestion with automatic schema inference and schema contracts | Python extraction/normalization pipeline writing into warehouses or lakehouses | **Low** — pure Python, works well with DuckDB and object storage | Great ingestion layer, but focuses on ETL plumbing rather than core lakehouse storage internals |
| **Apache XTable** (`apache/incubator-xtable`) | Translates table metadata between Apache Iceberg, Delta Lake, and Apache Hudi without copying Parquet data | JVM-based metadata translator reading/writing table commit logs | **Medium–High** — requires JVM/Spark tooling and multi-format catalog wiring | High operational value in multi-engine enterprises, but heavier local footprint and overlaps with existing Delta/Unity Catalog multi-engine work |

## Why DuckLake Won

1. **Immediate architectural clarity:** Traditional lakehouse table formats store metadata as thousands of small JSON and Avro files in object storage. Moving catalog metadata into a real SQL database while keeping data in standard Parquet files solves metadata latency, small-file tracking, and cross-table atomicity in one stroke.
2. **Real multi-table ACID transactions:** Updating a usage ledger and a team budget table inside one `BEGIN TRANSACTION ... COMMIT` — and rolling back both tables atomically on an invariant violation — is straightforward in DuckLake and notoriously hard in file-only table formats.
3. **Zero-infrastructure local reproducibility:** Every capability in this repository runs live against real DuckLake 1.1 catalog tables and Parquet files in under a second with zero JVM, zero containers, and zero paid API keys.
