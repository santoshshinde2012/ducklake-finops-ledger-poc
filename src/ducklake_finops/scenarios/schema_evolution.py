from __future__ import annotations

from ducklake_finops.data.generator import COST_CENTERS
from ducklake_finops.domain.models import ScenarioResult
from ducklake_finops.domain.protocols import (
    LakehouseCatalog,
    LedgerDataGenerator,
    SchemaManager,
)


class SchemaEvolutionScenario:
    """Scenario 3: Zero-rewrite schema evolution across old and new Parquet files."""

    scenario_id = "03-schema-evolution"
    title = "Zero-Rewrite Schema Evolution"

    def __init__(
        self,
        catalog: LakehouseCatalog,
        schema_mgr: SchemaManager,
        generator: LedgerDataGenerator,
    ) -> None:
        self._catalog = catalog
        self._schema_mgr = schema_mgr
        self._generator = generator

    def run(self) -> ScenarioResult:
        v_before = self._catalog.current_snapshot_id()
        rows_before = self._catalog.count_usage_rows()
        cols_before = self._schema_mgr.columns_at_version(v_before)

        v_alter = self._schema_mgr.add_cost_center_column()
        tagged_batch = self._generator.generate_batch_events(
            start_id=601,
            count=12,
            service="compute",
            billing_cycle="cycle-05",
        )
        v_after = self._schema_mgr.insert_tagged_events(tagged_batch, COST_CENTERS)

        cols_historical = self._schema_mgr.columns_at_version(v_before)
        cols_current = self._schema_mgr.current_columns()
        null_count, tagged_count = self._schema_mgr.count_null_and_tagged_cost_centers()

        passed = (
            len(cols_before) == 8
            and cols_historical == cols_before
            and "cost_center" not in cols_historical
            and len(cols_current) == 9
            and "cost_center" in cols_current
            and null_count == rows_before
            and tagged_count == 12
        )

        return ScenarioResult(
            scenario_id=self.scenario_id,
            title=self.title,
            passed=passed,
            summary=(
                "Added cost_center column without rewriting historical Parquet files; "
                f"v{v_before} retains 8 columns while v{v_after} reads 9 columns seamlessly."
            ),
            metrics={
                "pre_evolution_snapshot": v_before,
                "alter_snapshot": v_alter,
                "post_evolution_snapshot": v_after,
                "historical_columns": len(cols_historical),
                "current_columns": len(cols_current),
                "legacy_null_rows": null_count,
                "tagged_new_rows": tagged_count,
            },
            details=(
                f"Snapshot {v_before} still reports "
                f"{len(cols_historical)} columns (no cost_center).",
                f"Snapshot {v_after} reports {len(cols_current)} columns with "
                f"{null_count} legacy NULL rows and {tagged_count} tagged rows.",
                "Existing Parquet files remained untouched; "
                "metadata schema version advanced in SQL.",
            ),
        )
