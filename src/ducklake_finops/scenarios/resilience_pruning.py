from __future__ import annotations

from ducklake_finops.domain.models import ScenarioResult
from ducklake_finops.domain.protocols import (
    ResiliencePruningVerifier,
    RetryPolicy,
)


class ResiliencePruningScenario:
    """Scenario 8: Transient conflict retry, orphan Parquet GC & partition pruning proof."""

    scenario_id = "08-conflict-retry-and-pruning"
    title = "Retry, Orphan GC & Pruning"

    def __init__(
        self,
        verifier: ResiliencePruningVerifier,
        retry_policy: RetryPolicy,
        *,
        pruned_cycle: str = "cycle-05",
    ) -> None:
        self._verifier = verifier
        self._retry_policy = retry_policy
        self._pruned_cycle = pruned_cycle

    def run(self) -> ScenarioResult:
        outcome = self._verifier.verify_conflict_retry_orphan_gc_and_pruning(
            retry_policy=self._retry_policy,
            pruned_cycle=self._pruned_cycle,
        )

        passed = (
            outcome.retry_recovered is True
            and outcome.retry_attempts_used == 3
            and outcome.orphan_files_deleted == 1
            and outcome.full_scan_files_read > outcome.pruned_scan_files_read
            and outcome.pruned_scan_files_read >= 1
            and outcome.rows_preserved == 302
        )

        return ScenarioResult(
            scenario_id=self.scenario_id,
            title=self.title,
            passed=passed,
            summary=(
                f"Recovered from 2 OCC conflicts on attempt {outcome.retry_attempts_used}, "
                f"deleted {outcome.orphan_files_deleted} untracked orphan Parquet file, and proved "
                f"partition pruning ({outcome.full_scan_files_read} -> "
                f"{outcome.pruned_scan_files_read} files read)."
            ),
            metrics={
                "retry_attempts_used": outcome.retry_attempts_used,
                "retry_recovered": "yes" if outcome.retry_recovered else "no",
                "orphan_files_deleted": outcome.orphan_files_deleted,
                "full_scan_files_read": outcome.full_scan_files_read,
                "pruned_scan_files_read": outcome.pruned_scan_files_read,
                "files_pruned": outcome.files_pruned,
                "rows_preserved": outcome.rows_preserved,
            },
            details=(
                f"ExponentialBackoffRetryPolicy recovered across 2 simulated OCC conflicts "
                f"(attempt {outcome.retry_attempts_used} succeeded).",
                f"ducklake_delete_orphaned_files detected and removed "
                f"{outcome.orphan_files_deleted} untracked crashed-writer Parquet file.",
                f"EXPLAIN ANALYZE DUCKLAKE_SCAN read {outcome.pruned_scan_files_read} file(s) "
                f"for billing_cycle='{outcome.pruned_cycle}' vs {outcome.full_scan_files_read} "
                "on an unfiltered scan.",
            ),
        )
