"""Each village's Treasurer decides tax, public salaries and founds new institutions; its leader sets freedom."""

from __future__ import annotations

import random

import pytest

from app.cabinet import BUDGET_EVERY, budget_review, holder
from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.economy import marketing, pollution_step
from app.independence import freedom_review
from app.models import Agent, Village
from app.treasury import AGENCIES, agency_effects, pay_salaries, servants, set_salary, treasury_review


def test_every_village_has_a_treasurer_who_makes_the_tax_call() -> None:
    sim = Simulation(seed=1)
    for v in sim.villages.values():
        treasurer = holder(v, "treasurer")
        assert treasurer is not None and treasurer.office == "treasurer"
        v.tax_target = v.tax_rate + 0.1
        ev = budget_review(v, BUDGET_EVERY, living_cost=10.0)
        assert ev.agent_id == treasurer.id and "Treasurer" in ev.message


def test_salaries_are_paid_from_the_treasury_equal_in_the_plan_by_merit_in_the_market() -> None:
    sim = Simulation(seed=2)
    for key, v in sim.villages.items():
        v.treasury = 500.0
        set_salary(v, living_cost=10.0)
        staff = servants(v)
        assert staff and v.salary > 0
        before = {a.id: a.wealth for a in staff}
        money = v.treasury + sum(before.values())
        pay_salaries(5, v, command=key == SOCIALIST)
        pay = {round(a.wealth - before[a.id], 6) for a in staff}
        assert v.treasury + sum(a.wealth for a in staff) == pytest.approx(money)
        assert (len(pay) == 1) == (key == SOCIALIST)  # flat in the plan, competence-scaled in the market
    v = sim.villages[CAPITALIST]
    v.treasury = 0.0
    loyal = {a.id: a.loyalty for a in servants(v)}
    pay_salaries(6, v, command=False)
    assert all(a.loyalty < loyal[a.id] for a in servants(v) if loyal[a.id] > 0)  # unpaid staff sour


def test_the_treasurer_founds_a_needed_institution_once_and_appoints_a_head() -> None:
    sim = Simulation(seed=3)
    v = sim.villages[CAPITALIST]
    v.treasury, v.pollution = 1000.0, 0.2
    events = treasury_review(7, v, {"gini": 0.3}, living_cost=10.0, command=False)
    founded = [e for e in events if e.data.get("kind") == "founded"]
    assert founded and founded[0].data["agency"] == "environment" and "environment" in v.agencies
    assert v.treasury == pytest.approx(1000.0 - AGENCIES[CAPITALIST]["environment"][1])
    head = next(a for a in v.alive_agents() if a.id == v.agencies["environment"])
    assert head.institution == "agency:environment"
    again = treasury_review(14, v, {"gini": 0.3}, living_cost=10.0, command=False)
    assert not [e for e in again if e.data.get("kind") == "founded" and e.data["agency"] == "environment"]
    poor = sim.villages[SOCIALIST]
    poor.treasury, poor.pollution = 10.0, 0.5
    assert not [e for e in treasury_review(7, poor, {}, 10.0, True) if e.data.get("kind") == "founded"]


def test_new_institutions_change_outcomes() -> None:
    def polluted(with_agency: bool) -> float:
        v = Village(SOCIALIST, "P", "x", None)
        v.agents = [Agent(id=i, name=f"A{i}", village=SOCIALIST, age=30, health=90, energy=90, wealth=50, skill=1)
                    for i in range(5)]
        if with_agency:
            v.agencies["environment"] = 0
        for day in range(1, 40):
            pollution_step(day, v, manufacturing=300.0, command=True)
        return v.pollution
    assert polluted(True) < polluted(False)

    def sales(with_bureau: bool) -> float:
        v = Village(CAPITALIST, "M", "x", None)
        v.agents = [Agent(id=1, name="O", village=CAPITALIST, age=40, health=90, energy=90, wealth=300, skill=1,
                          role="capitalist"),
                    *(Agent(id=i, name=f"C{i}", village=CAPITALIST, age=30, health=90, energy=90, wealth=80, skill=1)
                      for i in range(2, 8))]
        if with_bureau:
            v.agencies["consumer"] = 2
        return marketing(3, v, command=False, rng=random.Random(4))[1]
    assert sales(True) < sales(False)

    v = Village(SOCIALIST, "D", "x", None)
    v.deep_state, v.agencies["control"] = 0.5, 0
    agency_effects(v)
    assert v.deep_state < 0.5


def test_leaders_set_freedom_tighten_under_unrest_and_a_market_constitution_sets_a_floor() -> None:
    def village(key: str, freedom: float, base: float) -> Village:
        v = Village(key, key, "x", None)
        v.freedom, v.freedom_base, v.stability = freedom, base, 90.0
        return v
    plan = village(SOCIALIST, 0.3, 0.3)
    plan.insurgency = 0.4
    ev = freedom_review(7, plan, command=True, at_war=False)
    assert plan.freedom < 0.3 and ev and ev[0].type == "FREEDOM" and ev[0].data["kind"] == "review"
    calm = village(SOCIALIST, 0.3, 0.3)
    freedom_review(7, calm, command=True, at_war=False)
    assert 0.3 < calm.freedom <= 0.4  # slow thaw, capped near its baseline
    market = village(CAPITALIST, 0.52, 0.8)
    for day in range(7, 100, 7):
        freedom_review(day, market, command=False, at_war=True)
    assert market.freedom == pytest.approx(0.5)  # emergency powers stop at the constitution
    for day in range(100, 300, 7):
        freedom_review(day, market, command=False, at_war=False)
    assert market.freedom == pytest.approx(0.8)  # and are rolled back in peace


def test_engine_runs_the_treasury_and_reports_it() -> None:
    sim = Simulation(seed=5)
    events = sim.run(30)
    assert any(e.type == "PAYROLL" for e in events)
    st = sim.state()["villages"][CAPITALIST]["treasury_office"]
    assert {"treasurer", "salary", "payroll", "agencies", "freedom_base"} <= st.keys()
