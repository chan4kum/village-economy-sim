"""Technology eras and resources, cyber war, left-right politics, the Global South and the working class."""

from __future__ import annotations

import random
from statistics import mean

from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.models import Agent, Village
from app.nation import strength
from app.world import ERAS, World, assign_lean, labour_step


def _village(key: str, n: int = 10, **kw) -> Village:
    v = Village(key=key, name=key.title(), ideology="x", policy=None, treasury=300.0)
    for i in range(n):
        base = dict(id=i + (0 if key == SOCIALIST else 100), name=f"{key[0]}{i}", village=key, age=30, health=90,
                    energy=90, wealth=50, skill=2.0)
        v.agents.append(Agent(**{**base, **kw}))
    return v


def test_innovation_moves_the_world_through_resource_eras_and_arms_the_scientific() -> None:
    world, v = World(), _village(CAPITALIST, soldier=True)
    weak = strength(v)
    events = []
    for day in range(1, 50):
        events += world.advance(day, innovations=10)
    assert world.era == len(ERAS) - 1 and [e.data["era"] for e in events if e.type == "TECH"]
    world.arm(v)
    assert strength(v) > weak


def test_cyber_attacks_black_out_grids_only_in_the_digital_age() -> None:
    villages = {SOCIALIST: _village(SOCIALIST), CAPITALIST: _village(CAPITALIST)}
    early, late = World(), World(era=len(ERAS) - 1)
    rng = random.Random(1)
    assert not [e for d in range(1, 60) for e in early.cyber(d, villages, 0.9, rng)]
    hits = [e for d in range(1, 60) for e in late.cyber(d, villages, 0.9, rng)]
    assert hits and all(e.data["kind"] == "cyber" for e in hits)


def test_left_right_lean_follows_class_and_tradition() -> None:
    rng = random.Random(2)
    def avg(**kw) -> float:
        xs = []
        for i in range(300):
            a = Agent(id=i, name="x", village=CAPITALIST, age=30, health=90, energy=90, wealth=50, skill=1, **kw)
            assign_lean(a, rng)
            xs.append(a.left_right)
        return mean(xs)
    assert avg(role="capitalist") > avg(role="worker")
    assert avg(conservatism=0.9) > avg(conservatism=0.1)


def test_global_south_leans_away_from_imperialists_and_pays_its_friends() -> None:
    command, market = _village(SOCIALIST), _village(CAPITALIST)
    for a in market.agents:
        a.imperialism = a.nationalism = 0.95
    for a in command.agents:
        a.imperialism = a.nationalism = 0.1
    world, rng, events = World(), random.Random(3), []
    for day in range(1, 60):
        events += world.court_south(day, command, market, occupier=None, rng=rng)
    assert world.south_alignment < 0  # leans to the less imperial planned bloc
    assert -1.0 <= world.south_alignment <= 1.0
    assert any(e.type == "GLOBAL_SOUTH" and e.data.get("demand") for e in events)


def test_working_class_urbanises_wins_reforms_and_meets_automation() -> None:
    v = _village(CAPITALIST, persona="farmer", role="worker", employer_id=1)
    v.labor_protection = 0.5
    rng, kinds = random.Random(4), []
    for day in range(1, 120):
        kinds += [e.data["kind"] for e in labour_step(day, v, command=False, era=len(ERAS) - 1, strikes_won=1, rng=rng)]
    assert {"urbanise", "reform", "automation"} <= set(kinds)
    assert v.labor_protection > 0.5
    assert any(a.persona == "factory_worker" for a in v.agents)


def test_engine_reports_the_wider_world() -> None:
    sim = Simulation(seed=7)
    sim.run(30)
    w = sim.state()["world"]
    assert {"era", "era_name", "resource", "south_alignment"} <= w.keys()
    assert "political_lean" in sim.last_metrics[CAPITALIST]


def test_surplus_value_radicalises_workers_and_shortages_turn_planners_to_markets() -> None:
    from app.world import theory_step
    market = _village(CAPITALIST, role="worker")
    for _ in range(30):
        theory_step(market, command=False, gdp=100.0, profit=60.0, shortage=0.0)
    assert mean(a.left_right for a in market.alive_agents()) < -0.2  # Marx: class consciousness
    planned = _village(SOCIALIST, role="worker")
    for _ in range(30):
        theory_step(planned, command=True, gdp=100.0, profit=0.0, shortage=0.6)
    assert mean(a.left_right for a in planned.alive_agents()) > 0.2  # Hayek: the calculation problem
    calm = _village(CAPITALIST, role="worker")
    out = theory_step(calm, command=False, gdp=100.0, profit=10.0, shortage=0.0)
    assert out == {"surplus_value": 0.1, "calculation_gap": 0.0}


def test_collapse_warning_when_shocks_meet_captured_elites_and_eroded_trust() -> None:
    from app.world import collapse_watch, fragility
    calm = _village(CAPITALIST)
    calm.trust, calm.deep_state, calm.stability = 0.9, 0.1, 90.0
    assert fragility(calm, shock=False) < 0.3
    assert collapse_watch(1, calm, shock=False) == []
    brittle = _village(CAPITALIST)
    brittle.trust, brittle.deep_state, brittle.stability, brittle.at_war = 0.2, 0.8, 15.0, True
    for i, a in enumerate(brittle.agents):
        a.wealth = 500.0 if i == 0 else 1.0
    assert fragility(brittle, shock=True) > 0.6
    ev = collapse_watch(1, brittle, shock=True)
    assert ev and ev[0].type == "SOCIETY" and brittle.stability < 15.0
    assert collapse_watch(2, brittle, shock=True) == []  # one warning per crisis, not every day
