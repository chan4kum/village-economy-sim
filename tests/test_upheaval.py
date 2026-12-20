"""Militancy (any ideology), counter-terrorism, revolution, reform/collapse and occupation."""

from __future__ import annotations

import random

from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.models import Agent, Village
from app.nation import WarRoom
from app.upheaval import cell_ideology, cohesion, grievance, militancy_step, revolution_step


def _village(key: str = CAPITALIST, n: int = 20, **agent_kw) -> Village:
    v = Village(key=key, name=key.title(), ideology="x", policy=type("P", (), {"tax_rate": 0.1})(), treasury=200.0)
    for i in range(n):
        kw = dict(id=i + (0 if key == SOCIALIST else 500), name=f"A{i}", village=key, age=30, health=90,
                  energy=90, wealth=50.0, skill=1.0)
        v.agents.append(Agent(**{**kw, **agent_kw}))
    v.tax_band, v.tax_target = (0.05, 0.6), 0.1
    return v


def _aggrieve(v: Village) -> None:
    for i, a in enumerate(v.agents):
        a.wealth = 2.0 if i else 2000.0  # one tycoon, everyone else broke
        a.housed = i % 2 == 0
        a.loyalty = 0.1


def test_grievance_and_cohesion_respond_to_conditions() -> None:
    calm, angry = _village(), _village()
    _aggrieve(angry)
    assert grievance(angry) > grievance(calm)
    learned, unschooled = _village(skill=2.0), _village(skill=0.5)
    assert cohesion(learned, tension=0.1) > cohesion(unschooled, tension=0.9)


def test_militancy_is_not_tied_to_any_one_faith() -> None:
    labels = set()
    for faith in ("hinduism", "islam", "christianity", "buddhism", "sikhism", "judaism"):
        v = _village(religion=faith, devotion=0.95, nationalism=0.1)
        _aggrieve(v)
        labels.add(cell_ideology(v))
    assert len(labels) == 6  # each faith's extremists are possible, none singled out
    v = _village(religion="none", devotion=0.0, nationalism=0.95)
    _aggrieve(v)
    assert cell_ideology(v) == "ultra-nationalist"
    v = _village(religion="none", devotion=0.0, nationalism=0.1)
    _aggrieve(v)
    assert cell_ideology(v) == "revolutionary"


def test_grievance_and_foreign_sponsors_breed_attacks() -> None:
    v, rival = _village(), _village(SOCIALIST)
    _aggrieve(v)
    rival.deep_state = 0.9  # a rival's security organs back the cells
    rng, kinds, victims = random.Random(1), [], []
    for day in range(1, 80):
        events, dead = militancy_step(day, v, rival, tension=0.9, security=0.0, command=False, rng=rng)
        kinds += [e.data["kind"] for e in events if e.type == "MILITANCY"]
        victims += dead
    assert "attack" in kinds and victims
    assert all(a.alive for a in victims)  # the engine, not this module, records deaths


def test_cohesion_buffers_radicalisation() -> None:
    def final(skill: float, tension: float) -> float:
        v, rival = _village(skill=skill), _village(SOCIALIST)
        _aggrieve(v)
        v.stability = 90.0
        rng = random.Random(2)
        for day in range(1, 30):
            militancy_step(day, v, rival, tension=tension, security=0.0, command=False, rng=rng)
        return v.insurgency
    assert final(skill=2.5, tension=0.0) < final(skill=0.4, tension=0.9)


def test_heavy_handed_crackdowns_backfire() -> None:
    v, rival = _village(SOCIALIST), _village()
    _aggrieve(v)
    v.insurgency, v.deep_state = 0.6, 0.9
    before = sum(a.loyalty for a in v.agents)
    rng, kinds = random.Random(3), []
    for day in range(1, 40):
        events, _ = militancy_step(day, v, rival, tension=0.2, security=1.0, command=True, rng=rng)
        kinds += [e.data["kind"] for e in events if e.type == "COUNTER_TERROR"]
    assert "crackdown" in kinds
    assert sum(a.loyalty for a in v.agents) <= before


def test_intelligence_led_raids_shrink_cells() -> None:
    v, rival = _village(), _village(SOCIALIST)
    v.insurgency = 0.8
    rng, raids = random.Random(4), []
    for day in range(1, 40):
        events, _ = militancy_step(day, v, rival, tension=0.0, security=1.5, command=False, rng=rng)
        raids += [e for e in events if e.type == "COUNTER_TERROR" and e.data["kind"] == "raid"]
    assert raids and v.insurgency < 0.8


def test_revolution_redistributes_land_in_an_unequal_market_village() -> None:
    v, rival = _village(), _village(SOCIALIST)
    _aggrieve(v)
    v.stability, rng, events = 20.0, random.Random(5), []
    for day in range(1, 120):
        events += revolution_step(day, v, rival, command=False, rng=rng)
        if any(e.type == "REVOLUTION" for e in events):
            break
    rev = [e for e in events if e.type == "REVOLUTION"]
    assert rev and rev[0].data["kind"] == "revolution"
    assert v.agents[0].wealth < 2000.0 and min(a.wealth for a in v.agents[1:]) > 2.0
    assert all(a.housed for a in v.agents) and v.tax_target > 0.1


def test_stagnant_planned_village_reforms_or_collapses() -> None:
    def outcome(stability: float) -> str:
        v, rival = _village(SOCIALIST), _village()
        v.last_gdp, rival.last_gdp, v.shortage_index, v.stability = 100.0, 1000.0, 0.5, stability
        for a in v.agents:
            a.loyalty = 0.1
        rng = random.Random(6)
        for day in range(1, 150):
            for e in revolution_step(day, v, rival, command=True, rng=rng):
                if e.type == "REVOLUTION":
                    assert v.market_reform > 0
                    return e.data["kind"]
        return "none"
    assert outcome(stability=70.0) == "reform"
    assert outcome(stability=10.0) == "collapse"


def test_decisive_victory_installs_a_loyal_government() -> None:
    win, lose = _village(CAPITALIST), _village(SOCIALIST)
    win.policy.tax_rate, lose.tax_target, lose.tax_band = 0.1, 0.7, (0.05, 0.9)
    room = WarRoom(active=True, attacker=CAPITALIST, defender=SOCIALIST, start_strength={CAPITALIST: 10, SOCIALIST: 10})
    event = room._peace(30, {CAPITALIST: win, SOCIALIST: lose}, {CAPITALIST: 9.0, SOCIALIST: 2.0}, [SOCIALIST])
    assert event.data["occupation"] is True and lose.tax_target < 0.7


def test_engine_reports_upheaval_metrics() -> None:
    sim = Simulation(seed=3)
    sim.run(40)
    for m in sim.last_metrics.values():
        assert {"insurgency", "movement", "grievance"} <= m.keys()
