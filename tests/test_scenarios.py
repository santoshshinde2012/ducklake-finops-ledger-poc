from __future__ import annotations

from pathlib import Path

from ducklake_finops.config import LedgerConfig
from ducklake_finops.container import ApplicationContainer


def test_all_six_enterprise_scenarios_pass_in_sequence(tmp_path: Path) -> None:
    cfg = LedgerConfig(work_dir=tmp_path / "lakehouse")
    container = ApplicationContainer(config=cfg, reset=True)
    try:
        report = container.runner.execute()
        assert report.all_passed is True
        assert len(report.results) == 6
        assert [r.scenario_id for r in report.results] == [
            "01-acid-rollback",
            "02-time-travel-cdf",
            "03-schema-evolution",
            "04-partitioning-and-inlining",
            "05-compaction-and-lifecycle",
            "06-isolation-and-concurrency",
        ]
        assert report.final_usage_stats.row_count == 300
        assert report.final_quarantined_rows == 3
        assert report.final_budget_rows == 4
    finally:
        container.close()
