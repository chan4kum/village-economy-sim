"""Marriage and family support, and the hunger to rule."""

from __future__ import annotations

import random

from app.engine import CAPITALIST, Simulation
from app.family import assign_power_hunger, coup_margin, family_step
from app.models import Agent, Village


def _a(i: int, **kw) -> Agent:
    return Agent(**{**dict(id=i, name=f"A{i}", village=CAPITALIST, age=30, health=90, energy=90, wealth=50,
                           skill=1.0), **kw})


def test_adults_marry_prefer_their_own_faith_and_spouses_support_each_other() -> None:
    v = Village(CAPITALIST, "F", "x", None)
    v.agents = [_a(i, religion="hinduism" if i % 2 else "islam", wealth=10.0 if i < 4 else 90.0) for i in range(12)]
    rng, events = random.Random(1), []
    for day in range(1, 120):
        events += family_step(day, v, rng)
    couples = {(a.id, a.spouse_id) for a in v.agents if a.spouse_id is not None}
    assert couples and all((s, a) in couples for a, s in couples)  # marriage is mutual
    weddings = [e for e in events if e.type == "MARRIAGE"]
    same = sum(e.data["same_faith"] for e in weddings)
    assert same > len(weddings) / 2
    before = sum(a.wealth for a in v.agents)
    family_step(200, v, rng)
    assert abs(sum(a.wealth for a in v.agents) - before) < 1e-6  # support moves money, never creates it


def test_births_come_from_married_couples() -> None:
    sim = Simulation(seed=3)
    events = sim.run(60)
    births = [e for e in events if e.type == "BIRTH"]
    married = [e for e in events if e.type == "MARRIAGE"]
    assert married and births
    agents = {a.id: a for v in sim.villages.values() for a in v.agents + v.dead}
    from_couples = [e for e in births if len(e.data["parents"]) == 2
                    and agents[e.data["parents"][0]].spouse_id == e.data["parents"][1]]
    assert len(from_couples) >= len(births) / 2


def test_the_hungry_for_power_climb_and_strike_sooner() -> None:
    rng = random.Random(2)
    def avg(persona: str) -> float:
        xs = []
        for i in range(200):
            a = _a(i, persona=persona)
            assign_power_hunger(a, rng)
            xs.append(a.power_hunger)
        return sum(xs) / len(xs)
    assert avg("prime_minister") > avg("factory_worker") > avg("retiree")
    assert coup_margin(0.9) < coup_margin(0.5) < coup_margin(0.1)
