"""Where output comes from and what it costs: sector accounts, growth statistics,
marketing, and pollution (an externality neither system prices on its own).

* Sectors: each agent's daily output is booked to manufacturing, agriculture,
  product sales, science & technology, health, the public sector, services or the
  informal economy, by persona and action (innovation always counts as science & tech).
* Growth: week-on-week GDP growth, 30-day population growth, the birth rate (births
  per 100 people per 30 days) and a fertility rate (births per 100 adults aged 18-45
  per 30 days; the model has no sexes, so this is a stylised stand-in for TFR).
* Marketing: market-village owners buy ads; sales are pulled from consumers, which
  concentrates wealth. The planned village has no ad market.
* Pollution: factories and farms emit; regulation (labour/environmental law and a
  free press) cleans up in the market village, while in the planned village the state
  is producer and regulator, so only citizens' freedom to complain does. Pollution
  wears down health. All rates are stylised.
"""

from __future__ import annotations

import random
from collections import deque
from statistics import mean

from .models import Agent, DayEvent, Village

SECTORS = ("manufacturing", "agriculture", "product_sales", "science_tech", "health", "public", "services",
           "informal")
PERSONA_SECTOR = {
    "factory_worker": "manufacturing", "farmer": "agriculture", "merchant": "product_sales",
    "businessman": "product_sales", "entrepreneur": "product_sales", "scientist": "science_tech",
    "doctor": "health", "official": "public", "prime_minister": "public", "home_minister": "public",
    "foreign_minister": "public", "economics_minister": "public", "central_banker": "public",
    "budget_officer": "public", "tax_commissioner": "public", "bank_lobbyist": "services",
    "rating_analyst": "services", "state_planner": "public", "price_controller": "public",
    "party_ideologue": "public",
}
WINDOW = 30


def sector_of(agent: Agent, action: str) -> str:
    """The sector an agent's output counts towards today."""
    if action == "innovate":
        return "science_tech"
    if action == "black_market":
        return "informal"
    return PERSONA_SECTOR.get(agent.persona, "services")


def sector_output(agents: list[Agent], outputs: dict[int, float], actions: dict[int, str],
                  sales: float = 0.0) -> dict[str, float]:
    """Output per sector, plus marketing-driven product sales."""
    out = {s: 0.0 for s in SECTORS}
    for a in agents:
        out[sector_of(a, actions.get(a.id, ""))] += max(0.0, outputs.get(a.id, 0.0))
    out["product_sales"] += sales
    return {k: round(x, 1) for k, x in out.items()}


class Accounts:
    """A village's daily record, for growth statistics."""

    def __init__(self) -> None:
        self.days: deque[tuple[float, int, int, int]] = deque(maxlen=2 * WINDOW)

    def record(self, day: int, gdp: float, population: int, births: int, fertile_adults: int) -> None:
        self.days.append((gdp, population, births, fertile_adults))

    def stats(self) -> dict[str, float]:
        d = list(self.days)
        gdp = [x[0] for x in d]
        recent = d[-WINDOW:]
        growth = mean(gdp[-7:]) / mean(gdp[-14:-7]) - 1 if len(gdp) >= 14 and mean(gdp[-14:-7]) > 0 else 0.0
        pop_then = d[-WINDOW - 1][1] if len(d) > WINDOW else (d[0][1] if d else 0)
        births = sum(x[2] for x in recent)
        avg_pop = mean(x[1] for x in recent) if recent else 0
        avg_fertile = mean(x[3] for x in recent) if recent else 0
        return {"gdp_growth": round(growth, 4),
                "population_growth": round(d[-1][1] / pop_then - 1, 4) if d and pop_then else 0.0,
                "birth_rate": round(100 * births / avg_pop, 2) if avg_pop else 0.0,
                "fertility_rate": round(100 * births / avg_fertile, 2) if avg_fertile else 0.0}


def marketing(day: int, v: Village, command: bool, rng: random.Random) -> tuple[list[DayEvent], float]:
    """Owners buy ads (paid to the village's ad makers) and pull sales from consumers."""
    if command:
        return [], 0.0
    alive = v.alive_agents()
    owners = [a for a in alive if a.role == "capitalist" and a.wealth > 60]
    others = [a for a in alive if a.role != "capitalist"]
    if not owners or not others:
        return [], 0.0
    spent = sold = 0.0
    for owner in owners:
        spend = min(owner.wealth, owner.ad_budget if owner.ad_budget is not None else min(6.0, 0.03 * owner.wealth))
        if spend <= 0:
            continue  # the owner chose not to advertise
        maker = rng.choice(others)  # copywriters, designers, influencers
        owner.wealth -= spend
        maker.wealth += spend
        target = spend * rng.uniform(1.2, 2.0) * (0.5 if "consumer" in v.agencies else 1.0)  # a watchdog curbs hype
        buyers = [a for a in others if a.wealth > 20]
        for b in buyers:
            pay = min(target / len(buyers), 0.05 * b.wealth)
            b.wealth -= pay
            owner.wealth += pay
            sold += pay
        spent += spend
    events = []
    if day % 3 == 0 and spent:
        events.append(DayEvent(day, "MARKETING", v.key,
                               f"Ad campaigns cost ${spent:.0f} and pulled ${sold:.0f} of sales from shoppers",
                               amount=sold, data={"kind": "ads", "spent": round(spent, 1), "sales": round(sold, 1)}))
    return events, sold


def pollution_step(day: int, v: Village, manufacturing: float, command: bool,
                   agriculture: float = 0.0) -> list[DayEvent]:
    """Emissions accumulate; regulation (or, under a state monopoly, free complaint) cleans up."""
    regulation = 0.5 * v.freedom if command else (v.labor_protection + v.freedom) / 2
    if "environment" in v.agencies:
        regulation += 0.5  # a dedicated agency enforces clean-up
    before = v.pollution
    v.pollution += 0.00002 * manufacturing + 0.00001 * agriculture
    v.pollution = max(0.0, min(1.0, v.pollution - v.pollution * (0.01 + 0.08 * regulation)))
    for a in v.alive_agents():
        a.health = max(0.0, a.health - 3.0 * v.pollution)
    if before < 0.15 <= v.pollution:
        who = "state factories answer to no one" if command else "firms dump costs on the public"
        return [DayEvent(day, "POLLUTION", v.key, f"Smog over {v.name}: {who} (pollution {v.pollution:.0%})",
                         data={"kind": "smog", "pollution": round(v.pollution, 3)})]
    return []
