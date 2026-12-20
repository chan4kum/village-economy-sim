"""Family and ambition: marriage, spouses supporting each other, and the hunger to rule.

Adults marry, preferring a partner of their own faith and a similar age; spouses
share good and bad fortune (the richer tops up the poorer); children are born to
couples. Spouses are gender-neutral. ``power_hunger`` drives who seeks office:
hungry cadres climb and strike sooner, hungry candidates stand for election.
Weights are stylised.
"""

from __future__ import annotations

import random

from .models import Agent, DayEvent, Village

COUP_MARGIN = 1.15  # a rival needs this multiple of the leader's power (at average hunger)
SUPPORT_SHARE = 0.1  # share of a couple's wealth gap the richer spouse passes over each day
HUNGER_BIAS = {
    "prime_minister": 0.3, "home_minister": 0.25, "foreign_minister": 0.2, "economics_minister": 0.2,
    "party_ideologue": 0.3, "entrepreneur": 0.2, "businessman": 0.15, "official": 0.15, "bank_lobbyist": 0.2,
    "farmer": -0.05, "free_rider": -0.1, "retiree": -0.15, "doctor": -0.05,
}


def assign_power_hunger(agent: Agent, rng: random.Random) -> None:
    """How badly this person wants to rule others (0-1), tilted by persona."""
    agent.power_hunger = round(max(0.0, min(1.0, rng.uniform(0.1, 0.6) + HUNGER_BIAS.get(agent.persona, 0.0))), 3)


def coup_margin(hunger: float) -> float:
    """The power edge a rival needs before striking: the hungrier, the less they wait."""
    return COUP_MARGIN + 0.1 - 0.2 * hunger


def spouse_of(v: Village, agent: Agent) -> Agent | None:
    return next((a for a in v.alive_agents() if a.id == agent.spouse_id), None) if agent.spouse_id else None


def family_step(day: int, v: Village, rng: random.Random) -> list[DayEvent]:
    """Perhaps one wedding a day; then spouses support each other."""
    events: list[DayEvent] = []
    alive = v.alive_agents()
    singles = [a for a in alive if a.spouse_id is None and 20 <= a.age <= 55]
    if len(singles) >= 2 and rng.random() < 0.25:
        a = rng.choice(singles)
        others = [b for b in singles if b is not a]
        weights = [(3.0 if b.religion == a.religion else 1.0) / (1 + abs(b.age - a.age) / 10) for b in others]
        b = rng.choices(others, weights=weights)[0]
        a.spouse_id, b.spouse_id = b.id, a.id
        events.append(DayEvent(day, "MARRIAGE", v.key, f"{a.name} married {b.name}", a.id, a.name,
                               data={"spouse": b.id, "same_faith": a.religion == b.religion}))
    by_id = {a.id: a for a in alive}
    for a in alive:
        b = by_id.get(a.spouse_id) if a.spouse_id else None
        if b is None or a.id > b.id:
            continue
        rich, poor = (a, b) if a.wealth >= b.wealth else (b, a)
        gift = SUPPORT_SHARE * (rich.wealth - poor.wealth) / 2
        rich.wealth -= gift
        poor.wealth += gift
    return events


def widow(v: Village, dead: Agent) -> None:
    """The surviving spouse is single again."""
    for a in v.alive_agents():
        if a.spouse_id == dead.id:
            a.spouse_id = None
