from __future__ import annotations

from pathlib import Path

import pytest

from ducklake_finops.catalog.ducklake_store import DuckLakeStore
from ducklake_finops.data.generator import COST_CENTERS, SyntheticFinOpsGenerator
from ducklake_finops.domain.models import UsageEvent


@pytest.fixture()
def store(tmp_path: Path) -> DuckLakeStore:
    s = DuckLakeStore(
        metadata_path=tmp_path / "test.ducklake",
        data_path=tmp_path / "parquet",
    )
    gen = SyntheticFinOpsGenerator()
    s.initialize(gen.generate_initial_budgets(), gen.generate_initial_events(count=40))
    yield s
    s.close()


def test_initialize_loads_rows_and_reconciles_budgets(store: DuckLakeStore) -> None:
    assert store.count_usage_rows() == 40
    total_cost = store.total_usage_cost()
    budget_sum = round(sum(b.allocated_spend_usd for b in store.get_team_budgets()), 2)
    assert abs(total_cost - budget_sum) < 0.05
    assert len(store.list_snapshots()) >= 2


def test_atomic_commit_advances_single_snapshot(store: DuckLakeStore) -> None:
    gen = SyntheticFinOpsGenerator()
    snap_before = store.current_snapshot_id()
    batch = gen.generate_batch_events(
        start_id=101, count=4, service="compute", billing_cycle="cycle-04"
    )
    snap_after = store.commit_usage_and_budget_batch(batch)
    assert snap_after == snap_before + 1
    assert store.count_usage_rows() == 44


def test_rollback_rejects_negative_cost_and_budget_cap_breach(store: DuckLakeStore) -> None:
    rows_before = store.count_usage_rows()
    cost_before = store.total_usage_cost()

    bad_negative = [
        UsageEvent(901, "platform", "compute", "us-east", 5.0, -10.0, -50.0, "cycle-04")
    ]
    assert store.attempt_atomic_batch_with_validation(bad_negative) is False
    assert store.count_usage_rows() == rows_before
    assert store.total_usage_cost() == cost_before

    bad_over_cap = [
        UsageEvent(
            902, "product-api", "gpu-training", "us-east", 50000.0, 4.80, 240000.0, "cycle-04"
        )
    ]
    assert store.attempt_atomic_batch_with_validation(bad_over_cap) is False
    assert store.count_usage_rows() == rows_before
    assert store.total_usage_cost() == cost_before


def test_time_travel_and_change_data_feed(store: DuckLakeStore) -> None:
    gen = SyntheticFinOpsGenerator()
    v_base = store.current_snapshot_id()
    base_rows, base_cost = store.query_snapshot_summary(v_base)

    late = gen.generate_batch_events(
        start_id=301, count=3, service="managed-sql", billing_cycle="cycle-04"
    )
    v_after = store.apply_billing_adjustments("gpu-training", 1.15, 2, late)

    assert store.query_snapshot_summary(v_base) == (base_rows, base_cost)
    assert store.query_snapshot_summary(v_after)[0] == base_rows - 2 + 3

    changes = store.read_table_changes(v_base + 1, v_after)
    types = [c.change_type for c in changes]
    assert types.count("update_preimage") == 6
    assert types.count("update_postimage") == 6
    assert types.count("delete") == 2
    assert types.count("insert") == 3


def test_zero_rewrite_schema_evolution(store: DuckLakeStore) -> None:
    gen = SyntheticFinOpsGenerator()
    v_before = store.current_snapshot_id()
    store.add_cost_center_column()
    batch = gen.generate_batch_events(
        start_id=401, count=4, service="compute", billing_cycle="cycle-05"
    )
    store.insert_tagged_events(batch, COST_CENTERS)

    assert "cost_center" not in store.columns_at_version(v_before)
    assert "cost_center" in store.current_columns()
    null_rows, tagged_rows = store.count_null_and_tagged_cost_centers()
    assert null_rows == 40
    assert tagged_rows == 4


def test_compaction_reduces_parquet_file_count(store: DuckLakeStore) -> None:
    gen = SyntheticFinOpsGenerator()
    store.add_cost_center_column()
    batches = [
        gen.generate_batch_events(
            start_id=501 + idx * 3, count=3, service="compute", billing_cycle="cycle-05"
        )
        for idx in range(5)
    ]
    store.append_micro_batches(batches, COST_CENTERS)
    before = store.table_file_stats("usage_events")
    store.merge_adjacent_files()
    after = store.table_file_stats("usage_events")

    assert before.file_count > after.file_count
    assert before.row_count == after.row_count
    assert before.total_cost_usd == after.total_cost_usd


def test_table_file_stats_raises_on_unknown_table(store: DuckLakeStore) -> None:
    with pytest.raises(KeyError, match="Table not found"):
        store.table_file_stats("does_not_exist")
