"""Faiths, houses of worship, conversion and land-grab rackets, and the deep state."""

from __future__ import annotations

import random

from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.models import Agent, Village
from app.deep_state import bust_chance, deep_state_step, factions
from app.religion import FAITHS, MAJOR_FAITHS, NONE, assign_faiths, charity, conversions, land_grab, worship


def _village(key: str = CAPITALIST, n: int = 12) -> Village:
    v = Village(key=key, name="Testville", ideology="x", policy=None)
    for i in range(n):
        v.agents.append(Agent(id=i, name=f"A{i}", village=key, age=30, health=80, energy=80, wealth=50, skill=1.0))
    v.houses = {f: 0.0 for f in MAJOR_FAITHS}
    return v


def test_six_major_faiths_each_with_its_own_house_of_worship() -> None:
    assert set(MAJOR_FAITHS) == {"hinduism", "islam", "christianity", "buddhism", "sikhism", "judaism"}
    houses = {FAITHS[f]["house"] for f in MAJOR_FAITHS}
    assert houses == {"Temple", "Mosque", "Church", "Vihara", "Gurdwara", "Synagogue"}
    assert NONE in FAITHS


def test_every_village_starts_with_every_faith_and_state_atheism_has_more_unbelievers() -> None:
    sim = Simulation(seed=1)
    for v in sim.villages.values():
        faiths = {a.religion for a in v.agents}
        assert set(MAJOR_FAITHS) <= faiths
        assert all(0.0 <= a.devotion <= 1.0 for a in v.agents)
    none = {k: sum(a.religion == NONE for a in v.agents) for k, v in sim.villages.items()}
    assert none[SOCIALIST] > none[CAPITALIST]


def test_worship_funds_houses_and_heals() -> None:
    v = _village()
    assign_faiths(v.agents, command=False, rng=random.Random(0))
    for a in v.agents:
        a.devotion = 1.0
    events = worship(1, v, command=False, rng=random.Random(1))
    assert [e.type for e in events] == ["WORSHIP"]
    assert sum(v.houses.values()) > 0
    believers = [a for a in v.agents if a.religion != NONE]
    assert all(a.health > 80 for a in believers)


def test_charity_helps_poorest_co_religionist() -> None:
    v = _village()
    for a in v.agents:
        a.religion = "sikhism"
    v.agents[3].wealth = 1.0
    v.houses["sikhism"] = 40.0
    events = charity(1, v)
    assert events and events[0].type == "CHARITY" and events[0].agent_id == 3
    assert v.agents[3].wealth > 1.0 and v.houses["sikhism"] < 40.0


def test_conversion_rackets_can_come_from_any_faith() -> None:
    """No faith is singled out: the richest house attracts the racket, whichever faith it is."""
    for faith in MAJOR_FAITHS:
        v = _village()
        for i, a in enumerate(v.agents):
            a.religion = faith if i < 4 else NONE
            a.wealth = 5.0
        v.houses[faith] = 200.0
        coerced = []
        rng = random.Random(3)
        for day in range(1, 60):
            coerced += [e for e in conversions(day, v, command=False, security=0.0, rng=rng)
                        if e.type == "CONVERSION" and e.data["kind"] == "coerced"]
        assert coerced and all(e.data["racket"] == faith for e in coerced)


def test_planned_village_runs_state_atheism_instead_of_a_racket() -> None:
    v = _village(SOCIALIST)
    for a in v.agents:
        a.religion, a.devotion = "christianity", 0.2
    v.houses["christianity"] = 200.0
    events = []
    rng = random.Random(4)
    for day in range(1, 40):
        events += conversions(day, v, command=True, security=0.5, rng=rng)
    kinds = {e.data["kind"] for e in events if e.type == "CONVERSION"}
    assert "state" in kinds and kinds <= {"state", "underground"}
    assert any(a.religion == NONE for a in v.agents)
    assert v.racket is None and v.treasury > 0  # a closed house's funds go to the state


def test_land_mafia_grabs_homes_from_the_poor() -> None:
    v = _village()
    v.land_mafia = 1.0
    v.agents[0].wealth = 500.0  # the boss
    for a in v.agents[1:]:
        a.wealth = 5.0
    grabs = []
    rng = random.Random(5)
    for day in range(1, 20):
        grabs += [e for e in land_grab(day, v, command=False, security=0.0, rng=rng) if e.type == "LAND_GRAB"]
    assert grabs
    victims = {e.agent_id for e in grabs if e.data["target"] == "home"}
    assert victims and all(not a.housed for a in v.agents if a.id in victims)
    assert v.agents[0].wealth > 500.0


def test_deep_state_shields_mafias_and_police_bust_them() -> None:
    assert bust_chance(security=1.0, deep_state=0.0) > bust_chance(security=1.0, deep_state=0.9)
    assert bust_chance(security=1.0, deep_state=0.0) > bust_chance(security=0.0, deep_state=0.0)
    v = _village()
    v.land_mafia = 0.8
    busts = []
    rng = random.Random(6)
    for day in range(1, 80):
        busts += [e for e in land_grab(day, v, command=False, security=1.5, rng=rng) if e.type == "MAFIA_BUST"]
        if busts:
            break
    assert busts and v.land_mafia == 0.0


def test_deep_state_vetoes_the_elected_tax_change() -> None:
    v = _village()
    v.deep_state, v.tax_target = 0.95, 0.30
    v.policy = type("P", (), {"tax_rate": 0.10})()
    events = []
    rng = random.Random(7)
    for day in range(1, 40):
        events += deep_state_step(day, v, command=False, security=0.5, rng=rng)
        if any(e.data.get("kind") == "veto" for e in events):
            break
    assert any(e.type == "DEEP_STATE" and e.data["kind"] == "veto" for e in events)
    assert v.tax_target == 0.10


def test_engine_runs_faith_life_and_reports_it() -> None:
    sim = Simulation(seed=9)
    types = set()
    for _ in range(30):
        types |= {e.type for e in sim.step()}
    assert {"WORSHIP", "CHARITY"} <= types
    m = sim.last_metrics[CAPITALIST]
    assert set(MAJOR_FAITHS) <= set(m["faiths"]) and 0.0 <= m["deep_state"] <= 1.0
    assert "land_mafia" in m and "racket" in m
    state = sim.state()["villages"][CAPITALIST]
    assert set(state["houses"]) == set(MAJOR_FAITHS)


def test_children_inherit_a_parents_faith_and_runs_are_reproducible() -> None:
    a, b = Simulation(seed=11), Simulation(seed=11)
    a.run(40)
    b.run(40)
    assert [x.religion for x in a.villages[CAPITALIST].agents] == [x.religion for x in b.villages[CAPITALIST].agents]
    for v in a.villages.values():
        for e in v.agents:
            assert e.religion in FAITHS


def test_deep_state_factions_differ_by_system() -> None:
    v = _village()
    market = factions(v, command=False, security=1.0)
    assert {"civil service", "intelligence agencies", "military-industrial complex", "banks",
            "corporate lobby"} <= market.keys()
    planned = factions(_village(SOCIALIST), command=True, security=1.0)
    assert {"party secretariat", "state security", "nomenklatura"} <= planned.keys()


def test_military_industrial_complex_wins_arms_deals() -> None:
    v = _village()
    v.deep_state, v.military_fund, v.treasury = 0.95, 1000.0, 400.0
    v.policy = type("P", (), {"tax_rate": 0.10})()
    deals = []
    rng = random.Random(8)
    for day in range(1, 60):
        deals += [e for e in deep_state_step(day, v, command=False, security=0.0, rng=rng)
                  if e.data.get("kind") == "arms_deal"]
        if deals:
            break
    assert deals and deals[0].data["faction"] == "military-industrial complex" and v.military_fund > 1000.0


def test_preset_faith_shares_devotion_folk_rites_and_an_atheist_party() -> None:
    import random as _r
    from statistics import mean
    from app.engine import SOCIALIST, CAPITALIST, SimConfig, Simulation
    from app.religion import NONE, worship
    s = Simulation(config=SimConfig(seed=3, population=40, socialist_preset="china", capitalist_preset="india"))
    china, india = s.villages[SOCIALIST], s.villages[CAPITALIST]
    share = lambda v, f: sum(a.religion == f for a in v.agents) / len(v.agents)
    # India: Hindu ~80%, Muslim ~15%, deeply devout. China: ~90% unaffiliated.
    assert 0.65 <= share(india, "hinduism") <= 0.9 and 0.08 <= share(india, "islam") <= 0.25
    assert share(china, NONE) >= 0.8
    assert mean(a.devotion for a in india.agents if a.religion != NONE) > 0.6
    # Party members may not practise a religion.
    assert all(a.religion == NONE for a in china.agents if a.role == "cadre" or a.office)
    # Unaffiliated folk practitioners visit temples without joining a faith, and informants ignore it.
    folk = [a for a in china.agents if a.religion == NONE and a.devotion > 0]
    assert folk
    for a in folk:
        a.devotion = 1.0
    loyal = {a.id: a.loyalty for a in folk}
    ev = worship(1, china, command=True, rng=_r.Random(1))
    assert ev and ev[0].data["attendance"].get("folk", 0) >= len(folk)
    assert all(a.loyalty == loyal[a.id] for a in folk)
