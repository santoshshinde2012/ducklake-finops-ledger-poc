from __future__ import annotations

import shutil
from pathlib import Path

from ducklake_finops.catalog.ducklake_store import DuckLakeStore
from ducklake_finops.data.generator import SyntheticFinOpsGenerator
from ducklake_finops.reporting.console_renderer import RichConsoleRenderer
from ducklake_finops.reporting.json_exporter import JsonReportExporter
from ducklake_finops.runner import LedgerBenchmarkRunner
from ducklake_finops.scenarios.acid_rollback import AcidRollbackScenario
from ducklake_finops.scenarios.compaction import MetadataCompactionScenario
from ducklake_finops.scenarios.schema_evolution import SchemaEvolutionScenario
from ducklake_finops.scenarios.time_travel_cdf import TimeTravelCdfScenario


class ApplicationContainer:
    """Composition root wiring concrete implementations to narrow protocols."""

    def __init__(self, work_dir: Path, reset: bool = True) -> None:
        self._work_dir = work_dir
        if reset and work_dir.exists():
            shutil.rmtree(work_dir)
        work_dir.mkdir(parents=True, exist_ok=True)

        self.store = DuckLakeStore(
            metadata_path=work_dir / "finops_catalog.ducklake",
            data_path=work_dir / "parquet_data",
        )
        self.generator = SyntheticFinOpsGenerator()
        self.renderer = RichConsoleRenderer()
        self.json_exporter = JsonReportExporter()

        scenarios = (
            AcidRollbackScenario(
                catalog=self.store,
                writer=self.store,
                generator=self.generator,
            ),
            TimeTravelCdfScenario(
                catalog=self.store,
                reader=self.store,
                generator=self.generator,
            ),
            SchemaEvolutionScenario(
                catalog=self.store,
                schema_mgr=self.store,
                generator=self.generator,
            ),
            MetadataCompactionScenario(
                catalog=self.store,
                compaction=self.store,
                generator=self.generator,
            ),
        )
        self.runner = LedgerBenchmarkRunner(
            catalog=self.store,
            compaction=self.store,
            generator=self.generator,
            scenarios=scenarios,
        )

    def close(self) -> None:
        self.store.close()
