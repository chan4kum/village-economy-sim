"""Engine: determinism, ageing/death, births, migration, shocks, winner, tax validation."""

from __future__ import annotations

import random

import pytest

from app.actions import EconomyContext
from app.engine import CAPITALIST, SOCIALIST, SimConfig, Simulation
from app.living import StateLiving
from app.models import Agent, MIGRATE, REST, Village


def events_of(sim: Simulation, days: int) -> list[dict]:
    return [e.to_dict() for e in sim.run(days)]


def test_same_seed_is_fully_reproducible() -> None:
    assert events_of(Simulation(seed=7), 20) == events_of(Simulation(seed=7), 20)


def test_different_seeds_differ() -> None:
    assert events_of(Simulation(seed=1), 5) != events_of(Simulation(seed=2), 5)


def test_villages_start_with_identical_profiles() -> None:
    sim = Simulation(seed=3)
    soc = [(a.age, a.wealth, a.skill) for a in sim.villages[SOCIALIST].agents]
    cap = [(a.age, a.wealth, a.skill) for a in sim.villages[CAPITALIST].agents]
    assert soc == cap and len(soc) == sim.config.population


def test_step_ages_agents() -> None:
    sim = Simulation(seed=4)
    agent = sim.villages[SOCIALIST].agents[0]
    age = agent.age
    sim.step()
    if agent.alive:
        assert agent.age == pytest.approx(age + sim.config.age_per_day)


def test_failing_health_kills_agent_and_moves_it_to_graveyard() -> None:
    sim = Simulation(seed=5)
    village = sim.villages[CAPITALIST]
    agent = village.agents[0]
    # Age decay (200-65)*0.05 = 6.75/day exceeds the best daily recovery (rest +5, fed +1.5).
    agent.health, agent.age = 0.1, 200.0
    events = sim.step()
    deaths = [e for e in events if e.type == "DEATH" and e.agent_id == agent.id]
    assert len(deaths) == 1
    assert not agent.alive and agent in village.dead and agent not in village.agents
    assert village.total_deaths == 1
    assert sim.last_metrics[CAPITALIST]["survival_rate"] < 1.0


def test_prosperous_village_has_births() -> None:
    sim = Simulation(seed=6, config=SimConfig(birth_chance=1.0, birth_wealth_threshold=1.0))
    pop = len(sim.villages[CAPITALIST].alive_agents())
    events = sim.step()
    births = [e for e in events if e.type == "BIRTH" and e.village == CAPITALIST]
    assert len(births) == 1
    assert sim.villages[CAPITALIST].total_births == 1
    born = sim.agent(births[0].agent_id)
    assert born is not None and born.alive and born.village == CAPITALIST
    assert len(sim.villages[CAPITALIST].alive_agents()) >= pop  # +1 birth, minus any deaths


class MigrateIds:
    """Decision model that sends the chosen agents across the bridge and rests everyone else."""

    def __init__(self, ids: set[int]) -> None:
        self.ids = ids

    def choose(self, agent: Agent, ctx: EconomyContext, rng: random.Random) -> str:
        return MIGRATE if agent.id in self.ids else REST


def test_migration_moves_agent_and_emits_arrival_event() -> None:
    sim = Simulation(seed=8, living={SOCIALIST: StateLiving(capture_chance=0.0)})
    mover = sim.villages[SOCIALIST].agents[0]
    sim.decision_model = MigrateIds({mover.id})
    events = sim.step()
    arrive = [e for e in events if e.type == "MIGRATE" and e.data.get("phase") == "arrive"]
    assert len(arrive) == 1 and arrive[0].agent_id == mover.id
    assert arrive[0].data["from"] == SOCIALIST and arrive[0].data["to"] == CAPITALIST
    assert mover.village == CAPITALIST and mover in sim.villages[CAPITALIST].agents
    assert sim.villages[SOCIALIST].migrants_out == 1 and sim.villages[CAPITALIST].migrants_in == 1


def test_migration_is_capped_per_day() -> None:
    sim = Simulation(seed=9, config=SimConfig(max_migrants_per_day=1),
                     living={SOCIALIST: StateLiving(capture_chance=0.0)})
    ids = {a.id for a in sim.villages[SOCIALIST].agents[:3]}
    sim.decision_model = MigrateIds(ids)
    events = sim.step()
    phases = [e.data.get("phase") for e in events if e.type == "MIGRATE"]
    assert phases.count("arrive") == 1 and phases.count("turned_back") == 2


def test_scheduled_shock_starts_and_wears_off() -> None:
    sim = Simulation(seed=10, config=SimConfig(shock_every=5, shock_duration=3))
    sim.run(4)
    assert not sim.shock.active
    start = [e for e in sim.step() if e.type == "SHOCK"]
    assert start and start[0].data["phase"] == "start" and sim.shock.active
    assert sim.shock.days_left == 2
    sim.step()
    end = [e for e in sim.step() if e.type == "SHOCK"]
    assert end and end[0].data["phase"] == "end" and not sim.shock.active


def test_manual_shock_lasts_requested_days() -> None:
    sim = Simulation(seed=11, config=SimConfig(shock_every=0))
    sim.trigger_shock("drought", 3)
    first = [e for e in sim.step() if e.type == "SHOCK"]
    assert first[0].data["manual"] is True and first[0].day == 1
    assert sim.shock.kind == "drought" and sim.shock.days_left == 2
    sim.run(2)
    assert not sim.shock.active


def test_daily_winner_has_highest_earnings() -> None:
    sim = Simulation(seed=12)
    for _ in range(5):
        events = sim.step()
        winner = [e for e in events if e.type == "WINNER"][0]
        m = sim.last_metrics
        best = max((SOCIALIST, CAPITALIST), key=lambda k: m[k]["daily_earnings"])
        assert winner.village == best
    assert sim.villages[SOCIALIST].wins + sim.villages[CAPITALIST].wins == 5


def test_set_tax_validates_range() -> None:
    sim = Simulation(seed=13)
    assert sim.set_tax(SOCIALIST, 0.95) == 0.95
    for bad in (-0.01, 0.96, 2.0):
        with pytest.raises(ValueError):
            sim.set_tax(SOCIALIST, bad)
    with pytest.raises(KeyError):
        sim.set_tax("atlantis", 0.5)


class FixedMayor:
    last_reason = "test"

    def advise(self, village: Village, metrics: dict, day: int) -> dict[str, float] | None:
        return {"tax_rate": 0.33} if day == 1 else None


def test_mayor_hook_changes_tax_and_emits_event() -> None:
    sim = Simulation(seed=14, mayors={SOCIALIST: FixedMayor()})
    events = sim.step()
    mayor = [e for e in events if e.type == "MAYOR"]
    assert len(mayor) == 1 and mayor[0].data["after"] == 0.33
    assert sim.villages[SOCIALIST].tax_rate == 0.33


def test_state_is_json_ready() -> None:
    import json

    sim = Simulation(seed=15)
    sim.run(3)
    state = sim.state()
    json.dumps(state)
    assert state["day"] == 3 and len(state["history"]) == 3 and state["events"]
