from __future__ import annotations

from ducklake_finops.data.generator import COST_CENTERS
from ducklake_finops.domain.models import ScenarioResult
from ducklake_finops.domain.protocols import (
    InliningManager,
    LedgerDataGenerator,
)


class PartitioningInliningScenario:
    """Scenario 4: Partitioned + sorted layout with Data Inlining and explicit Parquet flush."""

    scenario_id = "04-partitioning-and-inlining"
    title = "Partitioning, Sorting & Data Inlining"

    def __init__(
        self,
        inlining: InliningManager,
        generator: LedgerDataGenerator,
    ) -> None:
        self._inlining = inlining
        self._generator = generator

    def run(self) -> ScenarioResult:
        self._inlining.configure_partitioning_and_sorting()

        # 6 micro-batches (5 rows each = 30 rows across 2 cycles), each <= DATA_INLINING_ROW_LIMIT
        batches = [
            self._generator.generate_batch_events(
                start_id=701 + (idx * 5),
                count=5,
                service="compute" if idx % 2 == 0 else "managed-sql",
                billing_cycle="cycle-05" if idx < 3 else "cycle-06",
            )
            for idx in range(6)
        ]
        files_before, files_during_inlining = self._inlining.append_inlined_micro_batches(
            batches, COST_CENTERS
        )
        rows_flushed = self._inlining.flush_inlined_data()
        stats_after_flush = self._inlining.table_file_stats("usage_events")
        partition_dirs = self._inlining.count_partition_directories()

        passed = (
            files_during_inlining == files_before
            and rows_flushed == 30
            and stats_after_flush.file_count > files_before
            and partition_dirs >= 2
        )

        return ScenarioResult(
            scenario_id=self.scenario_id,
            title=self.title,
            passed=passed,
            summary=(
                f"Ingested 6 micro-batches (30 rows) with 0 tiny Parquet files created during "
                f"inlining, then flushed into {partition_dirs} sorted billing_cycle partitions."
            ),
            metrics={
                "micro_batches_ingested": 6,
                "files_before_inlining": files_before,
                "files_during_inlining": files_during_inlining,
                "inlined_rows_flushed": rows_flushed,
                "files_after_flush": stats_after_flush.file_count,
                "partition_directories": partition_dirs,
                "total_rows": stats_after_flush.row_count,
            },
            details=(
                "Configured PARTITIONED BY (billing_cycle) and SORTED BY (team, event_id).",
                f"6 micro-batches stayed inlined in SQL catalog "
                f"(file_count stayed flat at {files_during_inlining}).",
                f"ducklake_flush_inlined_data wrote {rows_flushed} sorted rows across "
                f"{partition_dirs} Hive-style partition directories.",
            ),
        )
