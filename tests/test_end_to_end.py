from __future__ import annotations

import json
from pathlib import Path

from ducklake_finops.cli import main


def test_cli_run_health_maintain_and_verify_end_to_end(tmp_path: Path) -> None:
    work_dir = tmp_path / "lake"
    manifest_out = tmp_path / "run_manifest.json"

    assert (
        main(
            ["run", "--work-dir", str(work_dir), "--manifest-out", str(manifest_out), "--json-logs"]
        )
        == 0
    )
    payload = json.loads(manifest_out.read_text(encoding="utf-8"))
    assert payload["all_passed"] is True
    assert len(payload["benchmark"]["results"]) == 8
    assert payload["health"]["healthy"] is True

    assert main(["health", "--work-dir", str(work_dir)]) == 0
    assert main(["maintain", "--work-dir", str(work_dir), "--keep-snapshots", "4"]) == 0
    assert main(["verify", "--work-dir", str(work_dir), "--manifest-out", str(manifest_out)]) == 0


def test_cli_snapshot_renders_five_pngs(tmp_path: Path) -> None:
    work_dir = tmp_path / "lake"
    out_dir = tmp_path / "images"
    manifest_out = tmp_path / "run_manifest.json"
    exit_code = main(
        [
            "snapshot",
            "--work-dir",
            str(work_dir),
            "--output-dir",
            str(out_dir),
            "--manifest-out",
            str(manifest_out),
        ]
    )
    assert exit_code == 0
    expected = [
        out_dir / "01-acid-and-time-travel.png",
        out_dir / "02-schema-and-inlining.png",
        out_dir / "03-lifecycle-and-isolation.png",
        out_dir / "04-replay-and-resilience.png",
        out_dir / "05-scorecard-and-health.png",
    ]
    for path in expected:
        assert path.exists()
        assert path.stat().st_size > 10_000


def test_cli_e2e_runs_all_stages_and_writes_summary(tmp_path: Path) -> None:
    work_dir = tmp_path / "artifacts" / "lakehouse"
    summary_out = tmp_path / "artifacts" / "e2e_summary.json"
    exit_code = main(
        [
            "e2e",
            "--work-dir",
            str(work_dir),
            "--tiers",
            "100,200",
            "--batches",
            "5",
            "--summary-out",
            str(summary_out),
        ]
    )
    assert exit_code == 0
    payload = json.loads(summary_out.read_text(encoding="utf-8"))
    assert payload["all_passed"] is True
    assert payload["scenarios_passed"] == payload["scenarios_total"] == 8
    assert payload["catalog_healthy"] is True
    assert payload["scale_tiers_verified"] == 2
    assert payload["schema_evolution_parity"] is True
    assert payload["idempotent_credit_guard_passed"] is True
