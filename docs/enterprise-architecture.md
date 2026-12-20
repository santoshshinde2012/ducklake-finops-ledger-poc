# Enterprise Production Architecture — DuckLake 1.1

This blueprint explains how the local FinOps ledger in this repository scales directly to a multi-writer enterprise lakehouse deployment without changing application code.

---

## 1. Production Topology (PostgreSQL + Object Storage)

In local development, this repository uses an embedded **SQLite WAL** catalog (`META_JOURNAL_MODE 'WAL'`) and local Parquet directories so every engineer can run the full stack with zero external dependencies.

In production, swap only configuration (`DUCKLAKE_CATALOG_BACKEND=postgres` and `DUCKLAKE_POSTGRES_DSN`) to run the same SQL and protocols over **PostgreSQL + S3 / GCS / MinIO**:

```mermaid
flowchart TB
    subgraph Writers["Stateless Ingestion & ETL Workers"]
        W1["FinOps Collector Worker A"]
        W2["FinOps Collector Worker B"]
        M1["Scheduled Maintenance Job"]
    end

    subgraph Readers["Read-Only Analytics & BI"]
        R1["Pinned Snapshot Auditor<br/>(READ_ONLY + SNAPSHOT_VERSION)"]
        R2["Live Dashboards<br/>(READ_ONLY)"]
    end

    subgraph Catalog["PostgreSQL HA Metadata Catalog"]
        PG[("PostgreSQL Primary + Standby<br/>snapshots, schemas, file stats,<br/>inlined micro-batches, keys")]
    end

    subgraph Storage["Object Storage (S3 / GCS / MinIO)"]
        PQ[("Encrypted Parquet Partitions<br/>billing_cycle=cycle-05/<br/>billing_cycle=cycle-06/")]
    end

    W1 --> PG
    W2 --> PG
    M1 --> PG
    R1 --> PG
    R2 --> PG

    W1 --> PQ
    W2 --> PQ
    M1 --> PQ
    R1 -. direct range reads .-> PQ
    R2 -. direct range reads .-> PQ
```

Production attach pattern:

```sql
ATTACH 'ducklake:postgres:dbname=ducklake_catalog host=pg-primary.internal sslmode=require'
    AS lake (
        DATA_PATH 's3://finops-lakehouse-prod/parquet/',
        DATA_INLINING_ROW_LIMIT 1000,
        ENCRYPTED
    );
```

---

## 2. Concurrency & Isolation Model

- **Local / Single-Host Concurrency:** SQLite attached with `META_JOURNAL_MODE 'WAL'` allows concurrent `READ_ONLY` readers alongside active writer commits without reader-blocks-writer contention.
- **Enterprise Multi-Writer Concurrency:** PostgreSQL coordinates optimistic concurrency control across stateless compute nodes. Tune retry behavior on high-contention writers with `ducklake_max_retry_count` and `ducklake_retry_backoff`.
- **Snapshot-Pinned Audits:** Financial close and reconciliation jobs attach with `READ_ONLY, SNAPSHOT_VERSION <id>` so multi-query reports see a frozen, reproducible ledger even while live ingestion continues committing new snapshots.

---

## 3. Small-File Prevention & Physical Layout

- **Data Inlining (`DATA_INLINING_ROW_LIMIT`):** Small micro-batches (such as streaming usage events) land inside the SQL catalog first instead of creating thousands of tiny Parquet files in object storage.
- **Partitioning & Sorting on Flush:** Declaring `SET PARTITIONED BY (billing_cycle)` and `SET SORTED BY (team, event_id)` ensures that when `CALL ducklake_flush_inlined_data('lake')` materializes inlined rows to object storage, each output Parquet file is physically partitioned and sorted for fast min/max zone-map pruning.

---

## 4. Storage Lifecycle & Maintenance Cadence

Run maintenance asynchronously via `ducklake-finops maintain` (or DuckLake `CHECKPOINT`):

| Maintenance Operation | SQL Procedure | Recommended Cadence | Purpose |
| --- | --- | --- | --- |
| Flush inlined rows | `ducklake_flush_inlined_data` | Every 5–15 minutes | Materialize inlined micro-batches into sorted, partitioned Parquet files |
| Reclaim delete files | `ducklake_rewrite_data_files` | Hourly / post-backfill | Rewrite Parquet files carrying `UPDATE`/`DELETE` delete vectors |
| Compact small files | `ducklake_merge_adjacent_files` | Hourly / daily | Merge small adjacent Parquet files within each partition |
| Expire old snapshots | `ducklake_expire_snapshots` | Daily (after audit SLA) | Retire snapshots older than the compliance time-travel window |
| Physical file GC | `ducklake_cleanup_old_files` | Daily (after expiration) | Delete unreferenced Parquet files from object storage to cut storage spend |

---

## 5. Security, Governance & Backup

- **Parquet Encryption:** Pass `ENCRYPTED` on `ATTACH` to enable 256-bit Parquet encryption with per-file keys stored securely in the SQL metadata catalog.
- **Least-Privilege Roles:** Grant BI and audit service accounts PostgreSQL read-only permissions and attach with `READ_ONLY`; DuckLake rejects DDL/DML at the engine boundary before touching storage.
- **Data Contracts & Quarantine:** Invalid events (duplicate `event_id`, unknown team/service/region, negative spend) are isolated into `finops.quarantined_events` with structured `reason_code` values instead of silently poisoning ledger aggregates or halting valid rows.
- **Backup & Restore:** Take point-in-time PostgreSQL backups (WAL archiving / snapshots) aligned with object storage versioning. Because Parquet files are immutable until `ducklake_cleanup_old_files`, restoring the SQL catalog restores the exact lakehouse state instantaneously.

---

## 6. Observability & Operational Runbooks

- **Structured JSON Logs:** Enable `--json-logs` (or `DUCKLAKE_JSON_LOGS=true`) to emit correlation-ID-tagged JSON events (`run.started`, `catalog.initialized`, `scenario.completed`, `run.completed`) with monotonic `elapsed_ms` latencies.
- **Audit Manifests:** Every run writes `run_manifest.json` containing schema version, correlation ID, scenario metrics, and post-run health status for CI/CD gates and compliance archiving.
- **Health Probe:** `ducklake-finops health` attaches in `READ_ONLY` mode and verifies active snapshots, non-empty ledger tables, Parquet file counts, delete-file debt, and quarantine queue depth.

### Failure Modes & Runbooks

| Failure Mode | Symptom | Automated Safeguard / Operator Action |
| --- | --- | --- |
| Corrupted upstream billing batch | Negative spend or budget cap breach | Pre-commit contract routes invalid rows to `quarantined_events`; multi-table `ROLLBACK` guarantees zero partial commits |
| Delete-file buildup after heavy updates | Rising `usage_delete_files` in `health` | Run `ducklake-finops maintain` to invoke `ducklake_rewrite_data_files` + `ducklake_merge_adjacent_files` |
| Snapshot history bloat | Growing `snapshot_count` in catalog | Run `ducklake-finops maintain --keep-snapshots <N>` to expire old snapshots and physically clean up obsolete Parquet files |
| Writer lock contention on SQLite | Concurrent write timeout | Switch `DUCKLAKE_CATALOG_BACKEND=postgres` using the provided PostgreSQL Compose/HA topology |

---

## 7. Honest Trade-Offs vs Apache Iceberg & Delta Lake

| Dimension | DuckLake 1.1 | Apache Iceberg / Delta Lake |
| --- | --- | --- |
| Metadata storage | Standard SQL database (SQLite / PostgreSQL) | JSON + Avro / Parquet manifest files in object storage |
| Multi-table ACID transactions | Native SQL transaction across tables | Requires external catalog coordination or single-table commit scope |
| Small-file / streaming ingestion | Built-in SQL data inlining before Parquet flush | Relies on frequent compaction or separate streaming buffers |
| Ecosystem engine breadth | Growing fast (DuckDB, DataFusion, Spark, Trino, Pandas) | Broadest legacy enterprise ecosystem across Spark, Snowflake, Databricks, Flink |
| Operational dependency | Requires operating a SQL metadata DB (e.g., managed PostgreSQL) | Object storage only (plus optional REST catalog service) |
