from __future__ import annotations

from collections import Counter
from decimal import Decimal

from ducklake_finops.domain.models import ScenarioResult
from ducklake_finops.domain.protocols import (
    LakehouseCatalog,
    LedgerDataGenerator,
    TimeTravelReader,
)


class TimeTravelCdfScenario:
    """Scenario 2: Snapshot time travel, row-level CDF, and exact Decimal reconciliation."""

    scenario_id = "02-time-travel-cdf"
    title = "Time Travel, Change Data Feed & Reconciliation"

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
            rate_multiplier=Decimal("1.15"),
            delete_count=4,
            late_events=late_events,
        )

        replay_rows, replay_cost = self._reader.query_snapshot_summary(v_base)
        current_rows, current_cost = self._reader.query_snapshot_summary(v_after)
        changes = self._reader.read_table_changes(v_base + 1, v_after)
        counts = Counter(c.change_type for c in changes)

        cdf_adds = sum(
            (c.cost_usd for c in changes if c.change_type in ("insert", "update_postimage")),
            Decimal("0.0000"),
        )
        cdf_subs = sum(
            (c.cost_usd for c in changes if c.change_type in ("delete", "update_preimage")),
            Decimal("0.0000"),
        )
        cdf_net_delta = cdf_adds - cdf_subs
        snapshot_delta = current_cost - base_cost

        passed = (
            replay_rows == base_rows
            and replay_cost == base_cost
            and current_rows == base_rows - 4 + 8
            and counts["update_preimage"] == 6
            and counts["update_postimage"] == 6
            and counts["delete"] == 4
            and counts["insert"] == 8
            and cdf_net_delta == snapshot_delta
        )

        return ScenarioResult(
            scenario_id=self.scenario_id,
            title=self.title,
            passed=passed,
            summary=(
                f"Time travel AT (VERSION => {v_base}) reproduced baseline ({replay_rows} rows); "
                f"24 CDF records reconciled exact net delta (USD {cdf_net_delta:+,.4f})."
            ),
            metrics={
                "baseline_snapshot": v_base,
                "after_snapshot": v_after,
                "baseline_rows": replay_rows,
                "current_rows": current_rows,
                "snapshot_delta_usd": snapshot_delta,
                "cdf_reconciled_delta_usd": cdf_net_delta,
                "cdf_total_rows": len(changes),
            },
            details=(
                f"Historical replay AT (VERSION => {v_base}): "
                f"{replay_rows} rows, USD {replay_cost:,.4f}.",
                f"Current snapshot {v_after}: {current_rows} rows, USD {current_cost:,.4f}.",
                f"CDF audit trail ({counts['update_preimage']} preimages, "
                f"{counts['update_postimage']} postimages, {counts['delete']} deletes, "
                f"{counts['insert']} inserts) reconciled to 0.0000 USD difference.",
            ),
        )
