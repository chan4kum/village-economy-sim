"""Two tax systems: progressive income tax + VAT (market) vs enterprise levy + turnover tax (planned)."""

from __future__ import annotations

import pytest

from app.actions import EconomyContext, score_actions
from app.models import Agent, Village
from app.policy import CapitalistPolicy, PolicyContext, SocialistPolicy

LIVING = 10.0


def build(policy, wealths: list[float]) -> Village:
    v = Village(policy.key, "V", "X", policy)
    v.agents = [Agent(i, f"A{i}", policy.key, 30, 90, 90, w, 1.0) for i, w in enumerate(wealths, start=1)]
    return v


def by_kind(events, kind: str) -> float:
    return sum(e.amount for e in events if e.type == "TAX" and e.data.get("kind") == kind)


def test_market_taxes_income_progressively_above_an_allowance_plus_vat() -> None:
    p = CapitalistPolicy(tax_rate=0.1, vat=0.05)
    v = build(p, [100, 100, 100])
    revenue, events = p.collect_taxes(v, {1: 100.0, 2: 50.0, 3: 8.0}, PolicyContext(1, LIVING))
    # allowance 10 tax-free; 10..40 at 10%; above 40 at 20%.
    assert by_kind(events, "income") == pytest.approx((3 + 12) + (3 + 2) + 0)
    assert by_kind(events, "vat") == pytest.approx(3 * 0.05 * LIVING)
    assert revenue == pytest.approx(20 + 1.5)
    assert p.top_rate == pytest.approx(0.2) and p.last_breakdown["income"] == pytest.approx(20)


def test_planned_state_takes_its_share_at_the_enterprise_and_hides_a_turnover_tax() -> None:
    p = SocialistPolicy(tax_rate=0.7, turnover=0.2, personal_tax=0.0)
    v = build(p, [100, 100])
    revenue, events = p.collect_taxes(v, {1: 30.0, 2: 10.0}, PolicyContext(1, LIVING))
    assert by_kind(events, "enterprise") == pytest.approx(0.7 * 40)
    assert by_kind(events, "turnover") == pytest.approx(2 * 0.2 * LIVING)
    assert by_kind(events, "income") == 0  # this policy levies no personal income tax
    assert revenue == pytest.approx(28 + 4)


def test_top_earners_weigh_the_marginal_rate() -> None:
    star = Agent(1, "S", "x", 30, 90, 90, 50, 2.0)
    base = dict(day=1, tax_rate=0.1, other_tax_rate=0.1, safety_net=False, other_safety_net=False,
                expected_stipend=0, base_income=20, living_cost=8)
    flat = score_actions(star, EconomyContext(**base))
    prog = score_actions(star, EconomyContext(**base, top_tax_rate=0.4))
    assert prog["work_hard"] < flat["work_hard"]


def test_capital_income_pays_a_lower_rate_and_part_of_it_is_deferred() -> None:
    p = CapitalistPolicy(tax_rate=0.2, vat=0.0)
    v = build(p, [100, 100])
    v.agents[0].role, v.agents[1].role = "worker", "capitalist"
    _, events = p.collect_taxes(v, {1: 30.0, 2: 30.0}, PolicyContext(1, LIVING))
    wage_tax = sum(e.amount for e in events if e.agent_id == 1)
    capital_tax = sum(e.amount for e in events if e.agent_id == 2)
    assert 0 < capital_tax < wage_tax  # same income, owner pays less
    assert by_kind(events, "capital") == pytest.approx(30 * (1 - p.deferral) * p.capital_rate)
    assert p.last_breakdown["deferred"] == pytest.approx(30 * p.deferral)


def test_command_states_levy_a_small_personal_income_tax_and_some_abolish_it() -> None:
    from app.engine import SOCIALIST, SimConfig, Simulation
    p = SocialistPolicy(tax_rate=0.7, turnover=0.0, personal_tax=0.08)
    v = build(p, [100])
    _, events = p.collect_taxes(v, {1: 40.0}, PolicyContext(1, LIVING))
    assert by_kind(events, "income") == pytest.approx(0.08 * 40 * 0.3)  # on the wage left after the levy
    nk = Simulation(config=SimConfig(seed=1, socialist_preset="north_korea"))
    ussr = Simulation(config=SimConfig(seed=1, socialist_preset="ussr"))
    assert nk.villages[SOCIALIST].policy.personal_tax == 0.0 < ussr.villages[SOCIALIST].policy.personal_tax <= 0.13
