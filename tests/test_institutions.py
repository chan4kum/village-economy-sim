"""Financial institutions advise each budget; the government blends their advice with its mandate."""

from __future__ import annotations

import random

from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.institutions import SEATS, convene, fill_institutions, holder_of
from app.models import Agent, Village
from app.policy import CapitalistPolicy, SocialistPolicy


def _village(key: str, policy, n: int = 14) -> Village:
    v = Village(key, key.title(), "x", policy, treasury=200.0)
    personas = ["official", "businessman", "scientist", "merchant", "factory_worker"]
    v.agents = [Agent(i, f"A{i}", key, 40, 90, 90, 50, 1.2, persona=personas[i % 5]) for i in range(1, n + 1)]
    v.tax_band, v.tax_target = (0.02, 0.9), policy.tax_rate
    return v


def test_each_system_staffs_its_own_institutions_with_institution_personas() -> None:
    rng = random.Random(1)
    for key, policy in ((CAPITALIST, CapitalistPolicy(0.1)), (SOCIALIST, SocialistPolicy(0.7))):
        v = _village(key, policy)
        events = fill_institutions(v, 1, rng)
        assert {e.data["seat"] for e in events} == {s.key for s in SEATS[key] if s.persona}
        for seat in SEATS[key]:
            a = holder_of(v, seat)
            if seat.persona:
                assert a and a.institution == seat.key and a.persona == seat.persona


def test_market_budget_blends_mandate_with_deficit_hawks_and_bank_lobby() -> None:
    v = _village(CAPITALIST, CapitalistPolicy(0.1))
    v.bank_capital = 800.0
    fill_institutions(v, 1, random.Random(2))
    v.treasury = -300.0  # deficit
    advised, events = convene(v, 7, living_cost=10.0)
    advice = {a["seat"]: a for a in events[0].data["advice"]}
    assert advice["budget_office"]["tax"] > 0.1 > advice["bankers"]["tax"]
    assert 0.1 < advised < advice["budget_office"]["tax"]
    assert all(a["reason"] for a in advice.values())


def test_planned_price_committee_moves_turnover_and_party_cuts_levy_when_unstable() -> None:
    p = SocialistPolicy(0.7, turnover=0.15)
    v = _village(SOCIALIST, p)
    fill_institutions(v, 1, random.Random(3))
    v.queue_hours, v.stability = 5.0, 20.0
    advised, events = convene(v, 7, living_cost=10.0)
    assert p.turnover > 0.15
    party = next(a for a in events[0].data["advice"] if a["seat"] == "party")
    assert party["tax"] < 0.7


def test_an_llm_advisor_can_speak_for_an_institution_and_bad_advice_falls_back() -> None:
    v = _village(CAPITALIST, CapitalistPolicy(0.1))
    fill_institutions(v, 1, random.Random(4))
    calls = []

    def advisor(village, seat, facts):
        calls.append(seat.key)
        return (0.3, "Rebuild the reserves") if seat.key == "budget_office" else (7.0, "nonsense")
    _, events = convene(v, 7, living_cost=10.0, advisor=advisor)
    advice = {a["seat"]: a for a in events[0].data["advice"]}
    assert advice["budget_office"]["tax"] == 0.3 and advice["budget_office"]["by"] == "llm"
    assert advice["bankers"]["by"] == "rules" and advice["bankers"]["tax"] <= 0.9
    assert "budget_office" in calls


def test_engine_runs_the_tax_council_on_budget_days() -> None:
    sim = Simulation(seed=5)
    events = sim.run(7)
    councils = [e for e in events if e.type == "INSTITUTION" and e.data.get("kind") == "council"]
    assert {e.village for e in councils} == {SOCIALIST, CAPITALIST}
    seats = sim.state()["villages"][CAPITALIST]["institutions"]
    assert seats and all({"title", "holder", "advice"} <= s.keys() for s in seats)


def test_persona_brains_voice_each_institution_with_its_own_model() -> None:
    from app.llm_agents import DEFAULT_BRAIN_MAP, PersonaBrains
    seen = []

    def factory(provider, model):
        def chat(messages):
            seen.append((provider, model, messages[0]["content"]))
            return '{"tax": 0.25, "reason": "Reserves are thin; tighten now."}'
        return chat
    brains = PersonaBrains(client_factory=factory)
    v = _village(CAPITALIST, CapitalistPolicy(0.1))
    fill_institutions(v, 1, random.Random(6))
    seat = next(s for s in SEATS[CAPITALIST] if s.key == "budget_office")
    assert brains.advise_tax(v, seat, {"tax": 0.1, "band": [0.02, 0.9]}) == (0.25, "Reserves are thin; tighten now.")
    assert seen[0][:2] == DEFAULT_BRAIN_MAP["budget_officer"] and "Budget Office" in seen[0][2]
    broken = PersonaBrains(client_factory=lambda p, m: (lambda msgs: "no idea"))
    assert broken.advise_tax(v, seat, {"tax": 0.1}) is None
