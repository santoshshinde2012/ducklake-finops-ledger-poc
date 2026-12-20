from __future__ import annotations

import json
from pathlib import Path

from ducklake_finops.cli import main


def test_cli_run_exports_valid_json(tmp_path: Path) -> None:
    work_dir = tmp_path / "lake"
    json_out = tmp_path / "results.json"
    exit_code = main(["run", "--work-dir", str(work_dir), "--json-out", str(json_out)])
    assert exit_code == 0
    assert json_out.exists()
    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert payload["all_passed"] is True
    assert len(payload["results"]) == 4
    assert payload["final_usage_stats"]["row_count"] == 296


def test_cli_snapshot_renders_three_pngs(tmp_path: Path) -> None:
    work_dir = tmp_path / "lake"
    out_dir = tmp_path / "images"
    json_out = tmp_path / "results.json"
    exit_code = main(
        [
            "snapshot",
            "--work-dir",
            str(work_dir),
            "--output-dir",
            str(out_dir),
            "--json-out",
            str(json_out),
        ]
    )
    assert exit_code == 0
    expected = [
        out_dir / "01-acid-and-time-travel.png",
        out_dir / "02-schema-and-compaction.png",
        out_dir / "03-catalog-summary.png",
    ]
    for path in expected:
        assert path.exists()
        assert path.stat().st_size > 10_000
