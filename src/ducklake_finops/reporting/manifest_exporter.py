from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from ducklake_finops.domain.models import BenchmarkReport, HealthReport


class ManifestExporter:
    """Exports machine-readable audit manifests (run_manifest.json)."""

    def export(
        self,
        report: BenchmarkReport,
        health: HealthReport,
        output_path: Path,
    ) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": "1.0",
            "correlation_id": report.correlation_id,
            "all_passed": report.all_passed,
            "benchmark": asdict(report),
            "health": asdict(health),
        }
        output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return output_path
