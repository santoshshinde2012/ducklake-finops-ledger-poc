from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")

TRANSIENT_MARKERS: tuple[str, ...] = (
    "database is locked",
    "transactioncontext error",
    "conflict",
    "busy",
)


class TransientCatalogConflictError(RuntimeError):
    """Raised when a catalog transaction hits a retryable lock or OCC conflict."""


class ExponentialBackoffRetryPolicy:
    """SOLID RetryPolicy with bounded exponential backoff for transient catalog conflicts."""

    def __init__(
        self,
        *,
        max_attempts: int = 5,
        base_delay_ms: float = 5.0,
        backoff_factor: float = 1.5,
    ) -> None:
        if max_attempts < 1:
            msg = "max_attempts must be >= 1"
            raise ValueError(msg)
        self._max_attempts = max_attempts
        self._base_delay_ms = base_delay_ms
        self._backoff_factor = backoff_factor

    @staticmethod
    def is_transient(exc: Exception) -> bool:
        if isinstance(exc, TransientCatalogConflictError):
            return True
        lowered = str(exc).lower()
        return any(marker in lowered for marker in TRANSIENT_MARKERS)

    def execute(self, operation: Callable[[], T]) -> tuple[T, int]:
        delay_ms = self._base_delay_ms
        for attempt in range(1, self._max_attempts + 1):
            try:
                return (operation(), attempt)
            except Exception as exc:
                if not self.is_transient(exc) or attempt == self._max_attempts:
                    raise
                time.sleep(delay_ms / 1000.0)
                delay_ms *= self._backoff_factor
        msg = "Retry loop exited unexpectedly"
        raise RuntimeError(msg)  # pragma: no cover
