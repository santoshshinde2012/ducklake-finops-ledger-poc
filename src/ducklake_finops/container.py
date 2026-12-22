from __future__ import annotations

import shutil

from ducklake_finops.benchmarks.suite import DuckLakeBenchmarkSuite
from ducklake_finops.catalog.ducklake_store import DuckLakeStore
from ducklake_finops.catalog.retry import ExponentialBackoffRetryPolicy
from ducklake_finops.config import LedgerConfig
from ducklake_finops.contracts.validator import FinOpsContractValidator
from ducklake_finops.data.generator import SyntheticFinOpsGenerator
from ducklake_finops.observability.logging import StructuredLogger
from ducklake_finops.reporting.console_renderer import RichConsoleRenderer
from ducklake_finops.reporting.manifest_exporter import ManifestExporter
from ducklake_finops.runner import LedgerBenchmarkRunner
from ducklake_finops.scenarios.acid_rollback import AcidRollbackScenario
from ducklake_finops.scenarios.isolation_concurrency import IsolationConcurrencyScenario
from ducklake_finops.scenarios.lifecycle_compaction import LifecycleCompactionScenario
from ducklake_finops.scenarios.partitioning_inlining import PartitioningInliningScenario
from ducklake_finops.scenarios.replay_adjustments import ReplayAdjustmentsScenario
from ducklake_finops.scenarios.resilience_pruning import ResiliencePruningScenario
from ducklake_finops.scenarios.schema_evolution import SchemaEvolutionScenario
from ducklake_finops.scenarios.time_travel_cdf import TimeTravelCdfScenario


class ApplicationContainer:
    """Composition root wiring concrete implementations to narrow protocols."""

    def __init__(
        self,
        config: LedgerConfig,
        *,
        reset: bool = True,
        read_only: bool = False,
    ) -> None:
        self.config = config
        if reset and not read_only and config.work_dir.exists():
            shutil.rmtree(config.work_dir)
        if not read_only:
            config.work_dir.mkdir(parents=True, exist_ok=True)

        self.logger = StructuredLogger(enabled=config.json_logs)
        self.store = DuckLakeStore(config=config, read_only=read_only)
        self.retry_policy = ExponentialBackoffRetryPolicy()
        self.generator = SyntheticFinOpsGenerator()
        self.validator = FinOpsContractValidator()
        self.renderer = RichConsoleRenderer()
        self.manifest_exporter = ManifestExporter()
        self.benchmark_suite = DuckLakeBenchmarkSuite(
            work_dir=config.work_dir.parent / "benchmarks",
            generator=self.generator,
        )

        scenarios = (
            AcidRollbackScenario(
                catalog=self.store,
                writer=self.store,
                validator=self.validator,
                generator=self.generator,
            ),
            TimeTravelCdfScenario(
                catalog=self.store,
                reader=self.store,
                generator=self.generator,
            ),
            SchemaEvolutionScenario(
                catalog=self.store,
                schema_mgr=self.store,
                generator=self.generator,
            ),
            PartitioningInliningScenario(
                inlining=self.store,
                generator=self.generator,
            ),
            LifecycleCompactionScenario(
                lifecycle=self.store,
                keep_recent_snapshots=config.expire_keep_recent_snapshots,
            ),
            IsolationConcurrencyScenario(
                verifier=self.store,
                generator=self.generator,
            ),
            ReplayAdjustmentsScenario(
                manager=self.store,
                generator=self.generator,
            ),
            ResiliencePruningScenario(
                verifier=self.store,
                retry_policy=self.retry_policy,
            ),
        )
        self.runner = LedgerBenchmarkRunner(
            catalog=self.store,
            lifecycle=self.store,
            generator=self.generator,
            scenarios=scenarios,
            logger=self.logger,
        )

    def close(self) -> None:
        self.store.close()
