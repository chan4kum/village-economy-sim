"""Offshoring into a reforming planned economy, the 'China shock', trade wars and truces."""

from __future__ import annotations

import random

from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.globalisation import GlobalDesk
from app.models import Agent, Village


def _pair(reform: float = 0.5, nationalism: float = 0.3) -> tuple[Village, Village]:
    command = Village(key=SOCIALIST, name="Planned", ideology="x", policy=None, treasury=100.0)
    market = Village(key=CAPITALIST, name="Market", ideology="x", policy=None, treasury=100.0)
    command.market_reform = reform
    for v, base in ((command, 0), (market, 100)):
        for i in range(20):
            v.agents.append(Agent(id=base + i, name=f"{v.key[0]}{i}", village=v.key, age=35, health=90, energy=90,
                                  wealth=50.0, skill=1.0, nationalism=nationalism,
                                  role="capitalist" if v is market and i < 3 else "worker"))
    return command, market


def _run(desk: GlobalDesk, command: Village, market: Village, days: int, seed: int = 1, tension: float = 0.3) -> list:
    rng, events = random.Random(seed), []
    for day in range(1, days):
        events += desk.run(day, command, market, tension, rng)
    return events


def test_reform_draws_factories_that_enrich_capitalists_and_hurt_market_workers() -> None:
    command, market = _pair()
    desk = GlobalDesk()
    events = _run(desk, command, market, 40)
    assert desk.offshored > 0
    kinds = {e.data["kind"] for e in events if e.type == "OFFSHORE"}
    assert {"move", "closure"} <= kinds
    assert command.treasury > 100.0
    assert max(a.wealth for a in market.agents if a.role == "capitalist") > 50.0
    assert min(a.wealth for a in market.agents if a.role == "worker") < 50.0


def test_closed_command_economy_attracts_no_factories() -> None:
    command, market = _pair(reform=0.0)
    desk = GlobalDesk()
    _run(desk, command, market, 40)
    assert desk.offshored == 0


def test_nationalist_backlash_starts_a_tariff_war_that_raises_prices_and_moves_supply_chains() -> None:
    command, market = _pair(nationalism=0.8)
    desk = GlobalDesk()
    events = _run(desk, command, market, 200, tension=0.6)
    war = [e for e in events if e.type == "TRADE_WAR"]
    kinds = [e.data["kind"] for e in war]
    assert "tariffs" in kinds and "retaliation" in kinds
    assert market.price_level > 1.0
    assert "truce" in kinds or desk.offshored < desk.peak_offshored


def test_engine_reports_globalisation() -> None:
    sim = Simulation(seed=2)
    sim.villages[SOCIALIST].market_reform = 0.6
    seen = set()
    for _ in range(40):
        seen |= {e.type for e in sim.step()}
    assert "OFFSHORE" in seen
    m = sim.last_metrics[CAPITALIST]
    assert {"offshored", "tariff", "trade_war"} <= m.keys()
    assert "globalisation" in sim.state()
