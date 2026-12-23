"""Zero-friction end-to-end orchestrator for DuckLake FinOps Ledger POC."""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from ducklake_finops.benchmarks.scale_experiments import DeepExperimentSuite
from ducklake_finops.benchmarks.suite import DuckLakeBenchmarkSuite
from ducklake_finops.config import LedgerConfig
from ducklake_finops.container import ApplicationContainer


@dataclass(frozen=True)
class EndToEndSummary:
    """Consolidated end-to-end verification summary across all stages."""

    scenarios_passed: int
    scenarios_total: int
    catalog_healthy: bool
    empirical_benchmarks_completed: int
    scale_tiers_verified: int
    schema_evolution_parity: bool
    idempotent_credit_guard_passed: bool
    all_passed: bool
    elapsed_seconds: float
    manifest_path: str
    benchmarks_path: str
    deep_experiments_path: str

    def format_report(self) -> str:
        """Render a concise human-readable end-to-end summary."""
        status = "PASS" if self.all_passed else "FAIL"
        lines = [
            "================================================================",
            f"DuckLake 1.1 FinOps Billing Ledger — End-to-End Summary [{status}]",
            "================================================================",
            f"  Enterprise scenarios : {self.scenarios_passed}/{self.scenarios_total} passed",
            f"  Catalog health check : {'healthy' if self.catalog_healthy else 'UNHEALTHY'}",
            f"  Empirical benchmarks : {self.empirical_benchmarks_completed} suites completed",
            f"  Scale compaction     : {self.scale_tiers_verified} tiers verified equal",
            f"  Schema time-travel   : {'PASS' if self.schema_evolution_parity else 'FAIL'}",
            f"  Credit replay guard  : {'PASS' if self.idempotent_credit_guard_passed else 'FAIL'}",
            f"  Elapsed time         : {self.elapsed_seconds:.2f}s",
            f"  Manifest JSON        : {self.manifest_path}",
            f"  Benchmarks JSON      : {self.benchmarks_path}",
            f"  Deep experiments JSON: {self.deep_experiments_path}",
            "================================================================",
        ]
        return "\n".join(lines)


class EndToEndOrchestrator:
    """Composes core scenarios, empirical benchmarks, and deep scale experiments."""

    def __init__(
        self,
        config: LedgerConfig,
        scale_tiers: tuple[int, ...] = (5_000, 25_000, 50_000),
        batch_count: int = 50,
    ) -> None:
        self._config = config
        self._scale_tiers = scale_tiers
        self._batch_count = batch_count

    def run(self, summary_out: Path | None = None) -> EndToEndSummary:
        """Execute all stages from a clean workspace and return a typed summary."""
        started = time.perf_counter()
        artifacts_root = self._config.work_dir.parent
        artifacts_root.mkdir(parents=True, exist_ok=True)

        manifest_path = artifacts_root / "run_manifest.json"
        benchmarks_path = artifacts_root / "benchmarks.json"
        deep_experiments_path = artifacts_root / "deep_experiments.json"

        # Stage 1: Core 8 enterprise scenarios + catalog health
        container = ApplicationContainer(config=self._config, reset=True, read_only=False)
        try:
            report = container.runner.execute()
            health = container.store.health_check()
            container.manifest_exporter.export(report, health, manifest_path)
        finally:
            container.close()

        # Stage 2: Repeatable empirical benchmark suite
        bench_dir = self._config.work_dir / "benchmarks"
        if bench_dir.exists():
            shutil.rmtree(bench_dir)
        bench_report = DuckLakeBenchmarkSuite(work_dir=bench_dir).run_all()
        benchmarks_path.write_text(
            json.dumps(asdict(bench_report), indent=2) + "\n",
            encoding="utf-8",
        )

        # Stage 3: 5k/25k/50k compaction, schema time-travel parity, credit guard
        deep_dir = self._config.work_dir / "deep_experiments"
        if deep_dir.exists():
            shutil.rmtree(deep_dir)
        deep_report = DeepExperimentSuite(
            work_dir=deep_dir,
            scale_tiers=self._scale_tiers,
            batch_count=self._batch_count,
        ).run_all(json_out=deep_experiments_path)

        tiers_ok = sum(1 for t in deep_report.scale_tiers if t.rows_verified_equal)
        schema_ok = (
            deep_report.schema_parity.prior_files_untouched
            and deep_report.schema_parity.spend_parity_exact
            and not deep_report.schema_parity.historical_has_cost_center
        )
        credit_ok = (
            deep_report.credit_guard.exact_decimal_parity
            and deep_report.credit_guard.duplicate_rows_blocked
            == deep_report.credit_guard.duplicate_replay_attempted
            and deep_report.credit_guard.credit_rows_committed == 1
        )
        all_passed = (
            report.all_passed
            and health.healthy
            and tiers_ok == len(self._scale_tiers)
            and schema_ok
            and credit_ok
        )

        summary = EndToEndSummary(
            scenarios_passed=sum(1 for r in report.results if r.passed),
            scenarios_total=len(report.results),
            catalog_healthy=health.healthy,
            empirical_benchmarks_completed=4,
            scale_tiers_verified=tiers_ok,
            schema_evolution_parity=schema_ok,
            idempotent_credit_guard_passed=credit_ok,
            all_passed=all_passed,
            elapsed_seconds=round(time.perf_counter() - started, 2),
            manifest_path=str(manifest_path),
            benchmarks_path=str(benchmarks_path),
            deep_experiments_path=str(deep_experiments_path),
        )

        if summary_out is not None:
            summary_out.parent.mkdir(parents=True, exist_ok=True)
            summary_out.write_text(
                json.dumps(asdict(summary), indent=2) + "\n",
                encoding="utf-8",
            )
        return summary
