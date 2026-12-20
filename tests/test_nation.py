"""Mindsets (nationalism, conservatism, imperialism, competitiveness), armies and wars."""

from __future__ import annotations

import random
from statistics import mean

from app.actions import INNOVATE, MIGRATE, WORK, EconomyContext, score_actions
from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.models import Agent, Village
from app.nation import TRAITS, WarRoom, ambition, assign_mindset, recruit, strength, territory_step


def _agent(i: int = 1, **kw) -> Agent:
    base = dict(id=i, name=f"A{i}", village=CAPITALIST, age=30, health=90, energy=90, wealth=60, skill=1.5)
    return Agent(**{**base, **kw})


def _ctx(**kw) -> EconomyContext:
    base = dict(day=3, tax_rate=0.7, other_tax_rate=0.1, safety_net=False, other_safety_net=False,
                expected_stipend=0.0, base_income=10.0, living_cost=5.0, avg_earnings=10.0, other_avg_earnings=10.0)
    return EconomyContext(**{**base, **kw})


def _village(key: str, n: int, treasury: float = 500.0, imperial: float = 0.5) -> Village:
    v = Village(key=key, name=key, ideology="x", policy=None, treasury=treasury)
    for i in range(n):
        a = _agent(i + (0 if key == SOCIALIST else 1000), village=key, age=25)
        a.nationalism = a.imperialism = imperial
        v.agents.append(a)
    return v


def test_every_agent_has_four_mindset_traits_shaped_by_persona() -> None:
    rng = random.Random(1)
    sim = Simulation(seed=1)
    for v in sim.villages.values():
        for a in v.agents:
            assert all(0.0 <= getattr(a, t) <= 1.0 for t in TRAITS)
    def avg(persona: str, trait: str) -> float:
        xs = []
        for _ in range(300):
            a = _agent(persona=persona)
            assign_mindset(a, rng, command=False)
            xs.append(getattr(a, trait))
        return mean(xs)
    assert avg("entrepreneur", "competitiveness") > avg("retiree", "competitiveness")
    assert avg("retiree", "conservatism") > avg("entrepreneur", "conservatism")
    assert avg("official", "nationalism") > avg("free_rider", "nationalism")


def test_nationalists_stay_conservatives_avoid_risk_competitors_push_when_losing() -> None:
    ctx = _ctx()
    cosmo, patriot = _agent(nationalism=0.0), _agent(nationalism=1.0)
    assert score_actions(patriot, ctx)[MIGRATE] < score_actions(cosmo, ctx)[MIGRATE]
    bold, cautious = _agent(conservatism=0.0), _agent(conservatism=1.0)
    assert score_actions(cautious, ctx)[INNOVATE] < score_actions(bold, ctx)[INNOVATE]
    losing = _ctx(avg_earnings=10.0, other_avg_earnings=20.0)
    keen, calm = _agent(competitiveness=1.0), _agent(competitiveness=0.0)
    assert score_actions(keen, losing)[WORK] > score_actions(calm, losing)[WORK]
    assert score_actions(keen, ctx)[WORK] == score_actions(calm, ctx)[WORK]  # no rivalry when level


def test_ambitious_villages_raise_bigger_paid_armies() -> None:
    hawk, dove = _village(CAPITALIST, 60, imperial=0.9), _village(SOCIALIST, 60, imperial=0.1)  # big enough to clear the 5-soldier floor
    assert ambition(hawk) > ambition(dove)
    recruit(1, hawk)
    recruit(1, dove)
    assert sum(a.soldier for a in hawk.agents) > sum(a.soldier for a in dove.agents) >= 1
    assert hawk.treasury < 500.0 and hawk.military_fund > 0
    assert strength(hawk) > strength(dove)


def test_strong_imperial_village_declares_war_fights_and_makes_peace() -> None:
    hawk, dove = _village(CAPITALIST, 30, imperial=0.95), _village(SOCIALIST, 20, imperial=0.1)
    room, rng = WarRoom(), random.Random(2)
    kinds, dead = [], []
    for day in range(1, 200):
        recruit(day, hawk)
        recruit(day, dove)
        events, casualties = room.run(day, {CAPITALIST: hawk, SOCIALIST: dove}, tension=0.9, rng=rng)
        kinds += [e.data["kind"] for e in events if e.type == "WAR"]
        dead += casualties
        if "peace" in kinds:
            break
    assert kinds[0] == "declare" and "battle" in kinds and kinds[-1] == "peace"
    assert room.wars == 1 and not room.active
    assert dead and all(a.soldier for _, a in dead)


def test_no_war_without_tension() -> None:
    hawk, dove = _village(CAPITALIST, 30, imperial=0.95), _village(SOCIALIST, 20, imperial=0.1)
    room, rng = WarRoom(), random.Random(3)
    for day in range(1, 100):
        recruit(day, hawk)
        recruit(day, dove)
        room.run(day, {CAPITALIST: hawk, SOCIALIST: dove}, tension=0.1, rng=rng)
    assert room.wars == 0


def test_engine_wars_kill_in_battle_embargo_trade_and_report_mindsets() -> None:
    sim = Simulation(seed=5)
    for a in sim.villages[CAPITALIST].agents:
        a.imperialism = a.nationalism = 0.95
    sim.trade.tension = 0.95
    seen_war = False
    for _ in range(120):
        events = sim.step()
        if sim.war.active:
            seen_war = True
            assert sim.trade.tension == 1.0
        if any(e.type == "DEATH" and e.data.get("cause") == "battle" for e in events):
            break
    assert seen_war
    m = sim.last_metrics[CAPITALIST]
    assert all(0.0 <= m[t] <= 1.0 for t in TRAITS)
    assert {"soldiers", "army_strength", "at_war", "ambition"} <= m.keys()
    assert "war" in sim.state()


# --- territory, irredentism, civic vs ethnic nationalism -------------------------------------




def test_victory_annexes_land_and_the_loser_nurses_a_claim() -> None:
    win, lose = _village(CAPITALIST, 10), _village(SOCIALIST, 10)
    win.territory = lose.territory = 10
    win.policy = type("P", (), {"tax_rate": 0.1})()
    lose.tax_band = (0.05, 0.9)
    room = WarRoom(active=True, attacker=CAPITALIST, defender=SOCIALIST, start_strength={CAPITALIST: 10, SOCIALIST: 10})
    before = ambition(lose)
    event = room._peace(30, {CAPITALIST: win, SOCIALIST: lose}, {CAPITALIST: 9.0, SOCIALIST: 2.0}, [SOCIALIST])
    assert event.data["annexed"] == 2 and win.territory == 12 and lose.territory == 8
    assert lose.claim == 2 and ambition(lose) > before  # irredentism


def test_land_yields_resources() -> None:
    v = _village(CAPITALIST, 10, treasury=0.0)
    territory_step(1, v, random.Random(1))
    assert v.treasury > 0


def test_high_nationalism_turns_ethnic_and_minorities_demand_autonomy() -> None:
    v = _village(CAPITALIST, 20, imperial=0.9)  # nationalism 0.9 too
    for i, a in enumerate(v.agents):
        a.religion = "hinduism" if i < 12 else "judaism"
        a.loyalty = 0.5
    rng, events = random.Random(2), []
    for day in range(1, 80):
        events += territory_step(day, v, rng)
    assert v.nation_type == "ethnic"
    minorities = [a for a in v.agents if a.religion == "judaism"]
    assert all(a.loyalty < 0.5 for a in minorities)
    assert any(e.type == "MINORITY" and e.data["kind"] == "autonomy" for e in events)


def test_civic_nation_integrates_migrants() -> None:
    sim = Simulation(seed=3)
    cap = sim.villages[CAPITALIST]
    assert cap.nation_type == "civic"
    mover = sim.villages[SOCIALIST].agents[0]
    mover.loyalty = 0.1
    sim._move(mover, sim.villages[SOCIALIST], cap)
    assert mover.loyalty >= 0.5
