from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from ducklake_finops.domain.models import BenchmarkReport


class JsonReportExporter:
    """Exports a BenchmarkReport to deterministic JSON."""

    def export(self, report: BenchmarkReport, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        payload = asdict(report)
        payload["all_passed"] = report.all_passed
        output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return output_path
