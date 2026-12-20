"""Sector accounts, growth statistics, marketing and pollution (externalities)."""

from __future__ import annotations

import random

import pytest

from app.economy import Accounts, marketing, pollution_step, sector_of, sector_output
from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.models import Agent, Village


def _a(i: int, persona: str, **kw) -> Agent:
    return Agent(**{**dict(id=i, name=f"A{i}", village=CAPITALIST, age=30, health=90, energy=90, wealth=50,
                           skill=1.0, persona=persona), **kw})


def test_output_is_split_into_sectors_by_who_works_and_how() -> None:
    assert sector_of(_a(1, "factory_worker"), "work_hard") == "manufacturing"
    assert sector_of(_a(2, "farmer"), "work_hard") == "agriculture"
    assert sector_of(_a(3, "merchant"), "work_hard") == "product_sales"
    assert sector_of(_a(4, "farmer"), "innovate") == "science_tech"
    assert sector_of(_a(5, "doctor"), "work_hard") == "health"
    assert sector_of(_a(6, "official"), "work_hard") == "public"
    agents = [_a(1, "factory_worker"), _a(2, "scientist")]
    out = sector_output(agents, {1: 30.0, 2: 10.0}, {1: "work_hard", 2: "work_hard"}, sales=5.0)
    assert out["manufacturing"] == 30.0 and out["science_tech"] == 10.0 and out["product_sales"] == 5.0


def test_growth_statistics_from_the_daily_record() -> None:
    acc = Accounts()
    for day in range(1, 61):
        acc.record(day, gdp=100 * 1.01 ** day, population=20 + day // 10, births=1 if day % 5 == 0 else 0,
                   fertile_adults=12)
    s = acc.stats()
    assert s["gdp_growth"] == pytest.approx(1.01 ** 7 - 1, rel=0.05)  # week on week
    assert s["population_growth"] > 0
    assert s["birth_rate"] == pytest.approx(6 / 25 * 100, rel=0.1)  # births per 100 people per 30 days
    assert s["fertility_rate"] == pytest.approx(6 / 12 * 100, rel=0.01)  # per 100 adults aged 18-45


def test_marketing_buys_sales_from_consumers_and_money_is_conserved() -> None:
    v = Village(CAPITALIST, "M", "x", None)
    owner = _a(1, "businessman", role="capitalist", wealth=300.0)
    consumers = [_a(i, "factory_worker", wealth=80.0) for i in range(2, 10)]
    v.agents = [owner, *consumers]
    before = sum(a.wealth for a in v.agents)
    events, sales = [], 0.0
    for day in range(1, 7):
        ev, s = marketing(day, v, command=False, rng=random.Random(day))
        events += ev
        sales += s
    assert sales > 0 and owner.wealth > 300.0 - 0.5 and sum(a.wealth for a in v.agents) == pytest.approx(before)
    assert any(e.type == "MARKETING" for e in events)
    assert marketing(1, v, command=True, rng=random.Random(1)) == ([], 0.0)


def test_factories_pollute_and_regulation_or_free_complaint_cleans_up() -> None:
    def run(freedom: float, regulation: float) -> Village:
        v = Village(SOCIALIST, "P", "x", None)
        v.agents = [_a(i, "factory_worker", village=SOCIALIST) for i in range(10)]
        v.freedom, v.labor_protection = freedom, regulation
        for day in range(1, 60):
            pollution_step(day, v, manufacturing=300.0, command=True)
        return v
    dirty, clean = run(0.1, 0.1), run(0.9, 0.9)
    assert dirty.pollution > clean.pollution > 0
    assert sum(a.health for a in dirty.agents) < sum(a.health for a in clean.agents)


def test_engine_reports_sectors_growth_and_pollution() -> None:
    sim = Simulation(seed=8)
    sim.run(35)
    m = sim.last_metrics[CAPITALIST]
    assert {"manufacturing", "agriculture", "product_sales", "science_tech"} <= m["sectors"].keys()
    assert {"gdp_growth", "population_growth", "birth_rate", "fertility_rate", "pollution"} <= m.keys()
