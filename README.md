# DuckLake FinOps Billing Ledger POC

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-Support-FFDD00?logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/santoshshin)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![DuckDB](https://img.shields.io/badge/DuckDB-2.0.1-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org/)
[![DuckLake](https://img.shields.io/badge/DuckLake-1.1-0F3F7D)](https://ducklake.select/)

A complete, local, zero-JVM proof of concept built on **DuckLake 1.1** and **DuckDB 2.0.1**. It models a simple **Cloud FinOps Billing Ledger** (`finops.usage_events` and `finops.team_budgets`) and verifies four core lakehouse guarantees end to end: **multi-table ACID rollback**, **snapshot time travel + Change Data Feed**, **zero-rewrite schema evolution**, and **SQL-catalog file compaction**.

---

## Why This Matters

Modern lakehouse tables often slow down before data volume even gets large:

- **Metadata sprawl:** Storing table state as thousands of small JSON and Avro manifest files in object storage adds listing latency and complexity.
- **Broken cross-table updates:** Keeping two related tables (such as raw cloud usage events and team budget balances) strictly in sync during a failed batch is difficult when transactions are scoped to a single table.
- **Small-file fragmentation:** Frequent micro-batch writes create hundreds of tiny Parquet files that hurt query speed unless compacted cleanly.

**DuckLake** solves this with a simple split: keep **data in open Parquet files**, and store **all lakehouse metadata in a real SQL database**. Every scenario in this repository runs locally with zero external services and zero paid API keys.

---

## Architecture

```mermaid
flowchart LR
    G["Synthetic FinOps Generator<br/>240 usage events + 4 team budgets"] --> R["LedgerBenchmarkRunner<br/>(Protocol-driven orchestrator)"]

    subgraph DL["DuckLake 1.1 Catalog (DuckDB 2.0.1)"]
        M[("SQL Metadata Catalog<br/>finops_catalog.ducklake<br/>snapshots, schemas, file stats")]
        P[("Open Parquet Storage<br/>parquet_data/<br/>usage_events + team_budgets")]
        M -. tracks & compacts .-> P
    end

    R --> S1["01 ACID Commit & Rollback"]
    R --> S2["02 Time Travel & CDF"]
    R --> S3["03 Schema Evolution"]
    R --> S4["04 Metadata & Compaction"]

    S1 --> DL
    S2 --> DL
    S3 --> DL
    S4 --> DL

    DL --> REP["Rich Console Renderer<br/>+ JSON Exporter + PNG Snapshots"]
```

---

## Live Verified Snapshots

Every snapshot below is rendered directly from the live terminal output of running `ducklake-finops snapshot` against a real DuckLake 1.1 catalog.

### 1. Multi-Table ACID Rollback & Snapshot Time Travel + CDF

![ACID Rollback and Time Travel](docs/images/01-acid-and-time-travel.png)

*Valid 10-row batch commits atomically across `usage_events` and `team_budgets` in snapshot 5, while a corrupted negative-cost batch rolls back cleanly across both tables. Time travel `AT (VERSION => 5)` reproduces the exact baseline and `ducklake_table_changes` emits all 24 row-level audit records.*

### 2. Zero-Rewrite Schema Evolution & Small-File Compaction

![Schema Evolution and File Compaction](docs/images/02-schema-and-compaction.png)

*Adding `cost_center` advances the SQL catalog schema without rewriting old Parquet files (`v8` retains 8 columns; `v10` reads 9 columns across legacy and new rows). Running `ducklake_merge_adjacent_files` compacts 291 fragmented Parquet files down to 1 with zero row or spend drift.*

### 3. End-to-End Scorecard & Final SQL Catalog State

![Verified Scorecard and Catalog State](docs/images/03-catalog-summary.png)

*All four scenarios pass cleanly with 18 total catalog snapshots, 296 preserved usage rows, USD 17,642.82 total spend, 1 compacted Parquet data file, and 0 delete files.*

---

## Verified Experiment Results

| Scenario | What Was Verified Live | Exact Verified Numbers | Status |
| --- | --- | --- | --- |
| **01 — ACID Commit & Rollback** | Atomic commit across `usage_events` + `team_budgets`, then invariant breach (`cost_usd < 0`) triggering `ROLLBACK` | `240 → 250` rows in snapshot `5`; spend reconciled at **USD 15,262.38**; corrupted batch rejected with **0** drift | **PASS** |
| **02 — Time Travel & CDF** | Reprice 6 GPU rows (+15%), delete 4 storage rows, insert 8 SQL rows; replay `AT (VERSION => 5)` and read `ducklake_table_changes` | Baseline `250` rows (**USD 15,262.38**) vs current `254` rows (**USD 15,827.82**, `+$565.44`); **24** CDF rows (`6` preimages, `6` postimages, `4` deletes, `8` inserts) | **PASS** |
| **03 — Schema Evolution** | `ALTER TABLE ... ADD COLUMN cost_center VARCHAR` + insert 12 tagged rows without rewriting legacy Parquet files | Snapshot `8` retains **8** columns; snapshot `10` reads **9** columns (**254** legacy `NULL` rows + **12** tagged rows) | **PASS** |
| **04 — Metadata & Compaction** | Append 6 micro-batches (30 rows), inspect `ducklake_table_info`, and run `CALL ducklake_merge_adjacent_files('lake')` | **291 → 1** Parquet file (**290** files eliminated); **296** rows and **USD 17,642.82** preserved identically across **18** snapshots | **PASS** |

---

## SOLID Architecture

| Principle | How It Is Applied | Exact Modules & Protocols |
| --- | --- | --- |
| **S — Single Responsibility** | Each module owns exactly one concern: domain types, deterministic data synthesis, DuckLake SQL storage, individual scenarios, orchestration, reporting, and wiring | `domain/models.py`, `data/generator.py`, `catalog/ducklake_store.py`, `scenarios/*.py`, `runner.py`, `reporting/*.py`, `container.py` |
| **O — Open/Closed** | Adding a new verification scenario requires only adding a new class implementing `Scenario` and registering it in `container.py`; `LedgerBenchmarkRunner` needs zero edits | `Scenario` protocol in `domain/protocols.py`, proven by `_CustomExtensionScenario` in `tests/test_runner_and_solid.py` |
| **L — Liskov Substitution** | Any implementation of `LakehouseCatalog`, `CompactionManager`, `LedgerDataGenerator`, or `Scenario` substitutes cleanly without breaking runner invariants | `DuckLakeStore` and in-memory `_StubCatalog` in `tests/test_runner_and_solid.py` |
| **I — Interface Segregation** | Storage capabilities are split into narrow, focused protocols so each scenario depends only on the methods it calls | `LakehouseCatalog`, `TransactionalWriter`, `TimeTravelReader`, `SchemaManager`, `CompactionManager` in `domain/protocols.py` |
| **D — Dependency Inversion** | High-level orchestration and scenarios depend exclusively on `typing.Protocol` abstractions; concrete classes are wired only at the composition root | `runner.py` & `scenarios/*.py` import only `domain/protocols.py`; concrete wiring lives solely in `container.py` |

---

## Quickstart

```bash
# 1. Create a virtual environment and install dependencies
make install

# 2. Run the full unit + end-to-end test suite
make test

# 3. Run ruff lint and formatting checks
make lint

# 4. Run all four DuckLake scenarios end to end
make run

# 5. Regenerate the three live PNG snapshots in docs/images/
make snapshots
```

---

## Budget & Compute Needs

| Resource | Requirement | Cost |
| --- | --- | --- |
| Compute | Local laptop or Linux workstation (1+ CPU core, 512 MB RAM) | **USD 0** |
| External Services / Cloud | None (DuckDB + DuckLake run 100% embedded locally) | **USD 0** |
| Paid API Keys | None | **USD 0** |
| Storage | < 5 MB local disk for SQL catalog + Parquet files | **USD 0** |

---

## Further Notes

See [`docs/research-notes.md`](docs/research-notes.md) for the architectural comparison behind choosing DuckLake for this proof of concept.
