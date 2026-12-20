from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest

from ducklake_finops.catalog.ducklake_store import DuckLakeStore
from ducklake_finops.catalog.retry import ExponentialBackoffRetryPolicy
from ducklake_finops.config import LedgerConfig
from ducklake_finops.data.generator import COST_CENTERS, SyntheticFinOpsGenerator
from ducklake_finops.domain.models import BillingAdjustment, QuarantinedEvent, UsageEvent


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[DuckLakeStore]:
    cfg = LedgerConfig(work_dir=tmp_path / "lake")
    s = DuckLakeStore(config=cfg)
    gen = SyntheticFinOpsGenerator()
    s.initialize(gen.generate_initial_budgets(), gen.generate_initial_events(count=40))
    yield s
    s.close()


def test_initialize_loads_rows_and_health_check_passes(store: DuckLakeStore) -> None:
    assert store.count_usage_rows() == 40
    assert len(store.existing_event_ids()) == 40
    health = store.health_check()
    assert health.healthy is True
    assert health.catalog_backend == "sqlite"
    assert health.usage_rows == 40
    assert health.budget_rows == 4
    assert isinstance(health.total_spend_usd, Decimal)


def test_quarantine_and_atomic_rollback(store: DuckLakeStore) -> None:
    store.record_quarantined_events(
        [
            QuarantinedEvent(
                999, "bad-team", "compute", Decimal("10.0000"), "UNKNOWN_TEAM", "invalid"
            )
        ]
    )
    assert store.count_quarantined_rows() == 1

    rows_before = store.count_usage_rows()
    cost_before = store.total_usage_cost()
    bad_neg = [
        UsageEvent(
            901,
            "platform",
            "compute",
            "us-east",
            Decimal("5.0000"),
            Decimal("-10.0000"),
            Decimal("-50.0000"),
            "cycle-04",
        )
    ]
    assert store.attempt_atomic_batch_with_validation(bad_neg) is False
    assert store.count_usage_rows() == rows_before
    assert store.total_usage_cost() == cost_before

    bad_cap = [
        UsageEvent(
            902,
            "product-api",
            "gpu-training",
            "us-east",
            Decimal("50000.0000"),
            Decimal("4.8000"),
            Decimal("240000.0000"),
            "cycle-04",
        )
    ]
    assert store.attempt_atomic_batch_with_validation(bad_cap) is False
    assert store.count_usage_rows() == rows_before


def test_time_travel_and_change_data_feed(store: DuckLakeStore) -> None:
    gen = SyntheticFinOpsGenerator()
    v_base = store.current_snapshot_id()
    base_rows, base_cost = store.query_snapshot_summary(v_base)

    late = gen.generate_batch_events(
        start_id=301, count=3, service="managed-sql", billing_cycle="cycle-04"
    )
    v_after = store.apply_billing_adjustments("gpu-training", Decimal("1.15"), 2, late)

    assert store.query_snapshot_summary(v_base) == (base_rows, base_cost)
    assert store.query_snapshot_summary(v_after)[0] == base_rows - 2 + 3
    changes = store.read_table_changes(v_base + 1, v_after)
    types = [c.change_type for c in changes]
    assert types.count("update_preimage") == 6
    assert types.count("update_postimage") == 6
    assert types.count("delete") == 2
    assert types.count("insert") == 3


def test_schema_inlining_lifecycle_isolation_replay_and_pruning(store: DuckLakeStore) -> None:
    gen = SyntheticFinOpsGenerator()
    v_before = store.current_snapshot_id()
    v_add, v_rename = store.add_and_rename_cost_center_column()
    assert v_rename > v_add > v_before
    assert "billing_tag" in store.columns_at_version(v_add)
    assert "cost_center" in store.current_columns()

    store.configure_partitioning_and_sorting()
    batches = [
        gen.generate_batch_events(
            start_id=501 + idx * 4,
            count=4,
            service="compute",
            billing_cycle="cycle-05" if idx < 2 else "cycle-06",
        )
        for idx in range(4)
    ]
    files_before, files_during = store.append_inlined_micro_batches(batches, COST_CENTERS)
    assert files_during == files_before
    assert store.flush_inlined_data() == 16
    assert store.count_partition_directories() >= 2

    lifecycle = store.run_full_storage_lifecycle(keep_recent_snapshots=4)
    assert lifecycle.delete_files_after == 0
    assert lifecycle.rows_preserved == 56

    extra = gen.generate_batch_events(
        start_id=801, count=3, service="gpu-training", billing_cycle="cycle-06"
    )
    iso = store.verify_concurrent_snapshot_isolation(extra, COST_CENTERS)
    assert iso.pinned_rows_before_write == iso.pinned_rows_after_write == 56
    assert iso.writer_rows_after_commit == iso.fresh_reader_rows == 59
    assert iso.read_only_write_blocked is True

    replay = store.verify_idempotent_replay_and_adjustment(
        replay_events=extra,
        adjustment=BillingAdjustment(
            1, 3, "ml-infra", "gpu-training", Decimal("-50.2500"), "cycle-01", "cycle-06", "credit"
        ),
        untagged_events=gen.generate_batch_events(
            start_id=901, count=2, service="compute", billing_cycle="cycle-06"
        ),
    )
    assert replay.duplicate_rows_skipped == 3
    assert replay.spend_drift_on_replay_usd == Decimal("0.0000")
    assert replay.closed_cycle_rows_mutated == 0
    assert replay.budget_delta_applied_usd == Decimal("-50.2500")
    assert replay.exact_decimal_check_passed is True
    assert replay.unallocated_fallback_rows == 2

    res = store.verify_conflict_retry_orphan_gc_and_pruning(
        retry_policy=ExponentialBackoffRetryPolicy(base_delay_ms=1.0),
        pruned_cycle="cycle-05",
    )
    assert res.retry_recovered is True
    assert res.orphan_files_deleted == 1
    assert res.full_scan_files_read > res.pruned_scan_files_read >= 1


def test_table_file_stats_raises_on_unknown_table(store: DuckLakeStore) -> None:
    with pytest.raises(KeyError, match="Table not found"):
        store.table_file_stats("does_not_exist")
