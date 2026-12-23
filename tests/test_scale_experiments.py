from __future__ import annotations

from pathlib import Path

from ducklake_finops.benchmarks.scale_experiments import (
    DeepExperimentSuite,
    IdempotentCreditGuardExperiment,
    SchemaTimeTravelParityExperiment,
)


def test_schema_evolution_and_time_travel_parity(tmp_path: Path) -> None:
    res = SchemaTimeTravelParityExperiment(
        work_dir=tmp_path / "schema_parity",
        initial_rows=300,
        new_rows=75,
    ).run()
    assert res.prior_file_count >= 1
    assert res.prior_files_untouched is True
    assert res.historical_row_count == 300
    assert res.latest_row_count == 375
    assert res.historical_has_cost_center is False
    assert res.latest_null_cost_center_rows == 300
    assert res.latest_populated_cost_center_rows == 75
    assert res.spend_parity_exact is True


def test_idempotent_credit_adjustment_and_double_billing_guard(tmp_path: Path) -> None:
    res = IdempotentCreditGuardExperiment(
        work_dir=tmp_path / "credit_guard",
        initial_rows=200,
        replay_rows=50,
    ).run()
    assert res.duplicate_rows_blocked == 50
    assert res.final_event_rows == 200
    assert res.credit_rows_committed == 1
    assert res.exact_decimal_parity is True


def test_deep_experiment_suite_small_scale(tmp_path: Path) -> None:
    json_out = tmp_path / "deep_report.json"
    report = DeepExperimentSuite(
        work_dir=tmp_path / "deep_suite",
        scale_tiers=(500, 1000),
        batch_count=10,
    ).run_all(json_out=json_out)

    assert json_out.exists()
    assert len(report.scale_tiers) == 2
    for tier in report.scale_tiers:
        assert tier.uncompacted_files == 10
        assert tier.compacted_files < tier.uncompacted_files
        assert tier.file_reduction_pct >= 80.0
        assert tier.rows_verified_equal is True
    assert report.schema_parity.spend_parity_exact is True
    assert report.credit_guard.exact_decimal_parity is True
