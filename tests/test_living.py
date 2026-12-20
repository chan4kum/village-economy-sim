"""Living control: rations and closed borders vs rent, evictions and open borders."""

from __future__ import annotations

import random

import pytest

from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.living import MarketLiving, StateLiving
from app.models import CentralPlan

COST = 10.0


def soc():
    sim = Simulation(seed=1)
    v = sim.villages[SOCIALIST]
    v.plan = CentralPlan(quota=20.0, food_price=0.5, ration=1.0, issued_day=1, expires_day=5)
    return sim, v


def cap():
    sim = Simulation(seed=1)
    return sim, sim.villages[CAPITALIST]


# ----------------------------------------------------------------- socialist
def test_full_rations_feed_everyone_at_the_fixed_price() -> None:
    _, v = soc()
    n = len(v.alive_agents())
    before = {a.id: a.wealth for a in v.alive_agents()}
    unmet, events = StateLiving().upkeep(v, 1, COST, total_output=n * 30.0, fed_ids=set())
    assert v.shortage_index == 0.0 and not any(unmet.values())
    assert any(e.type == "RATION" for e in events) and not any(e.type == "SHORTAGE" for e in events)
    assert all(a.housed for a in v.alive_agents())
    for a in v.alive_agents():
        assert a.wealth == pytest.approx(max(0.0, before[a.id] - COST * 0.5))


def test_low_quota_causes_shortage_and_ration_queues() -> None:
    _, v = soc()
    v.plan.quota = 3.0  # planners under-produce
    n = len(v.alive_agents())
    trader = v.alive_agents()[0].id
    for a in v.alive_agents():
        a.wealth = 0.0  # nobody can buy food under the counter
    unmet, events = StateLiving().upkeep(v, 1, COST, total_output=n * 30.0, fed_ids={trader})
    assert 0 < v.shortage_index < 1 and v.shortage_streak == 1
    assert any(e.type == "SHORTAGE" for e in events)
    assert unmet[trader] == 0.0
    assert all(unmet[a.id] > 0 for a in v.alive_agents() if a.id != trader)


def test_cash_buys_black_market_food_at_a_premium() -> None:
    _, v = soc()
    v.plan.quota = 3.0
    n = len(v.alive_agents())
    rich = v.alive_agents()[0]
    rich.wealth = 1_000.0
    unmet, events = StateLiving().upkeep(v, 1, COST, total_output=n * 30.0, fed_ids=set())
    ration = next(e for e in events if e.type == "RATION")
    assert unmet[rich.id] == 0.0 and ration.data["black_market_rate"] > 1.0
    assert rich.wealth < 1_000.0 - COST * 0.5  # paid more than the official ration price


def test_state_imports_grain_from_the_treasury_and_stores_surplus() -> None:
    _, v = soc()
    n = len(v.alive_agents())
    v.plan.quota = 3.0
    v.treasury = 10_000.0
    StateLiving().upkeep(v, 1, COST, total_output=n * 30.0, fed_ids=set())
    assert v.shortage_index == 0.0 and v.treasury < 10_000.0
    v.plan.quota = 100.0
    StateLiving().upkeep(v, 2, COST, total_output=n * 30.0, fed_ids=set())
    assert v.granary > 0


def test_shortage_streak_resets_when_supply_recovers() -> None:
    _, v = soc()
    v.shortage_streak = 2
    StateLiving().upkeep(v, 1, COST, total_output=1_000.0, fed_ids=set())
    assert v.shortage_streak == 0


def test_soft_budget_state_pays_rations_for_the_broke() -> None:
    _, v = soc()
    a = v.alive_agents()[0]
    a.wealth, v.treasury = 0.0, 100.0
    unmet, _ = StateLiving().upkeep(v, 1, COST, total_output=1_000.0, fed_ids=set())
    assert unmet[a.id] == 0.0 and v.treasury == pytest.approx(100.0 - COST * 0.5)


def test_border_guards_capture_defectors() -> None:
    sim, v = soc()
    a = v.alive_agents()[0]
    loyalty, health = a.loyalty, a.health
    ok, ev = StateLiving(capture_chance=1.0).cross_border(a, v, sim.villages[CAPITALIST], 3, random.Random(0))
    assert not ok and ev.type == "CAPTURE"
    assert a.loyalty < loyalty and a.health < health and a.village == SOCIALIST


def test_successful_defection() -> None:
    sim, v = soc()
    a = v.alive_agents()[0]
    ok, ev = StateLiving(capture_chance=0.0).cross_border(a, v, sim.villages[CAPITALIST], 3, random.Random(0))
    assert ok and ev.type == "MIGRATE" and ev.data["reason"] == "defection"


# ---------------------------------------------------------------- capitalist
def test_rent_rises_with_scarcity() -> None:
    _, v = cap()
    living = MarketLiving()
    pop = len(v.alive_agents())
    v.housing_units = pop
    living.update_rent(v)
    normal = v.rent
    v.housing_units = pop // 2
    living.update_rent(v)
    assert v.rent > normal > 0


def test_tenants_pay_rent_to_landlords() -> None:
    _, v = cap()
    landlords = [a for a in v.alive_agents() if a.role == "landlord"]
    assert landlords
    for a in v.alive_agents():
        a.wealth = 500.0 if a.role != "landlord" else a.wealth
        a.housed = True
    v.housing_units = 100
    tenants = len(v.alive_agents()) - len(landlords)
    _, events = MarketLiving().upkeep(v, 1, COST, total_output=0.0, fed_ids=set())
    rent_paid = sum(e.amount for e in events if e.type == "RENT")
    assert rent_paid == pytest.approx(tenants * v.rent) and rent_paid > 0


def test_unpaid_rent_means_eviction_and_homeless_decay() -> None:
    _, v = cap()
    v.housing_units = 100
    tenant = next(a for a in v.alive_agents() if a.role == "worker")
    tenant.wealth, tenant.housed = 0.0, True
    living = MarketLiving()
    _, events = living.upkeep(v, 1, COST, total_output=0.0, fed_ids=set())
    assert any(e.type == "EVICTION" and e.agent_id == tenant.id for e in events)
    assert not tenant.housed
    health = tenant.health
    living.upkeep(v, 2, COST, total_output=0.0, fed_ids=set())
    assert tenant.health < health


def test_open_border_costs_a_ticket() -> None:
    sim, v = cap()
    a = v.alive_agents()[0]
    a.wealth = 50.0
    living = MarketLiving()
    ok, ev = living.cross_border(a, v, sim.villages[SOCIALIST], 3, random.Random(0))
    assert ok and a.wealth == pytest.approx(50.0 - living.travel_cost)
    poor = v.alive_agents()[1]
    poor.wealth = 1.0
    ok, ev = living.cross_border(poor, v, sim.villages[SOCIALIST], 3, random.Random(0))
    assert not ok and ev.data["phase"] == "cant_afford"
