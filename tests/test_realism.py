"""Realism add-ons: prices, quota gaming, bubbles, corruption, trust, inheritance, health, trade."""

from __future__ import annotations

import random

import pytest

from app.actions import EconomyContext, black_market, innovate
from app.engine import CAPITALIST, SOCIALIST, SimConfig, Simulation
from app.living import MarketLiving, StateLiving
from app.models import CentralPlan
from app.policy import (BUBBLE_CRASH_RATIO, PolicyContext, pad_quota, repressed_inflation, update_assets,
                        update_inflation, update_reputation)
from app.trade import TradeDesk, exchange_rate

COST = 10.0


def sim_pair(seed: int = 1):
    sim = Simulation(seed=seed)
    return sim, sim.villages[SOCIALIST], sim.villages[CAPITALIST]


def ctx(**kw) -> EconomyContext:
    base = dict(day=5, tax_rate=0.7, other_tax_rate=0.1, safety_net=True, other_safety_net=False,
                expected_stipend=5, base_income=20, living_cost=10, system="command")
    base.update(kw)
    return EconomyContext(**base)


# 1. Prices -----------------------------------------------------------------
def test_fixed_prices_turn_excess_money_into_queues_not_inflation() -> None:
    _, soc, _ = sim_pair()
    soc.plan = CentralPlan(15, 0.5, 1.0, 1, 5)
    soc.shortage_index = 0.4
    repressed_inflation(soc, avg_wealth=400.0, cost=COST)
    assert soc.inflation == 0.0 and soc.plan.food_price == 0.5
    assert soc.queue_hours > 0 and soc.bm_rate > 1.5
    calm_queue, calm_rate = soc.queue_hours, soc.bm_rate
    repressed_inflation(soc, avg_wealth=40.0, cost=COST)
    assert soc.bm_rate < calm_rate and soc.queue_hours <= calm_queue


def test_cheap_credit_inflates_and_rate_hikes_cool_it() -> None:
    _, _, cap = sim_pair()
    cap.interest_rate = 0.0
    for _ in range(10):
        update_inflation(cap, new_credit=300.0, gdp=500.0, employment=1.0)
    hot, level = cap.inflation, cap.price_level
    assert hot > 0.02 and level > 1.0 and cap.market_price >= level
    cap.interest_rate = 0.15
    for _ in range(10):
        update_inflation(cap, new_credit=0.0, gdp=500.0, employment=0.8)
    assert cap.inflation < hot


def test_low_rates_fund_expansion_high_rates_do_not() -> None:
    def loans(rate: float) -> int:
        _, _, cap = sim_pair(2)
        cap.interest_rate = rate
        owner = next(a for a in cap.alive_agents() if a.role == "capitalist")
        owner.wealth, owner.debt = 120.0, 0.0
        outputs = {a.id: 20.0 for a in cap.alive_agents()}
        _, events = cap.policy.settle(cap, outputs, {}, PolicyContext(1, COST), random.Random(0))
        return sum(1 for e in events if e.type == "LOAN" and e.data.get("kind") == "expansion")
    assert loans(0.0) > loans(0.12) == 0


# 2. Quota padding and quality ----------------------------------------------
def test_missed_quota_is_padded_and_quality_drops() -> None:
    _, soc, _ = sim_pair()
    soc.plan = CentralPlan(20.0, 0.5, 1.0, 1, 5)
    ev = pad_quota(soc, actual_pc=10.0, day=3)
    assert ev is not None and ev.type == "QUOTA"
    assert soc.reported_output_pc > 10.0 and soc.quality < 1.0
    assert pad_quota(soc, actual_pc=25.0, day=4) is None and soc.quality == 1.0


def test_planners_plan_from_padded_numbers() -> None:
    sim, soc, _ = sim_pair(3)
    soc.reported_output_pc, soc.plan = 99.0, CentralPlan(20.0, 0.5, 1.0, 1, 5)
    assert sim.planning_input(SOCIALIST) == 99.0


def test_defective_goods_do_not_feed_people() -> None:
    _, soc, _ = sim_pair()
    n = len(soc.alive_agents())
    soc.plan = CentralPlan(12.0, 0.5, 1.0, 1, 5)
    soc.quality = 1.0
    StateLiving().upkeep(soc, 1, COST, n * 12.0, set())
    good = soc.shortage_index
    soc.granary, soc.quality = 0.0, 0.6
    StateLiving().upkeep(soc, 2, COST, n * 12.0, set())
    assert soc.shortage_index > good


# 3. Asset bubbles ----------------------------------------------------------
def test_optimism_inflates_and_missed_profits_burst_the_bubble() -> None:
    _, _, cap = sim_pair()
    investor = max(cap.alive_agents(), key=lambda a: a.wealth)
    investor.wealth = 2_000.0
    cap.last_gdp = 100.0
    for d in range(1, 15):
        update_assets(cap, gdp=100.0 + 10 * d, day=d)
    assert investor.shares > 0 and cap.asset_price > cap.asset_fundamental
    cap.asset_price = cap.asset_fundamental * (BUBBLE_CRASH_RATIO + 0.5)
    paper = investor.shares * cap.asset_price
    events = update_assets(cap, gdp=50.0, day=20)  # profits miss
    assert any(e.type == "CRASH" for e in events)
    assert investor.shares * cap.asset_price < paper * 0.7


# 4. Corruption -------------------------------------------------------------
def test_nomenklatura_skip_the_queue() -> None:
    sim, soc, _ = sim_pair()
    sim.step()
    soc.plan.quota = 1.0
    soc.treasury = soc.granary = 0.0  # no imports, no reserves
    for a in soc.alive_agents():
        a.wealth = 0.0
    unmet, _ = StateLiving().upkeep(soc, 2, COST, 50.0, sim.privileged(SOCIALIST))
    for aid in sim.privileged(SOCIALIST):
        assert unmet[aid] == 0.0
    assert any(v > 0 for k, v in unmet.items() if k not in sim.privileged(SOCIALIST))


def test_bribe_buys_off_a_crackdown() -> None:
    from app.models import Agent

    a = Agent(1, "A", SOCIALIST, 30, 90, 90, 200.0, 1.0, loyalty=0.1)
    out = black_market(a, ctx(crackdown_risk=1.0, bribe_cost=20.0), random.Random(0))
    assert out.bribe == 20.0 and out.income == -20.0 and out.success


def test_monopoly_shelters_profit_from_tax() -> None:
    _, _, cap = sim_pair()
    firms = [a for a in cap.alive_agents() if a.role == "capitalist"]
    for w in cap.alive_agents():
        if w.role == "worker":
            w.employer_id = firms[0].id
    outputs = {a.id: 20.0 for a in cap.alive_agents()}
    incomes, events = cap.policy.settle(cap, outputs, {}, PolicyContext(1, COST), random.Random(0))
    assert cap.monopoly_id == firms[0].id
    assert cap.policy.last_sheltered.get(firms[0].id, 0) > 0
    assert any(e.type == "CORRUPTION" and e.data["kind"] == "tax_shelter" for e in events)


# 5. Trust: surveillance and reputation ------------------------------------
def test_surveillance_chills_innovation() -> None:
    from app.models import Agent

    a = Agent(1, "A", SOCIALIST, 30, 90, 100, 50.0, 2.0)
    wins = lambda s: sum(innovate(a, ctx(surveillance=s), random.Random(i)).success for i in range(300))  # noqa: E731
    assert wins(0.0) > wins(0.9)


def test_bad_reputation_triggers_boycott() -> None:
    _, _, cap = sim_pair()
    landlord = next(a for a in cap.alive_agents() if a.role == "landlord")
    landlord.reputation = 0.25
    events = update_reputation(cap, [], day=3)
    assert any(e.type == "BOYCOTT" and e.agent_id == landlord.id for e in events)


# 6. Inheritance, schooling, job assignment --------------------------------
def test_capitalist_estate_and_housing_pass_to_an_heir() -> None:
    sim, _, cap = sim_pair()
    landlord = next(a for a in cap.alive_agents() if a.role == "landlord")
    landlord.wealth = 1_000.0
    events: list = []
    sim._kill(cap, landlord, "old age", events)
    inherit = next(e for e in events if e.type == "INHERIT")
    heir = sim.agent(inherit.agent_id)
    assert heir.alive and heir.role == "landlord" and heir.wealth == pytest.approx(1_000.0 * (1 - cap.tax_rate))


def test_socialist_estate_goes_to_the_state() -> None:
    sim, soc, _ = sim_pair()
    a = soc.alive_agents()[0]
    a.wealth, before = 100.0, soc.treasury
    events: list = []
    sim._kill(soc, a, "old age", events)
    assert soc.treasury == pytest.approx(before + 100.0) and not any(e.type == "INHERIT" for e in events)


def test_public_schooling_floor_and_market_training_gap() -> None:
    sim = Simulation(seed=4, config=SimConfig(birth_chance=1.0, birth_wealth_threshold=1.0))
    births = [e for e in sim.run(10) if e.type == "BIRTH"]
    soc_kids = [sim.agent(e.agent_id) for e in births if e.village == SOCIALIST]
    assert soc_kids and all(a.skill >= 1.0 for a in soc_kids)


def test_job_assignment_caps_peak_output() -> None:
    from app.actions import work_hard
    from app.models import Agent

    star = Agent(1, "S", SOCIALIST, 30, 100, 100, 50.0, 3.0)
    command = work_hard(star, ctx(system="command"), random.Random(1)).income
    market = work_hard(star, ctx(system="market"), random.Random(1)).income
    assert command < market


# 7. Healthcare -------------------------------------------------------------
def test_free_clinics_heal_but_slower_in_shortages() -> None:
    _, soc, _ = sim_pair()
    patient = soc.alive_agents()[0]
    patient.health = 30.0
    StateLiving().care(soc, 1, random.Random(0))
    healed = patient.health - 30.0
    patient.health, soc.shortage_index = 30.0, 0.8
    StateLiving().care(soc, 2, random.Random(0))
    assert 0 < patient.health - 30.0 < healed and patient.medical_debt == 0


def test_uninsured_workers_run_up_medical_debt() -> None:
    _, _, cap = sim_pair()
    poor = next(a for a in cap.alive_agents() if a.role == "worker")
    poor.wealth, poor.health, poor.insured = 0.0, 30.0, False
    rich = max(cap.alive_agents(), key=lambda a: a.wealth)
    rich.wealth, rich.health = 1_000.0, 30.0
    events = MarketLiving().care(cap, 1, random.Random(0))
    assert poor.medical_debt > 0 and poor.health > 30.0
    assert rich.insured and rich.medical_debt == 0
    assert any(e.type == "MEDICAL" for e in events)


# 8. Trade, exchange rate, smuggling ---------------------------------------
def test_exchange_rate_reflects_black_market_and_inflation() -> None:
    _, soc, cap = sim_pair()
    soc.bm_rate, cap.price_level = 3.0, 1.0
    weak = exchange_rate(soc, cap)
    soc.bm_rate = 1.0
    assert exchange_rate(soc, cap) < weak


def test_trade_when_spreads_widen_and_smuggling_under_embargo() -> None:
    _, soc, cap = sim_pair()
    desk = TradeDesk()
    soc.granary, soc.shortage_index, cap.price_level = 500.0, 0.0, 1.6
    events = desk.run(10, soc, cap, random.Random(0))
    trade = next(e for e in events if e.type == "TRADE")
    assert trade.amount > 0 and soc.treasury > 0
    desk.tension = 1.0
    events = desk.run(15, soc, cap, random.Random(0))
    assert any(e.type == "SMUGGLE" for e in events) and not any(e.type == "TRADE" for e in events)
