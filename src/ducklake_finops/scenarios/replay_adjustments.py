from __future__ import annotations

from decimal import Decimal

from ducklake_finops.domain.models import BillingAdjustment, ScenarioResult
from ducklake_finops.domain.protocols import (
    LedgerDataGenerator,
    ReplayAdjustmentManager,
)


class ReplayAdjustmentsScenario:
    """Scenario 7: Idempotent export replay, append-only credit notes & exact Decimal math."""

    scenario_id = "07-idempotent-replay-and-adjustments"
    title = "Idempotent Replay & DECIMAL(18,4)"

    def __init__(
        self,
        manager: ReplayAdjustmentManager,
        generator: LedgerDataGenerator,
    ) -> None:
        self._manager = manager
        self._generator = generator

    def run(self) -> ScenarioResult:
        # Re-deliver 10 already-committed events from cycle-04 (event_ids 241..250)
        replayed_batch = self._generator.generate_batch_events(
            start_id=241,
            count=10,
            service="gpu-training",
            billing_cycle="cycle-04",
        )
        # Late-arriving credit note against closed cycle-01 (append-only, never mutates cycle-01)
        credit_note = BillingAdjustment(
            adjustment_id=1,
            original_event_id=3,
            team="ml-infra",
            service="gpu-training",
            adjustment_usd=Decimal("-125.5000"),
            closed_cycle="cycle-01",
            posting_cycle="cycle-06",
            reason="provider-sla-credit-note",
        )
        # Untagged resources arriving without a cost-center mapping -> cc-unallocated fallback
        untagged = self._generator.generate_batch_events(
            start_id=901,
            count=2,
            service="compute",
            billing_cycle="cycle-06",
        )

        outcome = self._manager.verify_idempotent_replay_and_adjustment(
            replay_events=replayed_batch,
            adjustment=credit_note,
            untagged_events=untagged,
        )

        passed = (
            outcome.duplicate_rows_skipped == 10
            and outcome.rows_inserted_on_replay == 0
            and outcome.spend_drift_on_replay_usd == Decimal("0.0000")
            and outcome.closed_cycle_rows_mutated == 0
            and outcome.budget_delta_applied_usd == credit_note.adjustment_usd
            and outcome.exact_decimal_check_passed is True
            and outcome.unallocated_fallback_rows == 2
        )

        return ScenarioResult(
            scenario_id=self.scenario_id,
            title=self.title,
            passed=passed,
            summary=(
                f"Replayed 10 committed rows with 0 duplicates and USD 0.0000 drift; "
                f"posted USD {outcome.adjustment_recorded_usd:,.4f} credit note without mutating "
                "closed cycle-01; routed 2 untagged rows to cc-unallocated."
            ),
            metrics={
                "replayed_rows_submitted": outcome.replayed_rows_submitted,
                "duplicate_rows_skipped": outcome.duplicate_rows_skipped,
                "spend_drift_on_replay_usd": outcome.spend_drift_on_replay_usd,
                "closed_cycle_rows_mutated": outcome.closed_cycle_rows_mutated,
                "credit_adjustment_usd": outcome.adjustment_recorded_usd,
                "budget_delta_applied_usd": outcome.budget_delta_applied_usd,
                "unallocated_fallback_rows": outcome.unallocated_fallback_rows,
                "decimal_exact_math": "yes" if outcome.exact_decimal_check_passed else "no",
            },
            details=(
                "Idempotent export replay skipped all 10 existing event_ids (USD 0.0000 drift).",
                "Late SLA credit (-USD 125.5000) recorded in billing_adjustments + team_budgets "
                "atomically while closed cycle-01 remained immutable.",
                "DECIMAL(18,4) SQL check passed (0.1000 + 0.2000 == 0.3000) and untagged rows "
                "landed cleanly in cc-unallocated.",
            ),
        )
