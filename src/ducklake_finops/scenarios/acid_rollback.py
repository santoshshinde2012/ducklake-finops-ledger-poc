from __future__ import annotations

from ducklake_finops.domain.models import ScenarioResult, UsageEvent
from ducklake_finops.domain.protocols import (
    ContractValidator,
    LakehouseCatalog,
    LedgerDataGenerator,
    TransactionalWriter,
)


class AcidRollbackScenario:
    """Scenario 1: Data contracts + quarantine routing + multi-table ACID rollback."""

    scenario_id = "01-acid-rollback"
    title = "Data Contracts, Quarantine & ACID Rollback"

    def __init__(
        self,
        catalog: LakehouseCatalog,
        writer: TransactionalWriter,
        validator: ContractValidator,
        generator: LedgerDataGenerator,
    ) -> None:
        self._catalog = catalog
        self._writer = writer
        self._validator = validator
        self._generator = generator

    def run(self) -> ScenarioResult:
        rows_before = self._catalog.count_usage_rows()
        cost_before = self._catalog.total_usage_cost()
        snap_before = self._catalog.current_snapshot_id()

        # 1. Mixed incoming batch: 10 valid rows + 3 contract-violating rows
        valid_candidates = self._generator.generate_batch_events(
            start_id=rows_before + 1,
            count=10,
            service="gpu-training",
            billing_cycle="cycle-04",
        )
        invalid_candidates = [
            UsageEvent(1, "platform", "compute", "us-east", 5.0, 1.25, 6.25, "cycle-04"),
            UsageEvent(8001, "shadow-it", "compute", "us-east", 5.0, 1.25, 6.25, "cycle-04"),
            UsageEvent(8002, "platform", "compute", "us-east", 5.0, -2.0, -10.0, "cycle-04"),
        ]
        validation = self._validator.validate_batch(
            [*valid_candidates, *invalid_candidates],
            existing_event_ids=self._catalog.existing_event_ids(),
        )
        self._writer.record_quarantined_events(list(validation.quarantined_events))
        snap_after_commit = self._writer.commit_usage_and_budget_batch(
            list(validation.valid_events)
        )

        rows_after_commit = self._catalog.count_usage_rows()
        cost_after_commit = self._catalog.total_usage_cost()
        quarantined_count = self._catalog.count_quarantined_rows()
        budget_sum_after_commit = round(
            sum(b.allocated_spend_usd for b in self._catalog.get_team_budgets()), 2
        )

        # 2. Direct multi-table invariant breach -> must ROLLBACK both tables atomically
        corrupted_batch = [
            UsageEvent(9001, "ml-infra", "gpu-training", "us-east", 100.0, 4.80, 480.0, "cycle-04"),
            UsageEvent(9002, "platform", "compute", "eu-west", 10.0, -50.0, -500.0, "cycle-04"),
        ]
        committed_bad = self._writer.attempt_atomic_batch_with_validation(corrupted_batch)
        rows_after_rollback = self._catalog.count_usage_rows()
        cost_after_rollback = self._catalog.total_usage_cost()
        budget_sum_after_rollback = round(
            sum(b.allocated_spend_usd for b in self._catalog.get_team_budgets()), 2
        )

        passed = (
            len(validation.valid_events) == 10
            and quarantined_count == 3
            and snap_after_commit > snap_before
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
                "Routed 3 contract-violating rows to quarantined_events, committed 10 valid rows "
                "atomically across usage_events + team_budgets, and rolled back corrupted batch."
            ),
            metrics={
                "rows_before": rows_before,
                "valid_committed": len(validation.valid_events),
                "quarantined_rows": quarantined_count,
                "rows_after_rollback": rows_after_rollback,
                "ledger_spend_usd": cost_after_rollback,
                "budget_spend_usd": budget_sum_after_rollback,
                "corrupted_batch_rejected": "yes" if not committed_bad else "no",
            },
            details=(
                f"Pre-commit contract gated 13 rows -> 10 valid committed, "
                f"{quarantined_count} quarantined (duplicate ID, unknown team, negative cost).",
                f"Multi-table commit advanced spend USD {cost_before:,.2f} -> "
                f"USD {cost_after_commit:,.2f} with budgets reconciled.",
                "Corrupted batch triggered ROLLBACK across both tables with zero drift.",
            ),
        )
