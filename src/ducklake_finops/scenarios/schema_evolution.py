from __future__ import annotations

from ducklake_finops.data.generator import COST_CENTERS
from ducklake_finops.domain.models import ScenarioResult
from ducklake_finops.domain.protocols import (
    LakehouseCatalog,
    LedgerDataGenerator,
    SchemaManager,
)


class SchemaEvolutionScenario:
    """Scenario 3: Zero-rewrite ADD COLUMN + RENAME COLUMN schema evolution."""

    scenario_id = "03-schema-evolution"
    title = "Zero-Rewrite Schema Evolution (ADD + RENAME)"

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

        v_add, v_rename = self._schema_mgr.add_and_rename_cost_center_column()
        tagged_batch = self._generator.generate_batch_events(
            start_id=601,
            count=12,
            service="compute",
            billing_cycle="cycle-05",
        )
        v_after = self._schema_mgr.insert_tagged_events(tagged_batch, COST_CENTERS)

        cols_historical = self._schema_mgr.columns_at_version(v_before)
        cols_after_add = self._schema_mgr.columns_at_version(v_add)
        cols_current = self._schema_mgr.current_columns()
        null_count, tagged_count = self._schema_mgr.count_null_and_tagged_cost_centers()

        passed = (
            len(cols_before) == 8
            and cols_historical == cols_before
            and "billing_tag" in cols_after_add
            and "cost_center" in cols_current
            and "billing_tag" not in cols_current
            and len(cols_current) == 9
            and null_count == rows_before
            and tagged_count == 12
        )

        return ScenarioResult(
            scenario_id=self.scenario_id,
            title=self.title,
            passed=passed,
            summary=(
                "Executed zero-rewrite ADD COLUMN billing_tag then RENAME TO cost_center; "
                f"v{v_before}: 8 cols, v{v_add}: billing_tag, v{v_after}: cost_center."
            ),
            metrics={
                "pre_evolution_snapshot": v_before,
                "add_column_snapshot": v_add,
                "rename_column_snapshot": v_rename,
                "historical_columns": len(cols_historical),
                "current_columns": len(cols_current),
                "legacy_null_rows": null_count,
                "tagged_new_rows": tagged_count,
            },
            details=(
                f"Snapshot {v_before} retains 8 original columns with zero Parquet rewrites.",
                f"Snapshot {v_add} adds billing_tag; snapshot {v_rename} renames to cost_center.",
                f"Current table seamlessly unions {null_count} legacy NULL rows "
                f"with {tagged_count} newly tagged rows.",
            ),
        )
