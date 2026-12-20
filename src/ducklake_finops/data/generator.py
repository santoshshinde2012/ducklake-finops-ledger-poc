from __future__ import annotations

from ducklake_finops.domain.models import TeamBudget, UsageEvent

TEAMS: tuple[tuple[str, float, str], ...] = (
    ("platform", 45000.0, "tier-1"),
    ("data-eng", 60000.0, "tier-1"),
    ("ml-infra", 95000.0, "tier-1"),
    ("product-api", 35000.0, "tier-2"),
)

SERVICES: tuple[tuple[str, float], ...] = (
    ("compute", 1.25),
    ("gpu-training", 4.80),
    ("object-storage", 0.35),
    ("managed-sql", 2.10),
)

REGIONS: tuple[str, ...] = ("us-east", "eu-west", "ap-south")

COST_CENTERS: dict[str, str] = {
    "platform": "cc-core",
    "data-eng": "cc-data",
    "ml-infra": "cc-ai",
    "product-api": "cc-web",
}


class SyntheticFinOpsGenerator:
    """Deterministic generator for synthetic FinOps usage events and team budgets."""

    def generate_initial_budgets(self) -> list[TeamBudget]:
        return [
            TeamBudget(
                team=team,
                budget_cap_usd=cap,
                allocated_spend_usd=0.0,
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
            usage_units = round(12.0 + ((idx * 7) % 35) + 0.5 * (idx % 4), 2)
            cost_usd = round(usage_units * unit_price, 2)
            billing_cycle = cycles[idx % len(cycles)]
            events.append(
                UsageEvent(
                    event_id=event_id,
                    team=team,
                    service=service,
                    region=region,
                    usage_units=usage_units,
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
            usage_units = round(18.0 + (offset * 3.5), 2)
            cost_usd = round(usage_units * unit_price, 2)
            events.append(
                UsageEvent(
                    event_id=event_id,
                    team=team,
                    service=service,
                    region=region,
                    usage_units=usage_units,
                    unit_price_usd=unit_price,
                    cost_usd=cost_usd,
                    billing_cycle=billing_cycle,
                )
            )
        return events
