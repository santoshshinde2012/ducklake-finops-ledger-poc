from __future__ import annotations

from ducklake_finops.data.generator import COST_CENTERS
from ducklake_finops.domain.models import ScenarioResult
from ducklake_finops.domain.protocols import (
    CompactionManager,
    LakehouseCatalog,
    LedgerDataGenerator,
)


class MetadataCompactionScenario:
    """Scenario 4: SQL catalog inspection & small-file Parquet compaction."""

    scenario_id = "04-metadata-compaction"
    title = "SQL Catalog Metadata & File Compaction"

    def __init__(
        self,
        catalog: LakehouseCatalog,
        compaction: CompactionManager,
        generator: LedgerDataGenerator,
    ) -> None:
        self._catalog = catalog
        self._compaction = compaction
        self._generator = generator

    def run(self) -> ScenarioResult:
        batches = [
            self._generator.generate_batch_events(
                start_id=701 + (idx * 5),
                count=5,
                service="compute" if idx % 2 == 0 else "managed-sql",
                billing_cycle="cycle-05",
            )
            for idx in range(6)
        ]
        self._compaction.append_micro_batches(batches, COST_CENTERS)

        before_stats = self._compaction.table_file_stats("usage_events")
        self._compaction.merge_adjacent_files()
        after_stats = self._compaction.table_file_stats("usage_events")

        files_reduced = before_stats.file_count - after_stats.file_count
        passed = (
            before_stats.file_count > after_stats.file_count
            and after_stats.file_count <= 2
            and before_stats.row_count == after_stats.row_count
            and abs(before_stats.total_cost_usd - after_stats.total_cost_usd) < 0.01
        )

        return ScenarioResult(
            scenario_id=self.scenario_id,
            title=self.title,
            passed=passed,
            summary=(
                f"Compacted usage_events from {before_stats.file_count} Parquet files to "
                f"{after_stats.file_count} via ducklake_merge_adjacent_files with zero drift."
            ),
            metrics={
                "micro_batches_added": 6,
                "files_before": before_stats.file_count,
                "files_after": after_stats.file_count,
                "files_reduced": files_reduced,
                "rows_preserved": after_stats.row_count,
                "total_cost_usd": after_stats.total_cost_usd,
                "total_snapshots": len(self._catalog.list_snapshots()),
            },
            details=(
                f"Before compaction: {before_stats.file_count} data files, "
                f"{before_stats.delete_file_count} delete files, {before_stats.row_count} rows.",
                f"After compaction: {after_stats.file_count} data files, "
                f"{after_stats.delete_file_count} delete files, {after_stats.row_count} rows.",
                f"Total ledger spend preserved identically "
                f"at USD {after_stats.total_cost_usd:,.2f}.",
            ),
        )
