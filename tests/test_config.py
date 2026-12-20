from __future__ import annotations

from pathlib import Path

import pytest

from ducklake_finops.config import LedgerConfig


def test_default_sqlite_config_builds_wal_and_read_only_options(tmp_path: Path) -> None:
    cfg = LedgerConfig(work_dir=tmp_path)
    assert cfg.build_attach_uri() == f"ducklake:sqlite:{tmp_path / 'finops_catalog.sqlite'}"
    writer_opts = cfg.build_attach_options(read_only=False)
    assert "META_JOURNAL_MODE 'WAL'" in writer_opts
    assert "DATA_INLINING_ROW_LIMIT 25" in writer_opts

    ro_opts = cfg.build_attach_options(read_only=True, snapshot_version=7)
    assert "READ_ONLY" in ro_opts
    assert "SNAPSHOT_VERSION 7" in ro_opts
    assert "META_JOURNAL_MODE" not in ro_opts


def test_postgres_config_requires_dsn_and_supports_encryption(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="postgres_dsn is required"):
        LedgerConfig(work_dir=tmp_path, catalog_backend="postgres").build_attach_uri()

    pg_cfg = LedgerConfig(
        work_dir=tmp_path,
        catalog_backend="postgres",
        postgres_dsn="dbname=ducklake host=localhost",
        encrypted_parquet=True,
    )
    assert pg_cfg.build_attach_uri() == "ducklake:postgres:dbname=ducklake host=localhost"
    assert "ENCRYPTED" in pg_cfg.build_attach_options()


def test_from_env_overrides_and_rejects_unknown_backend(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DUCKLAKE_CATALOG_BACKEND", "sqlite")
    monkeypatch.setenv("DUCKLAKE_INLINING_ROW_LIMIT", "15")
    monkeypatch.setenv("DUCKLAKE_JSON_LOGS", "true")
    cfg = LedgerConfig.from_env(work_dir=tmp_path)
    assert cfg.data_inlining_row_limit == 15
    assert cfg.json_logs is True

    monkeypatch.setenv("DUCKLAKE_CATALOG_BACKEND", "oracle")
    with pytest.raises(ValueError, match="Unsupported DUCKLAKE_CATALOG_BACKEND"):
        LedgerConfig.from_env(work_dir=tmp_path)
