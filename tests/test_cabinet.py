"""Cabinet: ministers and a central bank; taxes are set by the Economics Minister."""

from __future__ import annotations

import random

import pytest

from app.cabinet import BUDGET_EVERY, OFFICES, TITLES, budget_review, fill_cabinet, rate_review
from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.governance import PLATFORM_TAX_OFFSET
from app.personas import PERSONAS


def test_minister_and_businessman_personas_exist() -> None:
    for key in ("prime_minister", "home_minister", "foreign_minister", "economics_minister",
                "central_banker", "businessman"):
        assert key in PERSONAS


def test_every_office_is_filled_at_start_by_the_matching_persona() -> None:
    sim = Simulation(seed=1)
    for key, v in sim.villages.items():
        assert set(v.cabinet) == set(OFFICES)
        holders = [sim.agent(i) for i in v.cabinet.values()]
        assert len({h.id for h in holders}) == len(OFFICES)
        for office, aid in v.cabinet.items():
            a = sim.agent(aid)
            assert a.office == office and a.village == key
    assert TITLES[CAPITALIST]["central_bank"] != TITLES[SOCIALIST]["central_bank"]  # Fed-style vs PBoC-style


def test_vacancy_is_refilled_with_an_event() -> None:
    sim = Simulation(seed=2)
    v = sim.villages[SOCIALIST]
    minister = sim.agent(v.cabinet["home_minister"])
    sim._kill(v, minister, "test", [])
    events = fill_cabinet(v, 3, random.Random(0))
    ev = next(e for e in events if e.type == "CABINET")
    assert ev.data["office"] == "home_minister" and sim.agent(v.cabinet["home_minister"]).alive


def test_economics_minister_moves_tax_toward_target_on_budget_day() -> None:
    sim = Simulation(seed=3)
    v = sim.villages[CAPITALIST]
    v.tax_target = 0.30
    before = v.tax_rate
    ev = budget_review(v, BUDGET_EVERY, living_cost=10.0)
    assert ev is not None and ev.type == "BUDGET"
    assert before < v.tax_rate <= 0.30
    assert budget_review(v, BUDGET_EVERY + 1, living_cost=10.0) is None  # only on budget days


def test_elections_set_the_mandate_not_the_tax() -> None:
    sim = Simulation(seed=4)
    v = sim.villages[CAPITALIST]
    before = v.tax_rate
    events = sim.step()  # day 1: inaugural election, but no budget until day 7
    ev = next(e for e in events if e.type == "ELECTION")
    assert v.tax_rate == pytest.approx(before)
    assert v.tax_target == pytest.approx(v.base_tax + PLATFORM_TAX_OFFSET[ev.data["winner_platform"]])


def test_central_bank_raises_rates_when_inflation_is_high() -> None:
    sim = Simulation(seed=5)
    v = sim.villages[CAPITALIST]
    v.inflation = 0.0
    rate_review(v, BUDGET_EVERY)
    calm = v.interest_rate
    v.inflation = 0.08
    ev = rate_review(v, BUDGET_EVERY)
    assert ev.type == "RATES" and v.interest_rate > calm


def test_cabinet_in_state() -> None:
    sim = Simulation(seed=6)
    sim.step()
    cab = sim.state()["villages"][SOCIALIST]["cabinet"]
    assert {c["office"] for c in cab} == set(OFFICES)
    assert all(c["title"] and c["name"] for c in cab)
