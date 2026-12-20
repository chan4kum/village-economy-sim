"""Governance: Central Committee plans/coups/purges vs weekly elections and lobbying."""

from __future__ import annotations

import random

from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.governance import (COUP_MARGIN, ELECTION_EVERY, LOBBY_THRESHOLD, PLAN_EVERY, PURGE_COOLDOWN, CentralCommittee,
                            Electoral, GovContext, compute_power, days_to_election)


def gctx(day: int, opw: float = 15.0) -> GovContext:
    return GovContext(day=day, living_cost=10.0, output_per_worker=opw)


def soc(seed: int = 1):
    sim = Simulation(seed=seed)
    return sim, sim.villages[SOCIALIST]


def cap(seed: int = 1):
    sim = Simulation(seed=seed)
    return sim, sim.villages[CAPITALIST]


# ----------------------------------------------------------------- socialist
def test_committee_installs_most_powerful_cadre_and_issues_plan_on_day_1() -> None:
    _, v = soc()
    events = CentralCommittee().govern(v, gctx(1), random.Random(0))
    assert {"LEADER", "PLAN"} <= {e.type for e in events}
    cadres = [a for a in v.alive_agents() if a.role == "cadre"]
    assert cadres and v.leader.agent_id == max(cadres, key=lambda a: a.power).id
    assert v.leader.title == "General Secretary"
    assert v.plan.issued_day == 1 and v.plan.expires_day == PLAN_EVERY


def test_plans_every_five_days_and_no_elections() -> None:
    sim, _ = soc(2)
    events = sim.run(11)
    assert PLAN_EVERY == 5
    assert [e.day for e in events if e.type == "PLAN"] == [1, 6, 11]
    assert not [e for e in events if e.type == "ELECTION" and e.village == SOCIALIST]


def test_power_reflects_loyalty_rank_faction_and_crises() -> None:
    _, v = soc(3)
    a = v.alive_agents()[0]
    a.role, a.loyalty, a.crises_survived = "worker", 0.2, 0
    low = compute_power(a, is_leader=False)
    a.loyalty = 0.9
    assert compute_power(a, is_leader=False) > low
    a.role = "cadre"
    cadre = compute_power(a, is_leader=False)
    assert cadre > compute_power(a.__class__(**{**a.__dict__, "role": "worker"}), is_leader=False)
    a.crises_survived = 5
    assert compute_power(a, is_leader=False) > cadre


def test_coup_when_rival_decisively_outpowers_leader() -> None:
    _, v = soc(4)
    gov = CentralCommittee()
    gov.govern(v, gctx(1), random.Random(0))
    old = v.leader.agent_id
    rival = next(a for a in v.alive_agents() if a.id != old)
    rival.loyalty, rival.role, rival.crises_survived = 1.0, "cadre", 40
    events = gov.govern(v, gctx(2), random.Random(0))
    coup = next(e for e in events if e.type == "COUP")
    assert coup.data["old_id"] == old and coup.data["new_id"] == rival.id
    assert v.leader.agent_id == rival.id
    deposed = next(a for a in v.alive_agents() if a.id == old)
    assert deposed.role == "worker" and deposed.loyalty < 0.3
    assert COUP_MARGIN == 1.15


def test_no_coup_against_a_strong_leader() -> None:
    _, v = soc(5)
    gov = CentralCommittee()
    gov.govern(v, gctx(1), random.Random(0))
    for d in range(2, 5):
        assert not [e for e in gov.govern(v, gctx(d), random.Random(d)) if e.type in ("COUP", "PURGE")]


def test_crisis_forces_a_purge_even_without_a_strong_rival() -> None:
    _, v = soc(6)
    gov = CentralCommittee()
    gov.govern(v, gctx(1), random.Random(0))
    old = v.leader.agent_id
    v.shortage_streak = 3
    assert not [e for e in gov.govern(v, gctx(2), random.Random(0)) if e.type == "PURGE"]  # new leader's grace period
    day = 1 + PURGE_COOLDOWN
    events = gov.govern(v, gctx(day), random.Random(0))
    purge = next(e for e in events if e.type == "PURGE")
    assert purge.data["reason"] == "shortages" and v.leader.agent_id != old
    assert v.shortage_streak == 0
    v.stability = 10.0
    later = gov.govern(v, gctx(day + PURGE_COOLDOWN), random.Random(0))
    assert next(e for e in later if e.type == "PURGE").data["reason"] == "instability"


def test_shortages_weaken_the_leader() -> None:
    _, v = soc(7)
    gov = CentralCommittee()
    gov.govern(v, gctx(1), random.Random(0))
    strong = gov.leader_power(v)
    v.shortage_index, v.stability = 0.6, 40.0
    assert gov.leader_power(v) < strong


# ---------------------------------------------------------------- capitalist
def test_elections_on_day_1_then_every_seventh_day() -> None:
    sim, _ = cap(8)
    events = sim.run(21)
    assert ELECTION_EVERY == 7
    assert [e.day for e in events if e.type == "ELECTION"] == [1, 7, 14, 21]
    assert days_to_election(1) == 6 and days_to_election(6) == 1 and days_to_election(7) == 7


def test_election_has_platform_candidates_and_votes_add_up() -> None:
    _, v = cap(9)
    ev = next(e for e in Electoral().govern(v, gctx(7), random.Random(1)) if e.type == "ELECTION")
    cands = ev.data["candidates"]
    assert 2 <= len(cands) <= 3
    assert {c["platform"] for c in cands} >= {"pro_business", "pro_labor"}
    assert sum(ev.data["votes"].values()) == ev.data["turnout"] == len(v.alive_agents())
    assert v.leader.title == "Mayor" and v.leader.platform in {"pro_business", "pro_labor"}


def test_owners_vote_pro_business_and_platform_applies() -> None:
    _, v = cap(10)
    for a in v.alive_agents():
        a.role = "capitalist"
    before = v.tax_rate
    ev = next(e for e in Electoral().govern(v, gctx(7), random.Random(2)) if e.type == "ELECTION")
    assert ev.data["winner_platform"] == "pro_business"
    assert v.tax_target < before  # the Economics Minister then moves tax toward this mandate


def test_workers_vote_pro_labor_and_get_wage_floor() -> None:
    _, v = cap(11)
    for a in v.alive_agents():
        a.role, a.wealth = "worker", 5.0
    v.rent = 12.0
    floor = v.labor_protection
    ev = next(e for e in Electoral().govern(v, gctx(14), random.Random(3)) if e.type == "ELECTION")
    assert ev.data["winner_platform"] == "pro_labor"
    assert v.labor_protection > floor


def test_lobbying_shifts_policy_and_is_spent() -> None:
    _, v = cap(12)
    gov = Electoral()
    gov.govern(v, gctx(1), random.Random(0))
    v.lobby_pressure = LOBBY_THRESHOLD + 5
    tgt, lab = v.tax_target, v.labor_protection
    events = gov.govern(v, gctx(3), random.Random(0))
    assert any(e.type == "LOBBY" for e in events)
    assert v.tax_target < tgt and v.labor_protection < lab and v.lobby_pressure < LOBBY_THRESHOLD


def test_campaign_money_swings_votes() -> None:
    def pro_business_votes(pressure: float) -> int:
        _, v = cap(13)
        v.lobby_pressure = pressure
        ev = next(e for e in Electoral().govern(v, gctx(7), random.Random(4)) if e.type == "ELECTION")
        return ev.data["votes"]["pro_business"]
    assert pro_business_votes(400.0) > pro_business_votes(0.0)
