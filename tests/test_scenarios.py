from __future__ import annotations

from pathlib import Path

from ducklake_finops.container import ApplicationContainer


def test_all_four_scenarios_pass_in_sequence(tmp_path: Path) -> None:
    container = ApplicationContainer(work_dir=tmp_path / "lakehouse", reset=True)
    try:
        report = container.runner.execute()
        assert report.all_passed is True
        assert len(report.results) == 4
        assert [r.scenario_id for r in report.results] == [
            "01-acid-rollback",
            "02-time-travel-cdf",
            "03-schema-evolution",
            "04-metadata-compaction",
        ]
        assert report.final_usage_stats.row_count == 296
        assert report.final_usage_stats.file_count <= 2
        assert report.final_budget_rows == 4
    finally:
        container.close()
