from __future__ import annotations

import json
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from ducklake_finops.domain.models import BenchmarkReport, HealthReport


def _json_default(obj: Any) -> str:
    if isinstance(obj, Decimal):
        return f"{obj:.4f}"
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


class ManifestExporter:
    """Exports machine-readable audit manifests (run_manifest.json) preserving Decimal precision."""

    def export(
        self,
        report: BenchmarkReport,
        health: HealthReport,
        output_path: Path,
    ) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": "1.1",
            "correlation_id": report.correlation_id,
            "all_passed": report.all_passed,
            "benchmark": asdict(report),
            "health": asdict(health),
        }
        output_path.write_text(
            json.dumps(payload, indent=2, default=_json_default) + "\n",
            encoding="utf-8",
        )
        return output_path
