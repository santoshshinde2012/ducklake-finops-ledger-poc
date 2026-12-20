from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

CatalogBackend = Literal["sqlite", "postgres"]


@dataclass(frozen=True, slots=True)
class LedgerConfig:
    """Immutable runtime configuration for the DuckLake FinOps ledger."""

    work_dir: Path = Path(".artifacts/lakehouse")
    catalog_backend: CatalogBackend = "sqlite"
    catalog_name: str = "lake"
    schema_name: str = "finops"
    postgres_dsn: str | None = None
    data_inlining_row_limit: int = 25
    delete_rewrite_threshold: float = 0.0
    expire_keep_recent_snapshots: int = 8
    encrypted_parquet: bool = False
    json_logs: bool = False

    @property
    def sqlite_path(self) -> Path:
        return self.work_dir / "finops_catalog.sqlite"

    @property
    def data_path(self) -> Path:
        return self.work_dir / "parquet_data"

    def build_attach_uri(self) -> str:
        if self.catalog_backend == "postgres":
            if not self.postgres_dsn:
                msg = "postgres_dsn is required when catalog_backend='postgres'"
                raise ValueError(msg)
            return f"ducklake:postgres:{self.postgres_dsn}"
        return f"ducklake:sqlite:{self.sqlite_path}"

    def build_attach_options(
        self,
        *,
        read_only: bool = False,
        snapshot_version: int | None = None,
    ) -> str:
        parts: list[str] = [f"DATA_PATH '{self.data_path}'"]
        if not read_only:
            parts.append(f"DATA_INLINING_ROW_LIMIT {self.data_inlining_row_limit}")
            if self.catalog_backend == "sqlite":
                parts.append("META_JOURNAL_MODE 'WAL'")
        else:
            parts.append("READ_ONLY")
            if snapshot_version is not None:
                parts.append(f"SNAPSHOT_VERSION {int(snapshot_version)}")
        if self.encrypted_parquet:
            parts.append("ENCRYPTED")
        return ", ".join(parts)

    @classmethod
    def from_env(cls, work_dir: Path | None = None) -> LedgerConfig:
        raw_backend = os.getenv("DUCKLAKE_CATALOG_BACKEND", "sqlite").strip().lower()
        if raw_backend not in ("sqlite", "postgres"):
            msg = f"Unsupported DUCKLAKE_CATALOG_BACKEND: {raw_backend}"
            raise ValueError(msg)
        backend: CatalogBackend = "postgres" if raw_backend == "postgres" else "sqlite"
        resolved_dir = work_dir or Path(os.getenv("DUCKLAKE_WORK_DIR", ".artifacts/lakehouse"))
        inlining_limit = int(os.getenv("DUCKLAKE_INLINING_ROW_LIMIT", "25"))
        keep_recent = int(os.getenv("DUCKLAKE_KEEP_RECENT_SNAPSHOTS", "8"))
        encrypted = os.getenv("DUCKLAKE_ENCRYPTED", "false").strip().lower() == "true"
        json_logs = os.getenv("DUCKLAKE_JSON_LOGS", "false").strip().lower() == "true"
        return cls(
            work_dir=resolved_dir,
            catalog_backend=backend,
            catalog_name=os.getenv("DUCKLAKE_CATALOG_NAME", "lake"),
            schema_name=os.getenv("DUCKLAKE_SCHEMA_NAME", "finops"),
            postgres_dsn=os.getenv("DUCKLAKE_POSTGRES_DSN") or None,
            data_inlining_row_limit=inlining_limit,
            expire_keep_recent_snapshots=keep_recent,
            encrypted_parquet=encrypted,
            json_logs=json_logs,
        )
