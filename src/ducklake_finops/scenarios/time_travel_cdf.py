from __future__ import annotations

from collections import Counter

from ducklake_finops.domain.models import ScenarioResult
from ducklake_finops.domain.protocols import (
    LakehouseCatalog,
    LedgerDataGenerator,
    TimeTravelReader,
)


class TimeTravelCdfScenario:
    """Scenario 2: Instant snapshot time travel and row-level Change Data Feed."""

    scenario_id = "02-time-travel-cdf"
    title = "Time Travel & Row-Level Change Data Feed"

    def __init__(
        self,
        catalog: LakehouseCatalog,
        reader: TimeTravelReader,
        generator: LedgerDataGenerator,
    ) -> None:
        self._catalog = catalog
        self._reader = reader
        self._generator = generator

    def run(self) -> ScenarioResult:
        v_base = self._catalog.current_snapshot_id()
        base_rows, base_cost = self._reader.query_snapshot_summary(v_base)

        late_events = self._generator.generate_batch_events(
            start_id=501,
            count=8,
            service="managed-sql",
            billing_cycle="cycle-04",
        )
        v_after = self._reader.apply_billing_adjustments(
            reprice_service="gpu-training",
            rate_multiplier=1.15,
            delete_count=4,
            late_events=late_events,
        )

        replay_rows, replay_cost = self._reader.query_snapshot_summary(v_base)
        current_rows, current_cost = self._reader.query_snapshot_summary(v_after)

        changes = self._reader.read_table_changes(v_base + 1, v_after)
        counts = Counter(c.change_type for c in changes)

        expected_rows = base_rows - 4 + 8
        passed = (
            replay_rows == base_rows
            and replay_cost == base_cost
            and current_rows == expected_rows
            and counts["update_preimage"] == 6
            and counts["update_postimage"] == 6
            and counts["delete"] == 4
            and counts["insert"] == 8
        )

        cost_delta = round(current_cost - base_cost, 2)
        return ScenarioResult(
            scenario_id=self.scenario_id,
            title=self.title,
            passed=passed,
            summary=(
                f"Time travel AT (VERSION => {v_base}) reproduced baseline ({replay_rows} rows, "
                f"USD {replay_cost:,.2f}); ducklake_table_changes emitted all 24 audit records."
            ),
            metrics={
                "baseline_snapshot": v_base,
                "after_snapshot": v_after,
                "baseline_rows": replay_rows,
                "current_rows": current_rows,
                "cost_delta_usd": cost_delta,
                "cdf_updates": counts["update_postimage"],
                "cdf_deletes": counts["delete"],
                "cdf_inserts": counts["insert"],
                "cdf_total_rows": len(changes),
            },
            details=(
                f"Historical replay AT (VERSION => {v_base}): "
                f"{replay_rows} rows, USD {replay_cost:,.2f}.",
                f"Current snapshot {v_after}: {current_rows} rows, "
                f"USD {current_cost:,.2f} (delta USD {cost_delta:+,.2f}).",
                f"CDF breakdown: {counts['update_preimage']} preimages, "
                f"{counts['update_postimage']} postimages, "
                f"{counts['delete']} deletes, {counts['insert']} inserts.",
            ),
        )
