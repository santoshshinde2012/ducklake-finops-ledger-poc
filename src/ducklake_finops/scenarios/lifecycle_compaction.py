from __future__ import annotations

from ducklake_finops.domain.models import ScenarioResult
from ducklake_finops.domain.protocols import LifecycleManager


class LifecycleCompactionScenario:
    """Scenario 5: Delete-file rewrite, adjacent-file merge, snapshot expiration, and cleanup."""

    scenario_id = "05-compaction-and-lifecycle"
    title = "Storage Lifecycle & GC"

    def __init__(
        self,
        lifecycle: LifecycleManager,
        *,
        keep_recent_snapshots: int = 8,
    ) -> None:
        self._lifecycle = lifecycle
        self._keep_recent = keep_recent_snapshots

    def run(self) -> ScenarioResult:
        outcome = self._lifecycle.run_full_storage_lifecycle(
            keep_recent_snapshots=self._keep_recent
        )

        passed = (
            outcome.files_after_merge <= outcome.files_before
            and outcome.delete_files_after == 0
            and outcome.snapshots_expired > 0
            and outcome.old_files_cleaned > 0
            and outcome.rows_preserved == 296
        )

        return ScenarioResult(
            scenario_id=self.scenario_id,
            title=self.title,
            passed=passed,
            summary=(
                f"Rewrote {outcome.files_rewritten} delete-bearing file(s), merged "
                f"{outcome.files_before} -> {outcome.files_after_merge} Parquet files, expired "
                f"{outcome.snapshots_expired} snapshots, cleaned {outcome.old_files_cleaned} files."
            ),
            metrics={
                "files_before": outcome.files_before,
                "files_after_merge": outcome.files_after_merge,
                "files_rewritten": outcome.files_rewritten,
                "delete_files_after": outcome.delete_files_after,
                "snapshots_expired": outcome.snapshots_expired,
                "old_files_cleaned": outcome.old_files_cleaned,
                "rows_preserved": outcome.rows_preserved,
                "total_cost_usd": outcome.total_cost_usd,
            },
            details=(
                f"ducklake_rewrite_data_files + ducklake_merge_adjacent_files reduced "
                f"{outcome.files_before} files -> {outcome.files_after_merge} clean files.",
                f"ducklake_expire_snapshots retired {outcome.snapshots_expired} old snapshots; "
                f"ducklake_cleanup_old_files reclaimed {outcome.old_files_cleaned} Parquet files.",
                f"All {outcome.rows_preserved} rows and USD {outcome.total_cost_usd:,.2f} "
                "preserved with zero delete files remaining.",
            ),
        )
