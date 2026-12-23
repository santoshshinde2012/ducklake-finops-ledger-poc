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

Production attach pattern using verified DuckLake 1.1 `ATTACH` options:

```sql
ATTACH 'ducklake:postgres:dbname=ducklake_catalog host=pg-primary.internal sslmode=require'
    AS lake (
        DATA_PATH 's3://finops-lakehouse-prod/parquet/',
        DATA_INLINING_ROW_LIMIT 1000,
        ENCRYPTED
    );
```

Other verified `ATTACH` options supported by DuckLake 1.1:
- `READ_ONLY` — blocks all DDL/DML and sets `CREATE_IF_NOT_EXISTS` to `false`.
- `SNAPSHOT_VERSION <id>` — pins the entire connection to an exact historical snapshot.
- `OVERRIDE_DATA_PATH true` — overrides the persisted data path for the current connection only (useful for read-only replicas or disaster-recovery mirrors).
- `AUTOMATIC_MIGRATION true` — opt-in catalog upgrade when migrating from DuckLake 1.0 to 1.1.
- `META_<param>` — forwards catalog-specific options to the underlying metadata database (for example, `META_JOURNAL_MODE 'WAL'` on SQLite).

---

## 2. Configuration Reference (`LedgerConfig.from_env`)

| Environment Variable | Default | Purpose |
| --- | --- | --- |
| `DUCKLAKE_CATALOG_BACKEND` | `sqlite` | Catalog engine (`sqlite` or `postgres`) |
| `DUCKLAKE_POSTGRES_DSN` | *(none)* | PostgreSQL libpq connection string when backend is `postgres` |
| `DUCKLAKE_WORK_DIR` | `.artifacts/lakehouse` | Local directory for SQLite catalog and Parquet data files |
| `DUCKLAKE_CATALOG_NAME` | `lake` | Attached DuckLake catalog alias |
| `DUCKLAKE_SCHEMA_NAME` | `finops` | Target ledger schema name |
| `DUCKLAKE_INLINING_ROW_LIMIT` | `25` | Row threshold for SQL data inlining (DuckLake default is `10`) |
| `DUCKLAKE_KEEP_RECENT_SNAPSHOTS` | `8` | Retention count of latest snapshots preserved during expiration |
| `DUCKLAKE_ENCRYPTED` | `false` | Enables 256-bit AES Parquet encryption (`ENCRYPTED` attach option) |
| `DUCKLAKE_JSON_LOGS` | `false` | Emits structured JSON logs with correlation IDs to stderr |

---

## 3. Concurrency & Isolation Model

- **Local / Single-Host Concurrency:** SQLite attached with `META_JOURNAL_MODE 'WAL'` allows concurrent `READ_ONLY` readers alongside active writer commits on one host. SQLite WAL uses shared-memory (`-shm`) locks and must **never** be placed on network filesystems (NFS/EFS).
- **Enterprise Multi-Writer Concurrency:** PostgreSQL coordinates optimistic concurrency control across stateless compute nodes using sequential snapshot IDs and primary-key conflict detection. Tune retries with `SET ducklake_max_retry_count = 25;`, `SET ducklake_retry_backoff = 1.5;`, and `SET ducklake_retry_wait_ms = 50;`, paired with the application-level `ExponentialBackoffRetryPolicy`.
- **Snapshot-Pinned Audits:** Financial close and reconciliation jobs attach with `READ_ONLY, SNAPSHOT_VERSION <id>` so multi-query reports see a frozen, reproducible ledger even while live ingestion continues committing new snapshots.

---

## 4. Small-File Prevention & Physical Layout

- **Data Inlining (`DATA_INLINING_ROW_LIMIT`):** Small micro-batches land inside the SQL catalog first instead of creating thousands of tiny Parquet files in object storage.
- **Partitioning & Sorting on Flush:** Declaring `SET PARTITIONED BY (billing_cycle)` and `SET SORTED BY (team, event_id)` ensures that when `CALL ducklake_flush_inlined_data('lake')` materializes inlined rows to object storage, each output Parquet file is physically partitioned and sorted for fast min/max zone-map pruning.

---

## 5. Storage Lifecycle & Maintenance Cadence

Run maintenance asynchronously via `ducklake-finops maintain` (or DuckLake `CHECKPOINT`):

| Maintenance Operation | SQL Procedure | Recommended Cadence | Purpose |
| --- | --- | --- | --- |
| Flush inlined rows | `ducklake_flush_inlined_data` | Every 5–15 minutes | Materialize inlined micro-batches into sorted, partitioned Parquet files |
| Reclaim delete files | `ducklake_rewrite_data_files` | Hourly / post-backfill | Rewrite Parquet files carrying `UPDATE`/`DELETE` delete files |
| Compact small files | `ducklake_merge_adjacent_files` | Hourly / daily | Merge small adjacent Parquet files within each partition |
| Expire old snapshots | `ducklake_expire_snapshots` | Daily (after audit SLA) | Retire snapshots older than the compliance time-travel window |
| Expired-snapshot GC | `ducklake_cleanup_old_files` | Daily (after expiration) | Delete Parquet files unreferenced after snapshot expiration |
| Crashed-writer orphan GC | `ducklake_delete_orphaned_files` | Daily / weekly | Remove untracked orphan Parquet files left by crashed or aborted writers |

---

## 6. Security, Encryption, Governance & Backup

- **Parquet Encryption (`ENCRYPTED`):** DuckLake generates a per-file 256-bit AES key (via `httpfs` CSPRNG) and stores it in the `encryption_key` column of `ducklake_data_file` and `ducklake_delete_file`, persisting `encrypted = 'true'` in `ducklake_metadata`. Reading decrypts transparently.
  - **Honest security boundary:** Because data-file keys reside in the SQL metadata catalog, the PostgreSQL catalog itself **must** be encrypted at rest (KMS/TDE), accessed over TLS (`sslmode=require`), and locked down via least-privilege roles. Note also that Puffin deletion-vector files remain unencrypted.
- **Least-Privilege Roles:** Grant BI and audit service accounts PostgreSQL read-only permissions and attach with `READ_ONLY`; DuckLake rejects DDL/DML at the engine boundary before touching storage.
- **Data Contracts & Quarantine:** Invalid events (duplicate `event_id`, unknown team/service/region, negative spend) are isolated into `finops.quarantined_events` with structured `reason_code` values instead of silently poisoning ledger aggregates or halting valid rows.
- **Backup & PITR Order of Operations:** Take continuous PostgreSQL WAL archives / snapshots aligned with object storage versioning. Because Parquet files are immutable until `ducklake_cleanup_old_files` / `ducklake_delete_orphaned_files`, always retain object-storage lifecycle / version recovery longer than your PostgreSQL PITR window so any restored catalog snapshot resolves 100% of its referenced Parquet files.

---

## 7. Observability & Operational Runbooks

- **Structured JSON Logs:** Enable `--json-logs` (or `DUCKLAKE_JSON_LOGS=true`) to emit correlation-ID-tagged JSON events (`run.started`, `catalog.initialized`, `scenario.completed`, `run.completed`) with monotonic `elapsed_ms` latencies.
- **Audit Manifests:** Every run writes `run_manifest.json` preserving 4-decimal `DECIMAL(18, 4)` precision, correlation ID, scenario metrics, and post-run health status for local pre-merge quality gates and compliance archiving.
- **Health Probe:** `ducklake-finops health` attaches in `READ_ONLY` mode and verifies active snapshots, non-empty ledger tables, Parquet file counts, delete-file debt, quarantine queue depth, and adjustment counts.

### Failure Modes & Runbooks

| Failure Mode | Symptom | Automated Safeguard / Operator Action |
| --- | --- | --- |
| Corrupted upstream billing batch | Negative spend or budget cap breach | Pre-commit contract routes invalid rows to `quarantined_events`; multi-table `ROLLBACK` guarantees zero partial commits |
| Delete-file buildup after heavy updates | Rising `usage_delete_files` in `health` | Run `ducklake-finops maintain` to invoke `ducklake_rewrite_data_files` + `ducklake_merge_adjacent_files` |
| Crashed writer leaves untracked Parquet files | Object storage usage grows faster than catalog stats | Run `CALL ducklake_delete_orphaned_files('lake', cleanup_all => true)` after verifying no active writers are mid-flight |
| Snapshot expiration races pinned audit job | Pinned `SNAPSHOT_VERSION` query fails after GC | Set `--keep-snapshots` / `expire_older_than` longer than the maximum audit job SLA |
| Writer lock contention on SQLite | Concurrent write timeout | Switch `DUCKLAKE_CATALOG_BACKEND=postgres` using the provided PostgreSQL Compose / HA topology |
