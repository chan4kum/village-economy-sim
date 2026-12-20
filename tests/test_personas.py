"""Real-world personas: traits, identical mix in both villages, behaviour, life cycle."""

from __future__ import annotations

import random
from collections import Counter

from app.actions import EconomyContext, score_actions
from app.engine import CAPITALIST, SOCIALIST, SimConfig, Simulation
from app.models import INNOVATE, MIGRATE, REST, WORK, Agent
from app.personas import PERSONA_MIX, PERSONAS, persona_deck


def ctx(**kw) -> EconomyContext:
    base = dict(day=20, tax_rate=0.7, other_tax_rate=0.1, safety_net=True, other_safety_net=False,
                expected_stipend=9.0, base_income=20.0, living_cost=10.0)
    base.update(kw)
    return EconomyContext(**base)


def agent(persona: str, **kw) -> Agent:
    base = dict(id=1, name="X", village=SOCIALIST, age=35, health=80, energy=70, wealth=60, skill=1.2,
                persona=persona)
    base.update(kw)
    return Agent(**base)


def test_registry_and_mix() -> None:
    from app.personas import INSTITUTION_PERSONAS
    born = set(PERSONAS) - INSTITUTION_PERSONAS  # institution heads are appointed, never dealt at birth
    assert set(PERSONA_MIX) == born
    assert sum(PERSONA_MIX.values()) == 24
    assert {"entrepreneur", "factory_worker", "farmer", "scientist", "doctor", "official",
            "merchant", "free_rider", "retiree", "businessman", "prime_minister", "home_minister",
            "foreign_minister", "economics_minister", "central_banker"} == born
    for p in PERSONAS.values():
        assert p.label and p.icon and p.description
        assert 0 < p.age_range[0] < p.age_range[1]


def test_deck_matches_mix_exactly_for_24_and_scales() -> None:
    assert Counter(persona_deck(24, random.Random(1))) == Counter(PERSONA_MIX)
    deck = persona_deck(50, random.Random(1))
    assert len(deck) == 50 and set(deck) == set(PERSONA_MIX)


def test_both_villages_get_identical_personas() -> None:
    sim = Simulation(seed=3)
    soc, cap = sim.villages[SOCIALIST].agents, sim.villages[CAPITALIST].agents
    assert [(a.age, a.skill) for a in soc] == [(a.age, a.skill) for a in cap]
    # Institution heads and Treasurers take on an appointed persona; everyone else matches one-to-one.
    appointed = lambda a: a.institution or a.office == "treasurer"  # noqa: E731
    assert all(s.persona == c.persona for s, c in zip(soc, cap) if not (appointed(s) or appointed(c)))
    heads = sum(1 for a in soc if a.institution)
    assert sum(Counter(a.persona for a in soc if not a.institution).values()) == sum(PERSONA_MIX.values()) - heads


def test_starting_ages_follow_persona() -> None:
    sim = Simulation(seed=4)
    for a in sim.villages[SOCIALIST].agents:
        if a.institution:  # appointed later in life to an institution
            continue
        lo, hi = PERSONAS[a.persona].age_range
        assert lo <= a.age <= hi


def test_traits_shape_scores() -> None:
    c = ctx()
    assert score_actions(agent("free_rider"), c)[REST] > score_actions(agent("factory_worker"), c)[REST]
    assert score_actions(agent("entrepreneur"), c)[INNOVATE] > score_actions(agent("farmer"), c)[INNOVATE]
    assert score_actions(agent("farmer"), c)[WORK] > score_actions(agent("official"), c)[WORK]
    hi_skill = dict(skill=1.8)
    assert score_actions(agent("entrepreneur", **hi_skill), c)[MIGRATE] > \
        score_actions(agent("farmer", **hi_skill), c)[MIGRATE]


def test_free_riding_is_worse_with_a_safety_net() -> None:
    a = agent("free_rider")
    with_net = score_actions(a, ctx())[REST]
    without = score_actions(a, ctx(safety_net=False, expected_stipend=0.0, tax_rate=0.1))[REST]
    assert with_net > without


def test_agents_retire_at_65() -> None:
    sim = Simulation(seed=5)
    a = next(x for x in sim.villages[CAPITALIST].agents if x.persona == "factory_worker")
    a.age, a.health = 64.9, 100.0
    sim.step()
    assert a.persona == "retiree"


def test_children_never_born_retired() -> None:
    sim = Simulation(seed=6, config=SimConfig(birth_chance=1.0, birth_wealth_threshold=1.0))
    born = [e for e in sim.run(15) if e.type == "BIRTH"]
    assert born
    assert all(sim.agent(e.agent_id).persona != "retiree" for e in born
               if sim.agent(e.agent_id).age < 65)


def test_persona_in_state_and_breakdown() -> None:
    sim = Simulation(seed=7)
    sim.step()
    v = sim.state()["villages"][SOCIALIST]
    assert all(a["persona"] in PERSONAS for a in v["agents"])
    rows = v["personas"]
    assert set(rows) <= set(PERSONAS)
    assert sum(r["count"] for r in rows.values()) == len(v["agents"])
    assert {"label", "icon", "count", "avg_wealth", "avg_health"} <= next(iter(rows.values())).keys()


def test_persona_registry_is_immutable() -> None:
    import dataclasses

    import pytest
    with pytest.raises(dataclasses.FrozenInstanceError):
        PERSONAS["farmer"].work = 2.0  # type: ignore[misc]
