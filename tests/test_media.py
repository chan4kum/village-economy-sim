"""Information warfare: framing, flooding the zone, soft power, censorship, outrage algorithms, deepfakes."""

from __future__ import annotations

import random

from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.media import media_step
from app.models import Agent, Village

COMMAND = {SOCIALIST: True, CAPITALIST: False}


def _pair() -> dict[str, Village]:
    out = {}
    for key in (SOCIALIST, CAPITALIST):
        v = Village(key=key, name=key.title(), ideology="x", policy=None)
        for i in range(10):
            v.agents.append(Agent(id=i + (0 if key == SOCIALIST else 100), name=f"{key[0]}{i}", village=key, age=30,
                                  health=90, energy=90, wealth=50, skill=1.0, loyalty=0.3))
        out[key] = v
    return out


def _run(days: int, tension: float, at_war: bool = False, seed: int = 1) -> tuple[dict[str, Village], list]:
    villages, rng, events = _pair(), random.Random(seed), []
    for day in range(1, days):
        events += media_step(day, villages, COMMAND, tension, at_war, rng)
    return villages, events


def kinds(events: list) -> set[str]:
    return {e.data["kind"] for e in events if e.type == "MEDIA"}


def test_outrage_algorithms_and_foreign_bots_polarise_and_erode_trust() -> None:
    calm, _ = _run(40, tension=0.0)
    hot, events = _run(40, tension=0.9)
    assert hot[CAPITALIST].polarisation > calm[CAPITALIST].polarisation
    assert hot[CAPITALIST].trust < calm[CAPITALIST].trust
    assert {"bots", "outrage"} <= kinds(events)


def test_deepfakes_land_on_election_eve() -> None:
    _, events = _run(60, tension=0.9)
    fakes = [e for e in events if e.type == "MEDIA" and e.data["kind"] == "deepfake"]
    assert fakes and all(e.day % 7 == 6 and e.village == CAPITALIST for e in fakes)


def test_soft_power_seeps_in_and_censors_ban_it() -> None:
    villages, events = _run(60, tension=0.2)
    assert "soft_power" in kinds(events) and villages[SOCIALIST].movement > 0
    villages = _pair()
    villages[SOCIALIST].surveillance = 1.0
    rng, ev = random.Random(2), []
    for day in range(1, 60):
        ev += media_step(day, villages, COMMAND, 0.2, False, rng)
    assert "ban" in kinds(ev)


def test_war_coverage_rallies_each_side() -> None:
    villages, events = _run(5, tension=1.0, at_war=True)
    assert "war_framing" in kinds(events)
    assert all(v.stability > 65 for v in villages.values())


def test_engine_reports_trust_and_polarisation() -> None:
    sim = Simulation(seed=6)
    sim.run(20)
    for m in sim.last_metrics.values():
        assert 0.0 <= m["trust"] <= 1.0 and 0.0 <= m["polarisation"] <= 1.0
