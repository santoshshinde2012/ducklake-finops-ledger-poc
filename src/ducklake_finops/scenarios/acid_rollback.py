from __future__ import annotations

from ducklake_finops.domain.models import ScenarioResult, UsageEvent
from ducklake_finops.domain.protocols import (
    LakehouseCatalog,
    LedgerDataGenerator,
    TransactionalWriter,
)


class AcidRollbackScenario:
    """Scenario 1: Multi-table ACID commit and atomic rollback on invariant breach."""

    scenario_id = "01-acid-rollback"
    title = "Multi-Table ACID Commit & Atomic Rollback"

    def __init__(
        self,
        catalog: LakehouseCatalog,
        writer: TransactionalWriter,
        generator: LedgerDataGenerator,
    ) -> None:
        self._catalog = catalog
        self._writer = writer
        self._generator = generator

    def run(self) -> ScenarioResult:
        rows_before = self._catalog.count_usage_rows()
        cost_before = self._catalog.total_usage_cost()
        snap_before = self._catalog.current_snapshot_id()

        valid_batch = self._generator.generate_batch_events(
            start_id=rows_before + 1,
            count=10,
            service="gpu-training",
            billing_cycle="cycle-04",
        )
        snap_after_commit = self._writer.commit_usage_and_budget_batch(valid_batch)
        rows_after_commit = self._catalog.count_usage_rows()
        cost_after_commit = self._catalog.total_usage_cost()
        budgets_after_commit = self._catalog.get_team_budgets()
        budget_sum_after_commit = round(sum(b.allocated_spend_usd for b in budgets_after_commit), 2)

        corrupted_batch = [
            UsageEvent(
                event_id=9001,
                team="ml-infra",
                service="gpu-training",
                region="us-east",
                usage_units=100.0,
                unit_price_usd=4.80,
                cost_usd=480.0,
                billing_cycle="cycle-04",
            ),
            UsageEvent(
                event_id=9002,
                team="platform",
                service="compute",
                region="eu-west",
                usage_units=10.0,
                unit_price_usd=-50.0,
                cost_usd=-500.0,
                billing_cycle="cycle-04",
            ),
        ]
        committed_bad = self._writer.attempt_atomic_batch_with_validation(corrupted_batch)
        rows_after_rollback = self._catalog.count_usage_rows()
        cost_after_rollback = self._catalog.total_usage_cost()
        budgets_after_rollback = self._catalog.get_team_budgets()
        budget_sum_after_rollback = round(
            sum(b.allocated_spend_usd for b in budgets_after_rollback), 2
        )

        passed = (
            snap_after_commit == snap_before + 1
            and rows_after_commit == rows_before + 10
            and abs(budget_sum_after_commit - cost_after_commit) < 0.05
            and committed_bad is False
            and rows_after_rollback == rows_after_commit
            and cost_after_rollback == cost_after_commit
            and budget_sum_after_rollback == budget_sum_after_commit
        )

        return ScenarioResult(
            scenario_id=self.scenario_id,
            title=self.title,
            passed=passed,
            summary=(
                "Valid 10-row batch committed atomically across usage_events and team_budgets "
                "in 1 snapshot; corrupted negative-cost batch rolled back across both tables."
            ),
            metrics={
                "rows_before": rows_before,
                "rows_after_commit": rows_after_commit,
                "rows_after_rollback": rows_after_rollback,
                "commit_snapshot_id": snap_after_commit,
                "ledger_spend_usd": cost_after_rollback,
                "budget_spend_usd": budget_sum_after_rollback,
                "corrupted_batch_rejected": "yes" if not committed_bad else "no",
            },
            details=(
                f"Atomic commit advanced snapshot {snap_before} -> {snap_after_commit} "
                f"(+10 rows, spend USD {cost_before:,.2f} -> USD {cost_after_commit:,.2f}).",
                f"Budget ledger stayed reconciled "
                f"(USD {budget_sum_after_commit:,.2f} == USD {cost_after_commit:,.2f}).",
                "Corrupted batch with negative cost triggered ROLLBACK; "
                "zero partial rows or budget drift remained.",
            ),
        )
