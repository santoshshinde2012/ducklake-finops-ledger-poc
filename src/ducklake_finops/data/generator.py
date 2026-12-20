from __future__ import annotations

from decimal import Decimal

from ducklake_finops.domain.models import TeamBudget, UsageEvent

QUANT = Decimal("0.0001")

TEAMS: tuple[tuple[str, Decimal, str], ...] = (
    ("platform", Decimal("45000.0000"), "tier-1"),
    ("data-eng", Decimal("60000.0000"), "tier-1"),
    ("ml-infra", Decimal("95000.0000"), "tier-1"),
    ("product-api", Decimal("35000.0000"), "tier-2"),
)

SERVICES: tuple[tuple[str, Decimal], ...] = (
    ("compute", Decimal("1.2500")),
    ("gpu-training", Decimal("4.8000")),
    ("object-storage", Decimal("0.3500")),
    ("managed-sql", Decimal("2.1000")),
)

REGIONS: tuple[str, ...] = ("us-east", "eu-west", "ap-south")

COST_CENTERS: dict[str, str] = {
    "platform": "cc-core",
    "data-eng": "cc-data",
    "ml-infra": "cc-ai",
    "product-api": "cc-web",
}


class SyntheticFinOpsGenerator:
    """Deterministic generator for synthetic FinOps usage events using exact Decimal math."""

    def generate_initial_budgets(self) -> list[TeamBudget]:
        return [
            TeamBudget(
                team=team,
                budget_cap_usd=cap,
                allocated_spend_usd=Decimal("0.0000"),
                owner_tier=tier,
            )
            for team, cap, tier in TEAMS
        ]

    def generate_initial_events(self, count: int = 240) -> list[UsageEvent]:
        events: list[UsageEvent] = []
        cycles = ("cycle-01", "cycle-02", "cycle-03")
        for idx in range(count):
            event_id = idx + 1
            team = TEAMS[idx % len(TEAMS)][0]
            service, unit_price = SERVICES[(idx // len(TEAMS)) % len(SERVICES)]
            region = REGIONS[idx % len(REGIONS)]
            units = (
                Decimal("12") + Decimal((idx * 7) % 35) + Decimal("0.5") * Decimal(idx % 4)
            ).quantize(QUANT)
            cost_usd = (units * unit_price).quantize(QUANT)
            billing_cycle = cycles[idx % len(cycles)]
            events.append(
                UsageEvent(
                    event_id=event_id,
                    team=team,
                    service=service,
                    region=region,
                    usage_units=units,
                    unit_price_usd=unit_price,
                    cost_usd=cost_usd,
                    billing_cycle=billing_cycle,
                )
            )
        return events

    def generate_batch_events(
        self,
        start_id: int,
        count: int,
        service: str,
        billing_cycle: str,
    ) -> list[UsageEvent]:
        price_map = dict(SERVICES)
        if service not in price_map:
            msg = f"Unknown service: {service}"
            raise ValueError(msg)
        unit_price = price_map[service]
        events: list[UsageEvent] = []
        for offset in range(count):
            event_id = start_id + offset
            team = TEAMS[offset % len(TEAMS)][0]
            region = REGIONS[offset % len(REGIONS)]
            units = (Decimal("18") + Decimal(offset) * Decimal("3.5")).quantize(QUANT)
            cost_usd = (units * unit_price).quantize(QUANT)
            events.append(
                UsageEvent(
                    event_id=event_id,
                    team=team,
                    service=service,
                    region=region,
                    usage_units=units,
                    unit_price_usd=unit_price,
                    cost_usd=cost_usd,
                    billing_cycle=billing_cycle,
                )
            )
        return events
