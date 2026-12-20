from __future__ import annotations

from ducklake_finops.data.generator import COST_CENTERS
from ducklake_finops.domain.models import ScenarioResult
from ducklake_finops.domain.protocols import (
    IsolationVerifier,
    LedgerDataGenerator,
)


class IsolationConcurrencyScenario:
    """Scenario 6: Consistent READ_ONLY snapshot-pinned reader alongside live writer."""

    scenario_id = "06-isolation-and-concurrency"
    title = "Concurrent READ_ONLY Snapshot Isolation"

    def __init__(
        self,
        verifier: IsolationVerifier,
        generator: LedgerDataGenerator,
    ) -> None:
        self._verifier = verifier
        self._generator = generator

    def run(self) -> ScenarioResult:
        new_events = self._generator.generate_batch_events(
            start_id=801,
            count=4,
            service="gpu-training",
            billing_cycle="cycle-06",
        )
        outcome = self._verifier.verify_concurrent_snapshot_isolation(
            new_events=new_events,
            cost_centers=COST_CENTERS,
        )

        passed = (
            outcome.pinned_rows_before_write == outcome.pinned_rows_after_write
            and outcome.pinned_cost_before_write == outcome.pinned_cost_after_write
            and outcome.writer_rows_after_commit == outcome.pinned_rows_before_write + 4
            and outcome.fresh_reader_rows == outcome.writer_rows_after_commit
            and outcome.fresh_reader_cost == outcome.writer_cost_after_commit
            and outcome.read_only_write_blocked is True
        )

        return ScenarioResult(
            scenario_id=self.scenario_id,
            title=self.title,
            passed=passed,
            summary=(
                f"Pinned READ_ONLY reader stayed isolated at snapshot {outcome.pinned_snapshot} "
                f"({outcome.pinned_rows_after_write} rows) while live writer committed +4 rows "
                f"({outcome.writer_rows_after_commit} rows); READ_ONLY writes hard-blocked."
            ),
            metrics={
                "pinned_snapshot": outcome.pinned_snapshot,
                "pinned_rows_before": outcome.pinned_rows_before_write,
                "pinned_rows_after_write": outcome.pinned_rows_after_write,
                "writer_rows_after_commit": outcome.writer_rows_after_commit,
                "fresh_reader_rows": outcome.fresh_reader_rows,
                "read_only_write_blocked": "yes" if outcome.read_only_write_blocked else "no",
            },
            details=(
                f"SQLite WAL catalog allowed live writer commit (+4 rows) while "
                f"READ_ONLY reader stayed pinned at snapshot {outcome.pinned_snapshot}.",
                f"Pinned reader consistently saw {outcome.pinned_rows_after_write} rows "
                f"(USD {outcome.pinned_cost_after_write:,.2f}); fresh reader saw "
                f"{outcome.fresh_reader_rows} rows (USD {outcome.fresh_reader_cost:,.2f}).",
                "Write attempt on READ_ONLY connection rejected immediately by DuckLake.",
            ),
        )
