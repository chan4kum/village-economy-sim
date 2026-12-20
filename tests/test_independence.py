"""Personal independence: four pillars per agent, a freedom level per village, a non-conformity tax."""

from __future__ import annotations

import random

import pytest
from fastapi.testclient import TestClient

from app.engine import CAPITALIST, SOCIALIST, SimConfig, Simulation
from app.independence import conformity_tax, pillars
from app.main import app
from app.models import Agent, Village


def _agent(**kw) -> Agent:
    return Agent(**{**dict(id=1, name="A", village=CAPITALIST, age=30, health=90, energy=90, wealth=50, skill=1.2), **kw})


def test_four_pillars_reflect_savings_skill_rights_thinking_and_support() -> None:
    free = Village(CAPITALIST, "F", "x", None)
    free.freedom = 0.9
    rich = _agent(wealth=200, skill=2.0, epistemic=0.8, resilience=0.7)
    broke = _agent(wealth=2, skill=0.6, debt=50)
    p_rich, p_broke = pillars(rich, free, living_cost=10), pillars(broke, free, living_cost=10)
    assert set(p_rich) == {"economic", "legal", "epistemic", "social", "overall"}
    assert p_rich["economic"] > p_broke["economic"]
    assert p_rich["legal"] == 0.9 and p_rich["epistemic"] == 0.8 and p_rich["social"] == 0.7
    assert 0 <= p_broke["overall"] < p_rich["overall"] <= 1


def test_low_freedom_charges_independent_minds_a_non_conformity_tax() -> None:
    def run(freedom: float) -> tuple[float, list]:
        v = Village(SOCIALIST, "V", "x", None)
        v.freedom = freedom
        v.agents = [_agent(id=i, village=SOCIALIST, epistemic=0.9, loyalty=0.5) for i in range(10)]
        rng, events = random.Random(1), []
        for day in range(1, 11):
            events += conformity_tax(day, v, rng)
        return sum(a.loyalty for a in v.agents), events
    loyal_free, ev_free = run(0.9)
    loyal_closed, ev_closed = run(0.1)
    assert loyal_closed < loyal_free and ev_closed and not ev_free
    assert all(e.type == "FREEDOM" for e in ev_closed)


def test_freedom_rewards_risky_innovation_and_critical_thinkers_resist_bots() -> None:
    from app.actions import EconomyContext, score_actions
    base = dict(day=1, tax_rate=0.2, other_tax_rate=0.2, safety_net=False, other_safety_net=False,
                expected_stipend=0, base_income=20, living_cost=8)
    a = _agent()
    assert score_actions(a, EconomyContext(**base, freedom=0.9))["innovate"] > \
        score_actions(a, EconomyContext(**base, freedom=0.1))["innovate"]
    from app.media import media_step
    def trust_after(epistemic: float) -> float:
        vs = {k: Village(k, k, "x", None) for k in (SOCIALIST, CAPITALIST)}
        for v in vs.values():
            v.agents = [_agent(id=i, village=v.key, epistemic=epistemic) for i in range(5)]
        for d in range(1, 30):
            media_step(d, vs, {SOCIALIST: True, CAPITALIST: False}, 0.9, False, random.Random(d))
        return vs[CAPITALIST].trust
    assert trust_after(0.9) > trust_after(0.1)


def test_presets_order_freedom_and_the_api_sets_it() -> None:
    nk = Simulation(config=SimConfig(seed=1, socialist_preset="north_korea", capitalist_preset="sweden"))
    assert nk.villages[SOCIALIST].freedom < 0.2 < 0.8 < nk.villages[CAPITALIST].freedom
    client = TestClient(app)
    client.post("/reset", json={"seed": 1})
    r = client.post("/policy/freedom", json={"village": "socialist", "freedom": 0.75})
    assert r.status_code == 200 and r.json()["state"]["villages"]["socialist"]["freedom"] == pytest.approx(0.75)
    assert client.post("/policy/freedom", json={"village": "socialist", "freedom": 1.5}).status_code in (400, 422)
    assert client.post("/policy/freedom", json={"village": "mars", "freedom": 0.5}).status_code == 400
    agent = client.get("/state").json()["villages"]["capitalist"]["agents"][0]
    assert {"economic", "legal", "epistemic", "social", "overall"} <= agent["independence"].keys()
