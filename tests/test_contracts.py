from __future__ import annotations

from decimal import Decimal

from ducklake_finops.contracts.validator import FinOpsContractValidator
from ducklake_finops.domain.models import UsageEvent


def test_contract_validator_separates_valid_and_quarantined_rows() -> None:
    validator = FinOpsContractValidator()
    events = [
        UsageEvent(
            10,
            "platform",
            "compute",
            "us-east",
            Decimal("12"),
            Decimal("1.25"),
            Decimal("15.0000"),
            "cycle-01",
        ),
        UsageEvent(
            10,
            "platform",
            "compute",
            "us-east",
            Decimal("5"),
            Decimal("1.25"),
            Decimal("6.2500"),
            "cycle-01",
        ),
        UsageEvent(
            1,
            "platform",
            "compute",
            "us-east",
            Decimal("5"),
            Decimal("1.25"),
            Decimal("6.2500"),
            "cycle-01",
        ),
        UsageEvent(
            0,
            "platform",
            "compute",
            "us-east",
            Decimal("5"),
            Decimal("1.25"),
            Decimal("6.2500"),
            "cycle-01",
        ),
        UsageEvent(
            11,
            "unknown-team",
            "compute",
            "us-east",
            Decimal("5"),
            Decimal("1.25"),
            Decimal("6.2500"),
            "cycle-01",
        ),
        UsageEvent(
            12,
            "platform",
            "unknown-svc",
            "us-east",
            Decimal("5"),
            Decimal("1.25"),
            Decimal("6.2500"),
            "cycle-01",
        ),
        UsageEvent(
            13,
            "platform",
            "compute",
            "mars-1",
            Decimal("5"),
            Decimal("1.25"),
            Decimal("6.2500"),
            "cycle-01",
        ),
        UsageEvent(
            14,
            "platform",
            "compute",
            "us-east",
            Decimal("5"),
            Decimal("-1.0"),
            Decimal("-5.0000"),
            "cycle-01",
        ),
    ]
    res = validator.validate_batch(events, existing_event_ids={1})
    assert len(res.valid_events) == 1
    assert res.valid_events[0].event_id == 10
    codes = [q.reason_code for q in res.quarantined_events]
    assert codes == [
        "DUPLICATE_EVENT_ID",
        "DUPLICATE_EVENT_ID",
        "INVALID_EVENT_ID",
        "UNKNOWN_TEAM",
        "UNKNOWN_SERVICE",
        "UNKNOWN_REGION",
        "NEGATIVE_OR_ZERO_METRIC",
    ]
