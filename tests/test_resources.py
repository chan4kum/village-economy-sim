"""A finite world stock of strategic resources, and the economic then military fight over it."""

from __future__ import annotations

import random

import pytest

from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.models import Agent, Village
from app.nation import WarRoom, ambition
from app.resources import NEED, SCRAMBLE, Commons, consume, extract, plunder, trade_resources, war_motive


def _pair(treasury: float = 500.0) -> dict[str, Village]:
    out = {}
    for key in (SOCIALIST, CAPITALIST):
        v = Village(key=key, name=key.title(), ideology="x", policy=None, treasury=treasury)
        v.agents = [Agent(id=i + (0 if key == SOCIALIST else 100), name=f"{key[0]}{i}", village=key, age=30,
                          health=90, energy=90, wealth=50, skill=1.0) for i in range(10)]
        out[key] = v
    return out


def test_the_world_stock_is_finite_and_extraction_stops_when_it_runs_out() -> None:
    commons, vs, events = Commons(100.0, 100.0), _pair(), []
    for day in range(1, 60):
        events += extract(day, commons, vs)
    assert commons.stock == 0.0
    assert sum(v.reserves for v in vs.values()) == pytest.approx(100.0)  # nothing created, nothing lost
    assert any(e.data.get("kind") == "exhausted" for e in events)
    assert commons.scarcity() == 1.0 and commons.price() > Commons().price()


def test_running_short_is_measured_against_what_the_economy_needs() -> None:
    v = _pair()[SOCIALIST]
    need = NEED * 400.0
    v.reserves = 2 * need
    assert consume(v, gdp=400.0) == 0.0 and v.reserves == pytest.approx(need)
    v.reserves = need / 4
    assert consume(v, gdp=400.0) == pytest.approx(0.75) and v.reserves == 0.0


def test_scarcity_starts_a_bidding_war_the_richer_side_wins() -> None:
    plenty, vs = Commons(1000.0, 1000.0), _pair()
    extract(1, plenty, vs)
    assert vs[SOCIALIST].reserves == vs[CAPITALIST].reserves and vs[CAPITALIST].treasury == 500.0
    scarce, vs = Commons(1000.0, 1000.0 * (1 - SCRAMBLE) - 1), _pair()
    vs[CAPITALIST].treasury = 2000.0
    events = []
    for day in range(1, 6):
        events += extract(day, scarce, vs)
    assert vs[CAPITALIST].reserves > vs[SOCIALIST].reserves
    assert vs[CAPITALIST].treasury < 2000.0 and vs[SOCIALIST].treasury < 500.0  # both paid to bid
    assert any(e.data.get("kind") == "scramble" for e in events)


def test_surplus_sells_to_the_short_side_at_a_scarcity_price_except_in_war() -> None:
    commons, vs = Commons(1000.0, 300.0), _pair()
    seller, buyer = vs[SOCIALIST], vs[CAPITALIST]
    seller.reserves, seller.resource_need, buyer.reserves, buyer.resource_need = 100.0, 2.0, 0.0, 8.0
    money = seller.treasury + buyer.treasury
    assert trade_resources(5, vs, commons, at_war=True) == [] and buyer.reserves == 0.0
    events = trade_resources(5, vs, commons, at_war=False)
    assert buyer.reserves > 0 and seller.reserves < 100.0 and seller.treasury > 500.0
    assert seller.treasury + buyer.treasury == pytest.approx(money)
    assert events and events[0].data["kind"] == "sale" and events[0].data["price"] == pytest.approx(commons.price())


def test_a_starved_side_gains_a_motive_for_war_and_plunders_if_it_wins() -> None:
    vs = _pair()
    hungry, rich = vs[CAPITALIST], vs[SOCIALIST]
    hungry.reserves, hungry.resource_need, hungry.resource_shortfall, rich.reserves = 0.0, 8.0, 0.6, 200.0
    assert war_motive(hungry, rich, Commons(1000.0, 900.0)) == 0.0  # plenty left in the ground
    motive = war_motive(hungry, rich, Commons(1000.0, 100.0))
    assert motive > 0 and war_motive(rich, hungry, Commons(1000.0, 100.0)) == 0.0
    for a in hungry.agents:
        a.soldier = True
    room = WarRoom()
    assert ambition(hungry) < 0.38
    events = []
    for day in range(1, 40):
        events += room.run(day, vs, 0.9, random.Random(day), motive={CAPITALIST: motive})[0]
        if room.active:
            break
    assert events and events[0].data["kind"] == "declare" and events[0].data["reason"] == "resources"
    assert plunder(hungry, rich) == pytest.approx(60.0) and hungry.reserves == pytest.approx(60.0)


def test_engine_depletes_the_world_and_reports_reserves() -> None:
    sim = Simulation(seed=3)
    events = sim.run(100)
    m = sim.last_metrics[CAPITALIST]
    assert {"reserves", "resource_shortfall", "scarcity", "world_resources"} <= m.keys()
    assert m["scarcity"] > 0.5
    assert any(e.type == "RESOURCE" for e in events)
    assert sim.state()["world"]["world_resources"] < sim.state()["world"]["world_resources_initial"]
