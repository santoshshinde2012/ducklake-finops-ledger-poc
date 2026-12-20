from __future__ import annotations

import json
import sys
import time
import uuid
from typing import Any


class StructuredLogger:
    """Lightweight structured JSON logger with correlation ID and monotonic elapsed_ms."""

    def __init__(self, *, correlation_id: str | None = None, enabled: bool = True) -> None:
        self.correlation_id = correlation_id or uuid.uuid4().hex[:12]
        self._enabled = enabled
        self._start = time.perf_counter()

    def emit(self, event: str, **fields: Any) -> dict[str, Any]:
        record: dict[str, Any] = {
            "correlation_id": self.correlation_id,
            "event": event,
            "elapsed_ms": round((time.perf_counter() - self._start) * 1000.0, 2),
            **fields,
        }
        if self._enabled:
            sys.stderr.write(json.dumps(record, sort_keys=True) + "\n")
        return record
