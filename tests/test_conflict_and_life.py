"""Realism pass: planned labour and savings, health and ageing, market stability and budget, conflict and spies."""

from __future__ import annotations

import random

import pytest

from app.cabinet import BUDGET_EVERY, budget_review
from app.command_economy import BOND_FLOOR_DAYS, assign_labour, overhang, state_bonds
from app.conflict import RAID_LOOT, intel, perceived_ratio, raid, resource_trade_war, will_to_rule
from app.deep_state import deep_state_step
from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.espionage import spy_step
from app.globalisation import GlobalDesk
from app.governance import update_stability
from app.health import daily_health, health_ceiling
from app.models import Agent, Village
from app.resources import Commons


def person(i: int, key: str = SOCIALIST, **kw) -> Agent:
    base = dict(id=i, name=f"A{i}", village=key, age=30.0, health=90.0, energy=80.0, wealth=50.0, skill=1.0)
    base.update(kw)
    return Agent(**base)


def village(key: str, n: int = 6, **kw) -> Village:
    v = Village(key, key.title(), "x", None)
    v.agents = [person(i + (0 if key == SOCIALIST else 100), key, **kw) for i in range(n)]
    return v


# --- Redwood Commons: compulsory labour, forced savings ---------------------------------------
def test_the_plan_assigns_idle_able_adults_to_work_but_not_the_sick_old_or_exhausted() -> None:
    rng = random.Random(1)
    able = person(1)
    assigned = sum(assign_labour(able, "rest", rng) == "work_hard" for _ in range(1000))
    assert 820 < assigned < 960  # most are assigned; some absenteeism survives
    for unfit in (person(2, energy=20.0), person(3, health=30.0), person(4, age=70.0), person(5, age=16.0)):
        assert assign_labour(unfit, "rest", rng) == "rest"
    assert assign_labour(able, "innovate", rng) == "innovate"  # only idleness is policed


def test_compulsory_state_bonds_soak_up_savings_into_the_treasury() -> None:
    v = village(SOCIALIST, 4)
    v.agents[0].wealth, v.agents[1].wealth = 900.0, 60.0
    money = v.treasury + sum(a.wealth for a in v.agents)
    before = overhang(v, living_cost=10.0)
    events = state_bonds(10, v, living_cost=10.0)
    assert events and events[0].type == "BONDS" and events[0].data["kind"] == "bonds"
    assert v.agents[1].wealth == 60.0  # small savers are left alone
    assert BOND_FLOOR_DAYS * 10.0 < v.agents[0].wealth < 900.0 and v.agents[0].bonds > 0
    assert v.treasury + sum(a.wealth for a in v.agents) == pytest.approx(money)
    assert overhang(v, living_cost=10.0) < before
    assert state_bonds(11, v, 10.0) == []  # only on subscription days


def test_redwood_works_more_than_it_rests_and_inequality_stays_moderate() -> None:
    sim = Simulation(seed=42)
    work = rest = 0
    for _ in range(100):
        for e in sim.step():
            if e.village != SOCIALIST or e.type not in ("WORK", "REST"):
                continue
            a = sim.agent(e.agent_id)
            if 18 <= a.age < 60 and not a.soldier and not a.office:  # working-age civilians
                work += e.type == "WORK"
                rest += e.type == "REST"
    m = sim.last_metrics[SOCIALIST]
    assert work > 2 * rest  # besides rest days after hard work, idling is rare
    assert m["gini"] < 0.36
    assert sim.villages[SOCIALIST].tax_rate < 0.88  # no longer pinned at the ceiling


# --- Health and ageing ------------------------------------------------------------------------
def test_health_ceiling_falls_with_age_and_illness_strikes_the_old_more() -> None:
    assert health_ceiling(22) == 100.0 and health_ceiling(60) < 90 and health_ceiling(80) < health_ceiling(60)
    young, old = person(1, age=25.0, health=100.0), person(2, age=75.0, health=100.0)
    rng = random.Random(3)
    for _ in range(200):
        daily_health(young, fed=True, worked=False, rng=rng)
        daily_health(old, fed=True, worked=False, rng=rng)
    assert young.health > old.health
    assert old.health <= health_ceiling(75) + 1e-9


def test_average_health_is_no_longer_near_perfect() -> None:
    sim = Simulation(seed=7)
    sim.run(100)
    for key in (SOCIALIST, CAPITALIST):
        assert sim.last_metrics[key]["avg_health"] < 93


# --- Ironport: stability, budget, deep state ------------------------------------------------------
def test_stability_reverts_toward_normal_instead_of_pinning_at_the_limits() -> None:
    v = village(CAPITALIST)
    v.stability = 100.0
    update_stability(v, homeless_rate=0.0, unrest_events=0)
    assert v.stability < 100.0
    v.stability = 10.0
    update_stability(v, homeless_rate=0.05, unrest_events=2)
    assert v.stability > 10.0  # modest unrest cannot sink a recovering village


def test_fiscal_rule_blocks_tax_cuts_while_the_treasury_is_empty() -> None:
    sim = Simulation(seed=3)
    v = sim.villages[CAPITALIST]
    before = v.tax_rate
    v.tax_target, v.treasury = v.tax_band[0], 0.0
    budget_review(v, BUDGET_EVERY, living_cost=10.0)
    assert v.tax_rate >= before
    v.treasury = 100_000.0
    budget_review(v, 2 * BUDGET_EVERY, living_cost=10.0)
    assert v.tax_rate < before  # a full treasury allows the cut


def test_a_free_press_reins_in_the_market_deep_state() -> None:
    def run(freedom: float) -> float:
        v = village(CAPITALIST)
        v.freedom, v.trust, v.deep_state = freedom, 0.7, 0.6
        for d in range(60):
            deep_state_step(d, v, command=False, security=0.5, rng=random.Random(d))
        return v.deep_state
    assert run(0.9) < run(0.1)
    assert run(0.9) < 0.5


def test_ironport_keeps_a_working_state() -> None:
    stab, tax, deep = [], [], []
    for seed in (1, 7, 42):
        sim = Simulation(seed=seed)
        sim.run(100)
        cap = sim.villages[CAPITALIST]
        stab.append(cap.stability), tax.append(cap.tax_rate), deep.append(cap.deep_state)
    assert sum(stab) / 3 > 30 and min(tax) >= 0.08 and max(deep) < 0.6


# --- Conflict: will to rule, raids, resource trade war --------------------------------------------
def test_will_to_rule_rises_with_hunger_lost_land_and_scarcity() -> None:
    a, b = village(SOCIALIST), village(CAPITALIST)
    c = Commons()
    calm = will_to_rule(a, b, c)
    a.claim = 2
    for x in a.agents:
        x.power_hunger = 0.9
    c.stock = 0.2 * c.initial
    a.reserves, a.resource_shortfall, b.reserves = 0.0, 0.5, 80.0
    assert will_to_rule(a, b, c) > calm + 0.3


def test_intel_from_moles_sharpens_the_estimate_of_the_rival() -> None:
    b = village(CAPITALIST)
    assert intel(SOCIALIST, b) == 0.0
    for x in b.agents[:3]:
        x.mole_for = SOCIALIST
    assert intel(SOCIALIST, b) == 1.0
    b.agents[0].double_agent = True  # a turned mole feeds lies
    assert intel(SOCIALIST, b) < 1.0
    rng = random.Random(5)
    blind = [perceived_ratio(2.0, 1.0, 0.0, rng) for _ in range(300)]
    sharp = [perceived_ratio(2.0, 1.0, 1.0, rng) for _ in range(300)]
    spread = lambda xs: max(xs) - min(xs)  # noqa: E731
    assert spread(sharp) < spread(blind) / 3


def test_a_raid_kills_and_carries_off_resources_or_land() -> None:
    a, b = village(SOCIALIST, 8), village(CAPITALIST, 8)
    for v in (a, b):
        for x in v.agents[:4]:
            x.soldier = True
    b.reserves, b.territory, a.claim = 100.0, 5, 1
    events, _dead = raid(30, SOCIALIST, {SOCIALIST: a, CAPITALIST: b}, random.Random(2))
    assert {e.data["kind"] for e in events} & {"raid", "land_grab"}
    assert a.reserves == pytest.approx(RAID_LOOT * 100.0) or b.territory == 4


def test_scarcity_sparks_a_resource_trade_war() -> None:
    a, b = village(SOCIALIST), village(CAPITALIST)
    desk, c = GlobalDesk(), Commons()
    c.stock = 0.4 * c.initial
    events = []
    for d in range(200):
        events += resource_trade_war(d, desk, a, b, c, tension=0.5, rng=random.Random(d))
        if desk.trade_war:
            break
    assert desk.trade_war and any(e.type == "TRADE_WAR" and e.data["kind"] == "resource_ban" for e in events)


def test_wars_and_raids_are_common_and_motivated() -> None:
    reasons, raids = set(), 0
    for seed in (1, 7, 42):
        sim = Simulation(seed=seed)
        for _ in range(120):
            for e in sim.step():
                if e.type == "WAR" and e.data.get("kind") == "declare":
                    reasons.add(e.data["reason"])
                raids += e.type == "WAR" and e.data.get("kind") in ("raid", "land_grab")
    assert raids >= 6
    assert len(reasons) >= 2  # wars are fought for more than one goal


# --- Spies that behave like spies ---------------------------------------------------------------
def test_suspected_moles_go_quiet_then_flee_home() -> None:
    a, b = village(SOCIALIST, 6), village(CAPITALIST, 6)
    mole = b.agents[0]
    mole.mole_for, mole.suspicion = SOCIALIST, 0.95
    events = spy_step(3, {SOCIALIST: a, CAPITALIST: b}, {SOCIALIST: True, CAPITALIST: False},
                      {SOCIALIST: 0.5, CAPITALIST: 0.0}, tension=0.6, rng=random.Random(1))
    assert any(e.data.get("kind") == "exfiltrated" for e in events)
    assert mole.village == SOCIALIST and mole in a.agents and mole not in b.agents and mole.mole_for is None


def test_operations_raise_suspicion_and_spies_sabotage_mines_in_scarcity() -> None:
    a, b = village(SOCIALIST, 6), village(CAPITALIST, 6)
    b.reserves = 100.0
    for x in b.agents[:3]:
        x.mole_for = SOCIALIST
    kinds = set()
    for d in range(1, 60):
        for e in spy_step(d, {SOCIALIST: a, CAPITALIST: b}, {SOCIALIST: True, CAPITALIST: False},
                          {SOCIALIST: 0.5, CAPITALIST: 0.0}, tension=0.6, rng=random.Random(d), scarcity=0.6):
            kinds.add(e.data.get("kind"))
    assert "mine_sabotage" in kinds and b.reserves < 100.0
    assert "exfiltrated" in kinds or any(x.suspicion > 0 for x in b.agents if x.mole_for)


def test_a_threatened_village_arms_itself() -> None:
    from app.nation import recruit

    def army(threat: float) -> int:
        v = village(CAPITALIST, 40)
        v.treasury = 500.0
        recruit(1, v, threat=threat)
        return sum(a.soldier for a in v.agents)
    assert army(3.0) > army(1.0)
