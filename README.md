# DuckLake 1.1 Enterprise FinOps Billing Ledger POC

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-Support-FFDD00?logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/santoshshin)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![DuckDB](https://img.shields.io/badge/DuckDB-2.0.1-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org/)
[![DuckLake](https://img.shields.io/badge/DuckLake-1.1-0F3F7D)](https://ducklake.select/)

A zero-JVM lakehouse proof of concept on **DuckLake 1.1** and **DuckDB 2.0.1** that runs a **Cloud FinOps Billing Ledger** through eight production guarantees, all verified locally with one command.

## The Problem

Lakehouse billing pipelines rarely fail on raw compute. They fail on smaller things that are easy to miss:

- **Penny drift:** Binary `DOUBLE` columns silently drift cents to dollars across large cloud billing rollups.
- **Dirty and replayed exports:** Without pre-commit contracts, idempotent replay guards, and append-only credit adjustments, re-delivered exports double-charge teams or mutate closed invoices.
- **Storage and concurrency debt:** Micro-batch writes fragment Parquet storage, crashed writes leave untracked orphan files, and unpinned readers collide with live writers.

**DuckLake 1.1** keeps **data in open Parquet files** and moves **all lakehouse metadata into a real SQL database** (SQLite WAL locally, PostgreSQL for multi-writer production). This POC checks whether that design holds up for a billing ledger, using exact **`DECIMAL(18, 4)`** arithmetic across four tables: `finops.usage_events`, `finops.team_budgets`, `finops.quarantined_events`, and `finops.billing_adjustments`.

---

## Architecture

```mermaid
flowchart LR
    G["Synthetic FinOps Generator<br/>Exact DECIMAL(18,4) amounts"] --> V["Pre-Commit Contract Validator<br/>(schema, bounds, idempotency)"]
    V -- invalid rows --> Q[("quarantined_events<br/>dead-letter audit table")]
    V -- valid rows --> R["LedgerBenchmarkRunner<br/>(Protocol-driven orchestrator)"]

    subgraph DL["DuckLake 1.1 Catalog (SQLite WAL local / PostgreSQL prod)"]
        M[("SQL Metadata Catalog<br/>snapshots, schemas, file stats,<br/>inlined micro-batches, retry policy")]
        P[("Open Parquet Storage<br/>PARTITIONED BY billing_cycle<br/>SORTED BY team, event_id")]
        A[("billing_adjustments<br/>append-only credit/debit ledger")]
        M -. flush, rewrite, merge, orphan GC .-> P
    end

    R --> S1["01 Contracts & ACID"]
    R --> S2["02 Time Travel & CDF"]
    R --> S3["03 Schema Evolution"]
    R --> S4["04 Partitioning & Inlining"]
    R --> S5["05 Storage Lifecycle & GC"]
    R --> S6["06 READ_ONLY Isolation"]
    R --> S7["07 Idempotent Replay & Credit Notes"]
    R --> S8["08 Conflict Retry, Orphan GC & Pruning"]

    S1 & S2 & S3 & S4 & S5 & S6 & S7 & S8 --> DL
    DL --> OBS["Structured JSON Logs + run_manifest.json<br/>+ Rich CLI (run / health / maintain / verify)"]
```

The eight scenarios are described in the results table below. See [`docs/enterprise-architecture.md`](docs/enterprise-architecture.md) for the PostgreSQL + S3/GCS production blueprint and [`docs/production-pitfalls.md`](docs/production-pitfalls.md) for the full forum-backed problem-to-mitigation matrix.

---

## Prerequisites and Local Setup

| Requirement | Needed for | Notes |
| --- | --- | --- |
| Python 3.11 or newer | Everything | `make setup` creates the virtual environment with Python 3.13 |
| [uv](https://docs.astral.sh/uv/) | `make setup` | Or use plain `python3 -m venv` and `pip` (see below) |
| make | Convenience targets | Every target also has a direct command listed below |
| Java | Not needed | DuckDB and DuckLake run without a JVM |
| Docker and Docker Compose | Optional | Only for the containerized SQLite or PostgreSQL 16 profile |

From a fresh clone:

```bash
git clone https://github.com/santoshshinde2012/ducklake-finops-ledger-poc.git
cd ducklake-finops-ledger-poc
make setup
```

Without `make` and `uv`:

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

---

## Run End to End Locally

One command runs the eight scenarios, the catalog health check, the four empirical benchmarks, the 5k/25k/50k scale experiments, the schema time-travel parity check, and the credit replay guard:

```bash
make all
# same as: .venv/bin/python scripts/run_all.py
# same as: .venv/bin/ducklake-finops e2e
```

Verified summary output (exit code `0`):

```text
================================================================
DuckLake 1.1 FinOps Billing Ledger — End-to-End Summary [PASS]
================================================================
  Enterprise scenarios : 8/8 passed
  Catalog health check : healthy
  Empirical benchmarks : 4 suites completed
  Scale compaction     : 3 tiers verified equal
  Schema time-travel   : PASS
  Credit replay guard  : PASS
  Elapsed time         : 12.86s
  Manifest JSON        : .artifacts/run_manifest.json
  Benchmarks JSON      : .artifacts/benchmarks.json
  Deep experiments JSON: .artifacts/deep_experiments.json
================================================================
```

Elapsed time varies by machine.

### Individual steps

| Command | Direct equivalent | What it does |
| --- | --- | --- |
| `make run` | `.venv/bin/ducklake-finops run` | Runs the eight enterprise scenarios and writes `.artifacts/run_manifest.json` |
| `make health` | `.venv/bin/ducklake-finops health` | Read-only catalog health check (row, file, and quarantine counts) |
| `make maintain` | `.venv/bin/ducklake-finops maintain` | Storage lifecycle maintenance: rewrite, merge, expire, cleanup |
| `make benchmark` | `.venv/bin/ducklake-finops benchmark` then `scale-benchmark` | Four empirical benchmarks plus the 5k/25k/50k scale experiments |
| `make deep-experiments` | `.venv/bin/ducklake-finops scale-benchmark --tiers 5000,25000,50000 --batches 50` | Scale compaction, schema time-travel parity, and credit guard only |
| `make verify` | `ruff check .`, `ruff format --check .`, `mypy --strict src tests`, `pytest` | Local lint, strict typing, and test gate |
| `make test` | `.venv/bin/pytest -v --cov=ducklake_finops` | Test suite with coverage (28 tests) |
| `make snapshots` | `.venv/bin/ducklake-finops snapshot --output-dir docs/images` | Re-renders the terminal snapshots in `docs/images/` |
| `make clean` | `rm -rf .artifacts ...` | Removes generated catalogs, reports, and tool caches |

### Optional Docker and PostgreSQL profile

Local runs need **no Docker**. To run the containerized ledger or try the multi-writer **PostgreSQL 16** catalog profile:

```bash
# Default containerized SQLite WAL run
docker compose up --build --abort-on-container-exit finops-ledger

# Multi-writer PostgreSQL catalog profile
docker compose --profile postgres up --build --abort-on-container-exit
```

---

## Live Verified Snapshots

Every snapshot below is rendered directly from live `ducklake-finops snapshot` terminal output against a real DuckLake 1.1 SQLite WAL catalog.

### 1. Data Contracts, Quarantine, Multi-Table ACID Rollback & Time Travel + CDF

![Contracts, ACID Rollback and Time Travel](docs/images/01-acid-and-time-travel.png)

*Pre-commit contracts isolate 3 invalid rows into `quarantined_events`, commit 10 valid rows atomically across `usage_events` and `team_budgets` (**USD 15,262.5000** exact), and roll back a corrupted batch cleanly. Time travel `AT (VERSION => 9)` reproduces the exact baseline while 24 CDF records reconcile **USD +565.4300** with zero penny drift.*

### 2. Zero-Rewrite Schema Evolution & Partitioned Data Inlining

![Schema Evolution and Data Inlining](docs/images/02-schema-and-inlining.png)

*Zero-rewrite `ADD COLUMN billing_tag` + `RENAME TO cost_center` preserves historical schemas across snapshots. Six micro-batches (30 rows) stay inlined with zero tiny Parquet files created until `ducklake_flush_inlined_data` writes them into 2 sorted `billing_cycle` partition directories.*

### 3. Storage Lifecycle (Rewrite, Merge, Expire, Cleanup) & Concurrent Snapshot Isolation

![Storage Lifecycle and Concurrent Isolation](docs/images/03-lifecycle-and-isolation.png)

*Full storage maintenance rewrites 1 delete-bearing file, merges 5 Parquet files down to 3, expires 19 old snapshots, and deletes 3 obsolete Parquet files. A pinned `READ_ONLY` reader stays isolated at snapshot 27 (296 rows) while the live writer commits +4 rows (300 rows) and hard-blocks writes on the read-only connection.*

### 4. Idempotent Replay, Credit Notes, Conflict Retry, Orphan GC & Partition Pruning

![Idempotent Replay, Conflict Retry, Orphan GC and Pruning](docs/images/04-replay-and-resilience.png)

*Re-delivering 10 committed rows skips all 10 with **USD 0.0000** drift; a late **-USD 125.5000** SLA credit note posts append-only without mutating closed `cycle-01`; `ExponentialBackoffRetryPolicy` recovers across 2 transient OCC conflicts; `ducklake_delete_orphaned_files` removes 1 untracked crashed-writer Parquet file; and `EXPLAIN ANALYZE` proves partition pruning (**5 → 2** files read).*

### 5. Enterprise 8-Scenario Scorecard & Operational Catalog Health

![Enterprise 8-Scenario Scorecard and Catalog Health](docs/images/05-scorecard-and-health.png)

*All eight enterprise scenarios pass with healthy catalog state: 14 active snapshots, 302 usage rows, **USD 18,138.7050** exact total spend, 5 Parquet data files, 0 delete files, 3 quarantined dead-letter rows, 1 credit adjustment row, and 4 team budgets.*

### 6. Live Empirical Benchmark Suite (`make benchmark`)

![DuckLake 1.1 Live Empirical Benchmark Suite](docs/images/06-benchmarks.png)

*Live measurements on DuckDB 2.0.1 + DuckLake 1.1: Data Inlining absorbs 50 micro-batches with **0** tiny Parquet files vs **50** files (84,249 bytes); `ducklake_merge_adjacent_files` cuts scan I/O from **50 → 1** file; partition pruning skips **5 of 6** files (**83.3%** I/O reduction); and SQL catalog lookups across **54** snapshots stay in single-digit milliseconds.*

### 7. Multi-Scale Micro-Batch Compaction & Inlining Trade-Off (5k / 25k / 50k Rows)

![Multi-Scale Micro-Batch Compaction and Inlining Trade-Off](docs/images/07-scale-compaction-inlining.png)

*Live `ducklake-finops e2e --deep-experiments` output across the **5,000**, **25,000**, and **50,000** row tiers (50 micro-batches each). Flushing the inlined rows and running `ducklake_merge_adjacent_files` compacts **50 → 1** Parquet file at every tier (**-98.0%** files), and the compacted table answers the aggregate query **1.19x**, **1.16x**, and **1.24x** faster. At the 1,000-row batch size, inlining adds ingest time (**679.8 → 1,100.8 ms**), so larger batches are better written straight to Parquet. Flush + merge takes **37.26 ms**, **87.16 ms**, and **156.59 ms**, and row parity passes at all three tiers (**3/3 equal**).*

### 8. Zero-Rewrite Schema Evolution, Time-Travel Parity & Single-Commit Credit Guard

![Zero-Rewrite Schema Evolution, Time-Travel Parity and Credit Guard](docs/images/08-schema-evolution-credit-guard.png)

*Live `ducklake-finops e2e --verify-schema-and-credit-guard` output. `ADD COLUMN cost_center` is a zero-rewrite change: the historical read `AT (VERSION => 3)` returns **1,000** rows without `cost_center` and **1** file untouched, while the latest snapshot (**5**) returns **1,250** rows (**250** tagged, **1,000** `NULL`) with identical prior-period spend of **USD 27,625.0000** (**EXACT PARITY**). The replay guard blocks **100 / 100** duplicate billing replays, and the **USD -125.5000** credit note is committed only once across 2 attempts (**2 attempts → 1 committed**), leaving an exact net ledger balance of **USD 13,687.0000** (**USD 13,812.5000 - USD 125.5000**, **PASS**).*

---

## Verified Experiment Results

| Scenario | Enterprise Capability Verified Live | Exact Verified Numbers | Status |
| --- | --- | --- | --- |
| **01 — Contracts, Quarantine & ACID** | Pre-commit validation, dead-letter routing, multi-table commit & `ROLLBACK` in `DECIMAL(18,4)` | `10` valid committed, **3** quarantined; `240 → 250` rows reconciled at **USD 15,262.5000**; corrupted batch rejected with **0** drift | **PASS** |
| **02 — Time Travel & CDF** | Reprice 6 GPU rows (+15%), delete 4 storage rows, insert 8 SQL rows; replay `AT (VERSION => 9)` & reconcile CDF | Baseline `250` rows (**USD 15,262.5000**) vs snapshot `12` (`254` rows, **USD 15,827.9300**); **24** CDF rows reconcile **USD +565.4300** to `0.0000` diff | **PASS** |
| **03 — Schema Evolution** | Zero-rewrite `ADD COLUMN billing_tag` + `RENAME TO cost_center` across historical/current snapshots | `v12`: **8** cols; `v13`: `billing_tag`; `v14/v15`: **9** cols (`cost_center`) with **254** legacy `NULL` rows + **12** tagged rows | **PASS** |
| **04 — Partitioning & Inlining** | `SET PARTITIONED BY (billing_cycle)`, `SET SORTED BY (team, event_id)`, 6 micro-batches inlined, then flushed | File count stayed flat at **3** during 6 micro-batches; flush wrote **30** sorted rows into **2** Hive partition directories (`5` files, `296` rows) | **PASS** |
| **05 — Storage Lifecycle & GC** | `rewrite_data_files` + `merge_adjacent_files` + `expire_snapshots` + `cleanup_old_files` | Rewrote **1** file, merged **5 → 3** files, expired **19** snapshots, deleted **3** old files; **0** delete files, **296** rows & **USD 17,642.9300** preserved | **PASS** |
| **06 — `READ_ONLY` Isolation** | Concurrent `READ_ONLY, SNAPSHOT_VERSION 27` reader alongside live writer commit on SQLite WAL | Pinned reader stayed at **296** rows (**USD 17,642.9300**) while writer & fresh reader saw **300** rows (**USD 18,089.3300**); `READ_ONLY` write blocked | **PASS** |
| **07 — Idempotent Replay & Credit Notes** | Export re-delivery no-op, append-only credit note for closed `cycle-01`, untagged fallback, `DECIMAL(18,4)` proof | **10/10** duplicates skipped (**USD 0.0000** drift); **-USD 125.5000** credit posted (**0** closed rows mutated); **2** rows routed to `cc-unallocated` | **PASS** |
| **08 — Retry, Orphan GC & Pruning** | `ExponentialBackoffRetryPolicy` OCC recovery, `ducklake_delete_orphaned_files`, `EXPLAIN ANALYZE` pruning proof | Recovered on attempt **3**; deleted **1** orphan Parquet file; `DUCKLAKE_SCAN` pruned **5 → 2** files read (**3** files skipped) for `cycle-05` | **PASS** |

---

## Verified Local Benchmarks and Trade-Offs

All numbers below come from live local runs of `make all` with DuckDB 2.0.1 and a SQLite WAL metadata catalog. File counts, byte sizes, row counts, and money totals are stable across runs. Millisecond timings and speedups change from run to run and from machine to machine, so treat them as indicative.

### Empirical Benchmark Suite (`make benchmark`)

| Benchmark | Workload | Verified result |
| --- | --- | --- |
| Data inlining | 50 micro-batches, 250 rows | Inlining on: **0** Parquet files. Inlining off: **50** Parquet files (84,249 bytes) |
| Compaction | 50 small Parquet files | `ducklake_merge_adjacent_files` reduces **50 -> 1** file, and the scan reads **50 -> 1** file |
| Partition pruning | 6 `billing_cycle` partitions | Filtered scan reads **1 of 6** files (5 of 6 partitions skipped, 83.3% fewer files read) |
| Catalog latency | 54 snapshots | Snapshot listing answered in single-digit milliseconds |

### Multi-Scale Micro-Batch Compaction (50 Micro-Batches per Tier)

| Scale Tier | Uncompacted Files | Uncompacted Bytes | Inlined + Compacted Files | Compacted Bytes | File Reduction | Rows Equal |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 5,000 rows (50 x 100) | 50 | 150,783 B | 1 | 45,707 B | 98.0% | Yes |
| 25,000 rows (50 x 500) | 50 | 261,183 B | 1 | 208,449 B | 98.0% | Yes |
| 50,000 rows (50 x 1,000) | 50 | 366,533 B | 1 | 411,769 B | 98.0% | Yes |

Across local runs, the compacted table answered the median aggregate query about 1.1x to 1.3x faster than the 50-file table.

### Zero-Rewrite Schema Evolution, Time-Travel Parity and Credit Guard

| Experiment | Verified Outcome |
| --- | --- |
| Schema evolution (`ADD COLUMN cost_center VARCHAR`) | Snapshot `3 -> 4`; prior Parquet files untouched (0 bytes rewritten); `AT (VERSION => 3)` returns 1,000 rows without `cost_center` and exact spend `$27,625.0000`; latest snapshot returns 1,250 rows (1,000 `NULL`, 250 populated) with identical prior spend `$27,625.0000`. |
| Idempotent replay and credit adjustment guard | 100/100 duplicate billing replays blocked; duplicate credit note (`adjustment_id = 9001`, `-$125.5000`) committed strictly once; exact `DECIMAL(18,4)` net ledger `$13,812.5000 - $125.5000 = $13,687.0000`. |

### Architectural Trade-Offs

- **SQL catalog vs file-based metadata logs (Iceberg / Delta):** Moving table metadata into SQL tables turns multi-table ACID commits and metadata lookups into ordinary SQL transactions, and concurrent commits are resolved by primary-key collisions on `ducklake_snapshot.snapshot_id` without rewriting Parquet files. The trade-off is a hard runtime dependency on a transactional SQL database (PostgreSQL 12+ for multi-writer production; SQLite is single-writer).
- **Inlining threshold tuning:** At 100 to 500 rows per batch, inlining plus flushing cuts both file count (98.0%) and storage bytes (about 20% to 70%). At 1,000 rows per batch, inlining into SQLite adds ingest time and the compacted table ends up slightly larger on disk (411,769 B vs 366,533 B), so larger batches should land directly as Parquet and rely on scheduled compaction.

---

## SOLID Architecture

| Principle | How It Is Applied | Exact Modules & Protocols |
| --- | --- | --- |
| **S — Single Responsibility** | One clear responsibility per package: typed config, immutable `Decimal` models, contracts, retry policy, data synthesis, DuckLake catalog, one file per scenario, orchestration, logging, reporting, and wiring | `config.py`, `domain/models.py`, `contracts/validator.py`, `catalog/retry.py`, `catalog/ducklake_store.py`, `scenarios/*.py`, `runner.py`, `observability/logging.py`, `reporting/*.py`, `container.py` |
| **O — Open/Closed** | Adding a new verification scenario or retry strategy requires only implementing a `Protocol` and registering it in `container.py` — zero changes to `LedgerBenchmarkRunner` | `Scenario` and `RetryPolicy` protocols in `domain/protocols.py`, proven by `_CustomExtensionScenario` in `tests/test_runner_and_solid.py` |
| **L — Liskov Substitution** | Concrete and test-double catalogs substitute cleanly behind narrow protocols without breaking runner invariants | `DuckLakeStore` and `_StubCatalog` in `tests/test_runner_and_solid.py` |
| **I — Interface Segregation** | Storage operations are split into narrow, purpose-built protocols so each scenario imports only the exact methods it calls | `LakehouseCatalog`, `TransactionalWriter`, `TimeTravelReader`, `SchemaManager`, `InliningManager`, `LifecycleManager`, `IsolationVerifier`, `ReplayAdjustmentManager`, `ResiliencePruningVerifier` |
| **D — Dependency Inversion** | High-level orchestration and scenarios depend strictly on `typing.Protocol` abstractions; concrete wiring lives solely in `container.py` | `runner.py` & `scenarios/*.py` depend only on `domain/protocols.py` |

---

## Budget and Compute Requirements

| Resource | Local Run | Production Reference (PostgreSQL + S3) |
| --- | --- | --- |
| Compute | Laptop or Linux workstation (1+ CPU, 512 MB RAM) | Stateless container workers (2 vCPU, 2 to 4 GB RAM) |
| Metadata catalog | Embedded SQLite WAL | Managed PostgreSQL (HA primary + standby) |
| Data storage | Local Parquet files (under 5 MB) | S3 / GCS / MinIO encrypted Parquet buckets |
| Paid API keys | None | None |
| Cost | **USD 0** | Infrastructure cost only |

---

## Repository Structure

```text
.
├── .github/FUNDING.yml              GitHub Sponsors and Buy Me a Coffee links
├── .gitignore                       Ignored local environments, outputs, and caches
├── README.md                        This guide
├── Dockerfile                       Container image for the ledger CLI
├── docker-compose.yml               SQLite service and optional PostgreSQL 16 profile
├── Makefile                         Local setup, run, benchmark, test, and clean targets
├── pyproject.toml                   Project metadata and dependencies
├── scripts/
│   └── run_all.py                   Single-command end-to-end runner
├── docs/
│   ├── benchmarks.md                Empirical benchmark details
│   ├── enterprise-architecture.md   PostgreSQL + S3/GCS production blueprint
│   ├── production-pitfalls.md       Pitfall-to-mitigation matrix
│   ├── research-notes.md            DuckLake, Iceberg, and Delta comparison notes
│   └── images/                      Eight terminal snapshots from live runs
│       ├── 01-acid-and-time-travel.png
│       ├── 02-schema-and-inlining.png
│       ├── 03-lifecycle-and-isolation.png
│       ├── 04-replay-and-resilience.png
│       ├── 05-scorecard-and-health.png
│       ├── 06-benchmarks.png
│       ├── 07-scale-compaction-inlining.png
│       └── 08-schema-evolution-credit-guard.png
├── src/ducklake_finops/
│   ├── cli.py                       ducklake-finops command-line entry point
│   ├── config.py                    Typed configuration
│   ├── container.py                 Composition root
│   ├── e2e.py                       End-to-end orchestration and summary
│   ├── runner.py                    Scenario runner
│   ├── benchmarks/                  Empirical benchmark suite and scale experiments
│   ├── catalog/                     DuckLake store and retry policy
│   ├── contracts/                   Pre-commit contract validator
│   ├── data/                        Synthetic FinOps generator
│   ├── domain/                      Immutable models and Protocol interfaces
│   ├── observability/               Structured JSON logging
│   ├── reporting/                   Console renderer and manifest exporter
│   └── scenarios/                   One module per enterprise scenario (01 to 08)
└── tests/                           Unit, scenario, benchmark, and end-to-end tests
```

## Further Documentation

- [`docs/benchmarks.md`](docs/benchmarks.md): repeatable empirical benchmark results (data inlining, compaction, partition pruning, and catalog latency).
- [`docs/production-pitfalls.md`](docs/production-pitfalls.md): real-world DuckLake and FinOps pitfalls mapped to live-verified mitigations.
- [`docs/enterprise-architecture.md`](docs/enterprise-architecture.md): PostgreSQL + S3/GCS topology, configuration reference, concurrency model, maintenance cadence, encryption boundaries, and runbooks.
- [`docs/research-notes.md`](docs/research-notes.md): DuckLake 1.1 vs. Apache Iceberg v3 vs. Delta Lake 4.0 comparison, engine interoperability matrix, and catalog backend analysis.

---

## Local Troubleshooting and Cleanup

| Issue | What to do |
| --- | --- |
| Start from a clean state | `make clean` removes `.artifacts/` (catalogs, Parquet files, manifests) and tool caches |
| Leftover catalog or lock from an interrupted run | `make clean`, then run again; each run rebuilds its own catalog under `.artifacts/` |
| `ducklake-finops: command not found` | Activate the environment (`source .venv/bin/activate`) or call `.venv/bin/ducklake-finops` |
| `make setup` cannot find `uv` | Use the `python3 -m venv` and `pip` steps above |
| Docker PostgreSQL profile fails on port 5432 | Another PostgreSQL is using 5432; stop it or change the host port in `docker-compose.yml` |
| Remove Docker state | `docker compose --profile postgres down -v` |

---

## Support

If this project helps you, you can support the work on [Buy Me a Coffee](https://buymeacoffee.com/santoshshin) or through [GitHub Sponsors](https://github.com/sponsors/santoshshinde2012).
