from __future__ import annotations

import pytest

from ducklake_finops.data.generator import SERVICES, TEAMS, SyntheticFinOpsGenerator


def test_initial_budgets_cover_all_teams() -> None:
    gen = SyntheticFinOpsGenerator()
    budgets = gen.generate_initial_budgets()
    assert len(budgets) == len(TEAMS)
    assert [b.team for b in budgets] == [t[0] for t in TEAMS]
    assert all(b.budget_cap_usd > 0 for b in budgets)


def test_initial_events_are_deterministic_and_valid() -> None:
    gen = SyntheticFinOpsGenerator()
    first = gen.generate_initial_events(count=240)
    second = gen.generate_initial_events(count=240)
    assert first == second
    assert len(first) == 240
    assert all(ev.cost_usd > 0 for ev in first)
    assert {ev.team for ev in first} == {t[0] for t in TEAMS}
    assert {ev.service for ev in first} == {s[0] for s in SERVICES}


def test_batch_events_validate_service_name() -> None:
    gen = SyntheticFinOpsGenerator()
    batch = gen.generate_batch_events(
        start_id=500, count=5, service="gpu-training", billing_cycle="cycle-04"
    )
    assert len(batch) == 5
    assert [ev.event_id for ev in batch] == [500, 501, 502, 503, 504]

    with pytest.raises(ValueError, match="Unknown service"):
        gen.generate_batch_events(
            start_id=600, count=2, service="nonexistent", billing_cycle="cycle-04"
        )
