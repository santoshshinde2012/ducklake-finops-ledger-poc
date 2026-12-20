from __future__ import annotations

from decimal import Decimal

from ducklake_finops.data.generator import REGIONS, SERVICES, TEAMS
from ducklake_finops.domain.models import (
    ContractValidationResult,
    QuarantinedEvent,
    UsageEvent,
)

VALID_TEAMS: frozenset[str] = frozenset(t[0] for t in TEAMS)
VALID_SERVICES: frozenset[str] = frozenset(s[0] for s in SERVICES)
VALID_REGIONS: frozenset[str] = frozenset(REGIONS)
ZERO = Decimal("0")


class FinOpsContractValidator:
    """Pre-commit data contract validator routing invalid rows to quarantine."""

    def validate_batch(
        self,
        events: list[UsageEvent],
        existing_event_ids: set[int],
    ) -> ContractValidationResult:
        valid: list[UsageEvent] = []
        quarantined: list[QuarantinedEvent] = []
        seen_in_batch: set[int] = set()

        for ev in events:
            violation = self._check_event(ev, existing_event_ids, seen_in_batch)
            if violation is not None:
                code, detail = violation
                quarantined.append(
                    QuarantinedEvent(
                        event_id=ev.event_id,
                        team=ev.team,
                        service=ev.service,
                        cost_usd=ev.cost_usd,
                        reason_code=code,
                        reason_detail=detail,
                    )
                )
            else:
                seen_in_batch.add(ev.event_id)
                valid.append(ev)

        return ContractValidationResult(
            valid_events=tuple(valid),
            quarantined_events=tuple(quarantined),
        )

    @staticmethod
    def _check_event(
        ev: UsageEvent,
        existing_ids: set[int],
        seen_in_batch: set[int],
    ) -> tuple[str, str] | None:
        if ev.event_id <= 0:
            return ("INVALID_EVENT_ID", "event_id must be a positive integer")
        if ev.event_id in existing_ids or ev.event_id in seen_in_batch:
            return ("DUPLICATE_EVENT_ID", f"event_id {ev.event_id} already exists")
        if ev.team not in VALID_TEAMS:
            return ("UNKNOWN_TEAM", f"team '{ev.team}' is not in approved FinOps registry")
        if ev.service not in VALID_SERVICES:
            return ("UNKNOWN_SERVICE", f"service '{ev.service}' is not in approved catalog")
        if ev.region not in VALID_REGIONS:
            return ("UNKNOWN_REGION", f"region '{ev.region}' is not an approved region")
        if ev.usage_units <= ZERO or ev.unit_price_usd < ZERO or ev.cost_usd < ZERO:
            return ("NEGATIVE_OR_ZERO_METRIC", "usage_units must be > 0 and prices/cost >= 0")
        return None
