"""Cold-war espionage: moles, tech theft, propaganda, active measures, sabotage, counter-intelligence."""

from __future__ import annotations

import random

from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.espionage import spy_step
from app.models import Agent, Village


def _pair() -> dict[str, Village]:
    out = {}
    for key in (SOCIALIST, CAPITALIST):
        v = Village(key=key, name=key.title(), ideology="x", policy=None, treasury=300.0)
        for i in range(15):
            v.agents.append(Agent(id=i + (0 if key == SOCIALIST else 100), name=f"{key[0]}{i}", village=key,
                                  age=40, health=90, energy=90, wealth=50, skill=1.0 if key == SOCIALIST else 2.0,
                                  loyalty=0.1, office="foreign_minister" if i == 0 else None))
        v.military_fund = 200.0
        out[key] = v
    return out


def _run(days: int, security: float = 0.5, tension: float = 0.8, seed: int = 1) -> tuple[dict[str, Village], list]:
    villages, rng, events = _pair(), random.Random(seed), []
    for day in range(1, days):
        events += spy_step(day, villages, {SOCIALIST: True, CAPITALIST: False},
                           {SOCIALIST: security, CAPITALIST: security}, tension, rng)
    return villages, events


def test_spymasters_recruit_disillusioned_insiders_as_moles() -> None:
    villages, events = _run(40)
    recruits = [e for e in events if e.type == "ESPIONAGE" and e.data["kind"] == "recruit"]
    assert recruits
    moles = [a for v in villages.values() for a in v.agents if a.mole_for]
    assert all(a.mole_for != a.village for a in moles)


def test_moles_steal_technology_and_military_secrets() -> None:
    villages, events = _run(80)
    kinds = {e.data["kind"] for e in events if e.type == "ESPIONAGE"}
    assert "tech_theft" in kinds or "secrets" in kinds
    if "tech_theft" in kinds:
        assert max(a.skill for a in villages[SOCIALIST].agents) > 1.0


def test_propaganda_and_active_measures_weaken_each_side() -> None:
    villages, events = _run(60)
    kinds = {e.data["kind"] for e in events if e.type == "ESPIONAGE"}
    assert {"propaganda", "active_measures"} <= kinds
    assert villages[CAPITALIST].stability < 70.0
    assert villages[SOCIALIST].movement > 0


def test_counter_intelligence_catches_moles() -> None:
    _, events = _run(150, security=1.5)
    assert any(e.data["kind"] == "caught" for e in events if e.type == "ESPIONAGE")


def test_no_spying_in_a_thaw() -> None:
    _, events = _run(60, tension=0.0)
    assert not [e for e in events if e.type == "ESPIONAGE" and e.data["kind"] != "propaganda"]


def test_engine_runs_the_spy_war() -> None:
    sim = Simulation(seed=4)
    sim.trade.tension = 0.9
    seen = set()
    for _ in range(60):
        seen |= {e.type for e in sim.step()}
    assert "ESPIONAGE" in seen
    assert "moles" in sim.last_metrics[SOCIALIST]
