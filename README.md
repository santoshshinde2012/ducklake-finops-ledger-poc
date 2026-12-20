# DuckLake 1.1 Enterprise FinOps Billing Ledger POC

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-Support-FFDD00?logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/santoshshin)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![DuckDB](https://img.shields.io/badge/DuckDB-2.0.1-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org/)
[![DuckLake](https://img.shields.io/badge/DuckLake-1.1-0F3F7D)](https://ducklake.select/)

A production-ready, zero-JVM enterprise reference POC built on **DuckLake 1.1** and **DuckDB 2.0.1**. It models a relatable **Cloud FinOps Billing Ledger** (`finops.usage_events`, `finops.team_budgets`, and `finops.quarantined_events`) and verifies six production lakehouse guarantees end to end: **data contracts + quarantine**, **multi-table ACID rollback**, **time travel + Change Data Feed**, **zero-rewrite schema evolution**, **partitioning + sorting + data inlining**, **full storage lifecycle compaction/GC**, and **concurrent `READ_ONLY` snapshot isolation**.

---

## Why This Matters

Lakehouse pipelines rarely fail on raw compute — they fail on metadata, small files, partial writes, and broken data contracts:

- **Metadata sprawl:** Managing table state across thousands of small JSON and Avro manifest files adds latency and operational complexity.
- **Dirty upstream batches:** Without pre-commit contracts and multi-table atomicity, a single negative-cost glitch or duplicate event silently corrupts financial rollups.
- **Micro-batch file explosion:** Streaming small batches straight to Parquet creates hundreds of tiny files unless buffered or continuously compacted.
- **Reader/writer collisions:** Financial audits need frozen, reproducible snapshots while live ingestion keeps committing new records.

**DuckLake 1.1** keeps **data in open Parquet files** and moves **all lakehouse metadata into a real SQL database** (SQLite WAL locally, PostgreSQL in production). Every capability in this repository runs locally with zero Docker and zero paid API keys.

---

## Enterprise Architecture

```mermaid
flowchart LR
    G["Synthetic FinOps Generator<br/>240 events + 4 team budgets"] --> V["Pre-Commit Contract Validator<br/>(schema, bounds, idempotency)"]
    V -- invalid rows --> Q[("quarantined_events<br/>dead-letter audit table")]
    V -- valid rows --> R["LedgerBenchmarkRunner<br/>(Protocol-driven orchestrator)"]

    subgraph DL["DuckLake 1.1 Catalog (SQLite WAL local / PostgreSQL prod)"]
        M[("SQL Metadata Catalog<br/>snapshots, schemas, file stats,<br/>inlined micro-batches")]
        P[("Open Parquet Storage<br/>PARTITIONED BY billing_cycle<br/>SORTED BY team, event_id")]
        M -. flush, rewrite, merge, GC .-> P
    end

    R --> S1["01 Contracts & ACID Rollback"]
    R --> S2["02 Time Travel & CDF"]
    R --> S3["03 Schema Evolution"]
    R --> S4["04 Partitioning & Inlining"]
    R --> S5["05 Storage Lifecycle & GC"]
    R --> S6["06 READ_ONLY Isolation"]

    S1 & S2 & S3 & S4 & S5 & S6 --> DL
    DL --> OBS["Structured JSON Logs + run_manifest.json<br/>+ Rich CLI (run / health / maintain / verify)"]
```

For the full multi-writer PostgreSQL + S3/GCS production topology, failure modes, maintenance cadence, security, and operational runbooks, see [`docs/enterprise-architecture.md`](docs/enterprise-architecture.md).

---

## Live Verified Snapshots

Every snapshot below is rendered directly from live `ducklake-finops snapshot` terminal output against a real DuckLake 1.1 SQLite WAL catalog.

### 1. Data Contracts, Quarantine, Multi-Table ACID Rollback & Time Travel + CDF

![Contracts, ACID Rollback and Time Travel](docs/images/01-acid-and-time-travel.png)

*Pre-commit contracts isolate 3 invalid rows into `quarantined_events`, commit 10 valid rows atomically across `usage_events` and `team_budgets`, and roll back a corrupted batch cleanly. Time travel `AT (VERSION => 8)` reproduces the exact baseline while 24 CDF records reconcile the exact `+$565.44` delta.*

### 2. Zero-Rewrite Schema Evolution & Partitioned Data Inlining

![Schema Evolution and Data Inlining](docs/images/02-schema-and-inlining.png)

*Zero-rewrite `ADD COLUMN billing_tag` + `RENAME TO cost_center` preserves historical schemas across snapshots. Six micro-batches (30 rows) stay inlined with zero tiny Parquet files created until `ducklake_flush_inlined_data` writes them into 2 sorted `billing_cycle` partition directories.*

### 3. Storage Lifecycle (Rewrite, Merge, Expire, Cleanup) & Concurrent Snapshot Isolation

![Storage Lifecycle and Concurrent Isolation](docs/images/03-lifecycle-and-isolation.png)

*Full storage maintenance rewrites 1 delete-bearing file, merges 5 Parquet files down to 3, expires 18 old snapshots, and deletes 3 obsolete Parquet files with zero row/cost drift. A pinned `READ_ONLY` reader stays isolated at snapshot 26 (296 rows) while the live writer commits +4 rows (300 rows) and rejects writes on the read-only connection.*

### 4. Enterprise 6-Scenario Scorecard & Operational Catalog Health

![Enterprise Scorecard and Catalog Health](docs/images/04-scorecard-and-health.png)

*All six enterprise scenarios pass with healthy catalog state: 11 active snapshots, 300 usage rows, USD 18,089.22 total spend, 4 clean Parquet files, 0 delete files, 3 quarantined dead-letter rows, and 4 team budgets.*

---

## Verified Experiment Results

| Scenario | Enterprise Capability Verified Live | Exact Verified Numbers | Status |
| --- | --- | --- | --- |
| **01 — Contracts, Quarantine & ACID Rollback** | Pre-commit validation (`event_id` idempotency, team/service/cost bounds), dead-letter routing, multi-table commit & `ROLLBACK` | `10` valid committed, **3** quarantined; `240 → 250` rows reconciled at **USD 15,262.38**; corrupted batch rejected with **0** drift | **PASS** |
| **02 — Time Travel & CDF Reconciliation** | Reprice 6 GPU rows (+15%), delete 4 storage rows, insert 8 SQL rows; replay `AT (VERSION => 8)` & reconcile CDF net delta | Baseline `250` rows (**USD 15,262.38**) vs snapshot `11` (`254` rows, **USD 15,827.82**); **24** CDF rows reconcile **USD +565.44** exactly | **PASS** |
| **03 — Zero-Rewrite Schema Evolution** | `ADD COLUMN billing_tag VARCHAR` + `RENAME COLUMN billing_tag TO cost_center` without rewriting old Parquet files | `v11`: **8** cols; `v12`: `billing_tag`; `v13/v14`: **9** cols (`cost_center`) with **254** legacy `NULL` rows + **12** tagged rows | **PASS** |
| **04 — Partitioning, Sorting & Data Inlining** | `SET PARTITIONED BY (billing_cycle)`, `SET SORTED BY (team, event_id)`, 6 micro-batches inlined, then `ducklake_flush_inlined_data` | File count stayed flat at **3** during 6 micro-batches; flush wrote **30** sorted rows into **2** Hive partition directories (`5` files, `296` rows) | **PASS** |
| **05 — Storage Lifecycle & GC** | `ducklake_rewrite_data_files` + `ducklake_merge_adjacent_files` + `ducklake_expire_snapshots` + `ducklake_cleanup_old_files` | Rewrote **1** file, merged **5 → 3** files, expired **18** snapshots, deleted **3** obsolete files; **0** delete files, **296** rows & **USD 17,642.82** preserved | **PASS** |
| **06 — Concurrent `READ_ONLY` Isolation** | Concurrent `READ_ONLY, SNAPSHOT_VERSION 26` reader alongside live writer commit on SQLite WAL catalog | Pinned reader stayed at **296** rows (**USD 17,642.82**) while writer & fresh reader saw **300** rows (**USD 18,089.22**); `READ_ONLY` write hard-blocked | **PASS** |

---

## SOLID Architecture

| Principle | How It Is Applied | Exact Modules & Protocols |
| --- | --- | --- |
| **S — Single Responsibility** | One clear responsibility per package: typed config, immutable models, contracts, data synthesis, DuckLake SQL catalog, one file per scenario, orchestration, structured logging, reporting, and wiring | `config.py`, `domain/models.py`, `contracts/validator.py`, `data/generator.py`, `catalog/ducklake_store.py`, `scenarios/*.py`, `runner.py`, `observability/logging.py`, `reporting/*.py`, `container.py` |
| **O — Open/Closed** | Adding a new verification scenario requires only implementing `Scenario` and registering it in `container.py` — zero changes to `LedgerBenchmarkRunner` | `Scenario` protocol in `domain/protocols.py`, proven by `_CustomExtensionScenario` in `tests/test_runner_and_solid.py` |
| **L — Liskov Substitution** | Any concrete or test-double catalog implementing the narrow protocols substitutes cleanly without breaking runner invariants | `DuckLakeStore` and `_StubCatalog` in `tests/test_runner_and_solid.py` |
| **I — Interface Segregation** | Storage operations are split into focused protocols so every scenario imports only the exact interface it needs | `LakehouseCatalog`, `TransactionalWriter`, `TimeTravelReader`, `SchemaManager`, `InliningManager`, `LifecycleManager`, `IsolationVerifier` |
| **D — Dependency Inversion** | High-level orchestration and scenarios depend strictly on `typing.Protocol` abstractions; concrete wiring lives only in `container.py` | `runner.py` & `scenarios/*.py` depend only on `domain/protocols.py` |

---

## Quickstart

```bash
# 1. Create virtual environment and install dependencies
make install

# 2. Run full quality gate: ruff lint + format, mypy --strict, pytest + coverage
make verify

# 3. Execute all 6 enterprise scenarios and write .artifacts/run_manifest.json
make run

# 4. Run read-only operational health check against the catalog
make health

# 5. Run full storage lifecycle maintenance (rewrite, merge, expire, cleanup)
make maintain

# 6. Regenerate all 4 live PNG snapshots in docs/images/
make snapshots
```

---

## Production Deployment (Optional Docker & PostgreSQL Profile)

Local runs require **zero Docker**. To run the containerized ledger or test the multi-writer **PostgreSQL** catalog profile:

```bash
# Default containerized SQLite WAL run
docker compose up --build --abort-on-container-exit finops-ledger

# Multi-writer enterprise PostgreSQL catalog profile
docker compose --profile postgres up --build --abort-on-container-exit
```

Configure production environments via environment variables (`DUCKLAKE_CATALOG_BACKEND`, `DUCKLAKE_POSTGRES_DSN`, `DUCKLAKE_INLINING_ROW_LIMIT`, `DUCKLAKE_KEEP_RECENT_SNAPSHOTS`, `DUCKLAKE_ENCRYPTED`, `DUCKLAKE_JSON_LOGS`). See [`docs/enterprise-architecture.md`](docs/enterprise-architecture.md) for the full production blueprint and runbooks.

---

## Budget & Compute Needs

| Resource | Local Development | Production Reference (PostgreSQL + S3) |
| --- | --- | --- |
| Compute | Laptop / Linux workstation (1+ CPU, 512 MB RAM) — **USD 0** | Stateless container workers (2 vCPU, 2–4 GB RAM) |
| Metadata Catalog | Embedded SQLite WAL — **USD 0** | Managed PostgreSQL (HA primary + standby) |
| Data Storage | Local Parquet files (< 5 MB) — **USD 0** | S3 / GCS / MinIO encrypted Parquet buckets |
| Paid API Keys | None — **USD 0** | None — **USD 0** |

---

## Further Documentation

- [`docs/enterprise-architecture.md`](docs/enterprise-architecture.md) — Production topology, concurrency model, maintenance cadence, security, runbooks, and Iceberg/Delta trade-offs.
- [`docs/research-notes.md`](docs/research-notes.md) — Candidate comparison and live-verified DuckLake 1.1 findings.
