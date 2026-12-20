from __future__ import annotations

import pytest

from ducklake_finops.catalog.retry import (
    ExponentialBackoffRetryPolicy,
    TransientCatalogConflictError,
)


def test_retry_policy_recovers_from_transient_conflicts() -> None:
    policy = ExponentialBackoffRetryPolicy(max_attempts=4, base_delay_ms=1.0, backoff_factor=1.2)
    calls = 0

    def flaky() -> str:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise TransientCatalogConflictError("database is locked")
        return "committed"

    result, attempts = policy.execute(flaky)
    assert result == "committed"
    assert attempts == 3


def test_retry_policy_fails_fast_on_non_transient_error_and_validates_config() -> None:
    policy = ExponentialBackoffRetryPolicy(max_attempts=3, base_delay_ms=1.0)
    calls = 0

    def bad_sql() -> None:
        nonlocal calls
        calls += 1
        raise ValueError("syntax error")

    with pytest.raises(ValueError, match="syntax error"):
        policy.execute(bad_sql)
    assert calls == 1

    with pytest.raises(ValueError, match="max_attempts"):
        ExponentialBackoffRetryPolicy(max_attempts=0)


def test_retry_policy_reraises_after_exhausting_attempts() -> None:
    policy = ExponentialBackoffRetryPolicy(max_attempts=2, base_delay_ms=1.0)

    def always_locked() -> None:
        raise RuntimeError("TransactionContext Error: conflict")

    with pytest.raises(RuntimeError, match="conflict"):
        policy.execute(always_locked)
