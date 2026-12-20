"""Socialist redistribution/bailouts and capitalist bonuses; money is conserved."""

from __future__ import annotations

import pytest

from app.models import Agent, Village
from app.policy import (CapitalistPolicy, PolicyContext, SocialistPolicy, apply_mayor_decision,
                        make_policy)

LIVING = 10.0


def build(policy, wealths: list[float], treasury: float = 0.0) -> Village:
    v = Village(policy.key, "V", "X", policy, treasury=treasury)
    v.agents = [Agent(i, f"A{i}", policy.key, 30, 90, 90, w, 1.0) for i, w in enumerate(wealths, start=1)]
    return v


def total_money(v: Village) -> float:
    return sum(a.wealth for a in v.alive_agents()) + v.treasury


def test_socialist_conserves_money_and_pays_equal_stipends() -> None:
    v = build(SocialistPolicy(tax_rate=0.7), [50, 40, 30, 20])
    incomes = {1: 40.0, 2: 20.0, 3: 10.0, 4: 0.0}
    before = total_money(v)
    events = v.policy.apply_end_of_day(v, incomes, PolicyContext(1, LIVING))
    assert total_money(v) == pytest.approx(before)
    levy = [e for e in events if e.type == "TAX" and e.data["kind"] == "enterprise"]
    assert sum(e.amount for e in levy) == pytest.approx(0.7 * 70)  # plus a hidden turnover tax
    stipends = {e.amount for e in events if e.type == "STIPEND"}
    assert len(stipends) == 1  # everyone gets the same amount
    assert len([e for e in events if e.type == "STIPEND"]) == 4


def test_socialist_bails_out_agents_below_living_cost() -> None:
    v = build(SocialistPolicy(tax_rate=0.7, turnover=0.0), [2.0, 100.0], treasury=500.0)
    events = v.policy.apply_end_of_day(v, {}, PolicyContext(1, LIVING))
    bail = [e for e in events if e.type == "BAILOUT"]
    assert [e.agent_id for e in bail] == [1]
    assert v.agents[0].wealth == pytest.approx(LIVING * 1.2)
    assert v.treasury == pytest.approx(500 - (LIVING * 1.2 - 2.0))


def test_socialist_bailout_fails_when_treasury_empty() -> None:
    v = build(SocialistPolicy(tax_rate=0.7, turnover=0.0), [1.0], treasury=0.0)
    events = v.policy.apply_end_of_day(v, {}, PolicyContext(1, LIVING))
    assert events[-1].type == "BAILOUT" and events[-1].data.get("failed") is True
    assert v.agents[0].wealth == 1.0


def test_capitalist_low_tax_and_top_earner_bonus() -> None:
    v = build(CapitalistPolicy(tax_rate=0.1, top_n=2), [10, 10, 10])
    incomes = {1: 100.0, 2: 50.0, 3: 10.0}
    for a in v.agents:
        a.wealth += incomes[a.id]
    before = total_money(v)
    skills = [a.skill for a in v.agents]
    events = v.policy.apply_end_of_day(v, incomes, PolicyContext(1, LIVING))
    assert total_money(v) == pytest.approx(before)
    # progressive: 10 tax-free, 10..40 at 10%, above 40 at 20% -> 15 + 5 + 0; plus 5% VAT on spending
    assert sum(e.amount for e in events if e.type == "TAX" and e.data["kind"] == "income") == pytest.approx(20.0)
    assert sum(e.amount for e in events if e.type == "TAX" and e.data["kind"] == "vat") == pytest.approx(1.5)
    bonus = [e for e in events if e.type == "BONUS"]
    assert [e.agent_id for e in bonus] == [1, 2]
    assert bonus[0].amount > bonus[1].amount > 0
    assert v.agents[0].skill == pytest.approx(skills[0] + 0.05)
    assert v.agents[2].skill == skills[2]
    assert not any(e.type in ("STIPEND", "BAILOUT") for e in events)


def test_tax_setter_clamps_and_registry() -> None:
    p = make_policy("capitalist", tax_rate=1.7)
    assert p.tax_rate == 1.0 and isinstance(p, CapitalistPolicy)
    p.tax_rate = -1
    assert p.tax_rate == 0.0


def test_mayor_decision_ignores_unknown_and_private_attributes() -> None:
    v = build(SocialistPolicy(0.7), [10])
    changed = apply_mayor_decision(v, {"tax_rate": 0.5, "nonsense": 1, "_tax_rate": 0.9})
    assert changed == ["tax_rate"] and v.tax_rate == 0.5
    assert apply_mayor_decision(v, None) == []


# --------------------------------------------------------------------------- #
# Command economy vs free market (settle: who gets the day's output)
# --------------------------------------------------------------------------- #
import random  # noqa: E402

from app.actions import EconomyContext, black_market  # noqa: E402
from app.models import BLACK_MARKET, STRIKE, WORK  # noqa: E402
from app.policy import BANK_LOAN, MONOPOLY_SHARE, STRIKE_SHARE  # noqa: E402


def market(roles: list[str], wealths: list[float], bank: float = 500.0) -> Village:
    v = build(CapitalistPolicy(tax_rate=0.1), wealths)
    for a, r in zip(v.agents, roles):
        a.role = r
    v.bank_capital = bank
    return v


def test_command_economy_pays_state_wages_regardless_of_output() -> None:
    v = build(SocialistPolicy(tax_rate=0.9), [10, 10, 10])
    incomes, _ = v.policy.settle(v, {1: 30.0, 2: 0.0, 3: 5.0}, {1: WORK, 2: "rest", 3: WORK},
                                 PolicyContext(1, LIVING), random.Random(0))
    for a in v.agents:
        a.wealth += incomes[a.id]  # the engine credits income before taxes
    v.policy.apply_end_of_day(v, incomes, PolicyContext(1, LIVING))
    w = [a.wealth for a in v.agents]
    assert max(w) - min(w) < 30 * 0.2  # output differences mostly flattened


def test_workers_earn_wage_share_and_owner_takes_profit() -> None:
    v = market(["capitalist", "worker", "worker"], [100, 10, 10])
    incomes, events = v.policy.settle(v, {1: 0.0, 2: 20.0, 3: 20.0}, {1: "rest", 2: WORK, 3: WORK},
                                      PolicyContext(1, LIVING), random.Random(0))
    share = v.effective_wage_share if hasattr(v, "effective_wage_share") else None
    assert incomes[2] == pytest.approx(incomes[3]) and 0 < incomes[2] < 20
    assert incomes[1] > 0 and any(e.type == "PROFIT" for e in events)
    assert all(a.employer_id == 1 for a in v.agents[1:])
    assert share is None or 0 < share < 1


def test_struggling_firm_takes_a_bank_loan() -> None:
    v = market(["capitalist", "worker", "worker"], [5, 10, 10])
    _, events = v.policy.settle(v, {1: 0.0, 2: 10.0, 3: 10.0}, {1: "rest", 2: WORK, 3: WORK},
                                PolicyContext(1, LIVING), random.Random(0))
    assert any(e.type == "LOAN" for e in events)
    assert v.agents[0].debt == BANK_LOAN and v.bank_capital == pytest.approx(500 - BANK_LOAN)


def test_firm_that_cannot_repay_goes_bankrupt_and_lays_off_workers() -> None:
    v = market(["capitalist", "worker", "worker"], [0, 10, 10], bank=0.0)
    owner = v.agents[0]
    owner.debt = 300.0
    _, events = v.policy.settle(v, {1: 0.0, 2: 0.0, 3: 0.0}, {1: "rest", 2: STRIKE, 3: "rest"},
                                PolicyContext(1, LIVING), random.Random(0))
    bk = next(e for e in events if e.type == "BANKRUPTCY")
    assert bk.agent_id == owner.id and set(bk.data["laid_off"]) == {2, 3}
    assert owner.role == "worker" and owner.debt == 0
    assert all(a.employer_id is None for a in v.agents)


def test_strike_raises_wages_when_enough_workers_join() -> None:
    v = market(["capitalist"] + ["worker"] * 4, [200, 5, 5, 5, 5])
    before = v.wage_share
    acts = {1: "rest", 2: STRIKE, 3: STRIKE, 4: WORK, 5: WORK}
    _, events = v.policy.settle(v, {1: 0, 2: 0, 3: 0, 4: 20, 5: 20}, acts, PolicyContext(1, LIVING),
                                random.Random(0))
    strike = next(e for e in events if e.type == "STRIKE")
    assert strike.data["success"] and v.wage_share > before
    assert 2 / 4 >= STRIKE_SHARE


def test_lone_striker_fizzles() -> None:
    v = market(["capitalist"] + ["worker"] * 5, [200, 5, 5, 5, 5, 5])
    before = v.wage_share
    acts = {1: "rest", 2: STRIKE, 3: WORK, 4: WORK, 5: WORK, 6: WORK}
    _, events = v.policy.settle(v, {i: 20.0 for i in range(1, 7)} | {2: 0.0}, acts, PolicyContext(1, LIVING),
                                random.Random(0))
    assert not next(e for e in events if e.type == "STRIKE").data["success"]
    assert v.wage_share == before


def test_dominant_firm_gains_monopoly_pricing() -> None:
    v = market(["capitalist", "capitalist"] + ["worker"] * 6, [300, 300] + [5] * 6)
    for a in v.agents[2:]:
        a.employer_id = 1
    v.agents[7].employer_id = 2
    outputs = {a.id: (20.0 if a.role == "worker" else 0.0) for a in v.agents}
    _, events = v.policy.settle(v, outputs, {a.id: WORK for a in v.agents}, PolicyContext(1, LIVING),
                                random.Random(0))
    assert any(e.type == "MONOPOLY" for e in events) and v.monopoly_id == 1
    assert v.market_price > 1.0 and MONOPOLY_SHARE == 0.6


def test_black_market_pays_or_gets_cracked_down() -> None:
    a = Agent(1, "A", "socialist", 30, 90, 90, 100.0, 1.0, loyalty=0.2)
    ctx = EconomyContext(day=1, tax_rate=0.7, other_tax_rate=0.1, safety_net=True, other_safety_net=False,
                         expected_stipend=5, base_income=20, living_cost=10, system="command",
                         shortage_index=0.5, crackdown_risk=0.0)
    ok = black_market(a, ctx, random.Random(0))
    assert ok.action == BLACK_MARKET and ok.success and ok.income > 0 and not ok.taxable
    ctx.crackdown_risk = 1.0
    caught = black_market(a, ctx, random.Random(0))
    assert not caught.success and caught.income < 0 and caught.loyalty_delta < 0
