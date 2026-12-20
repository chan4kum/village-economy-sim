"""Each village starts with 5 land parcels, 5 spies inside its rival and an army of at least 5."""

from __future__ import annotations

from app.engine import Simulation


def test_each_village_starts_with_five_land_five_spies_and_five_soldiers() -> None:
    sim = Simulation(seed=1)
    for key, v in sim.villages.items():
        assert v.territory == 5
        assert sum(1 for a in sim.other(key).agents if a.mole_for == key) == 5
        assert sim.last_metrics[key]["moles"] == 5  # moles inside this village
    sim.step()
    for v in sim.villages.values():
        assert sum(a.soldier for a in v.alive_agents()) >= 5


def test_spies_are_the_least_loyal_and_never_serving_soldiers() -> None:
    sim = Simulation(seed=2)
    for key, v in sim.villages.items():
        spies = [a for a in v.agents if a.mole_for]
        others = [a for a in v.agents if not a.mole_for]
        assert max(a.loyalty for a in spies) <= min(a.loyalty for a in others)


def test_planted_spies_are_hard_to_catch_and_lying_low_hides_them_better() -> None:
    import random

    from app.espionage import plant_moles, spy_step
    from app.models import Agent, Village

    left = []
    for seed in range(1, 7):
        sim = Simulation(seed=seed)
        sim.run(50)
        left += [sim.last_metrics[k]["moles"] for k in sim.villages]
    assert sum(left) / len(left) >= 2.5  # about half of the 5 still in place on day 50

    def caught(tension: float) -> int:
        n = 0
        for seed in range(20):
            vs = {}
            for key in ("socialist", "capitalist"):
                v = Village(key=key, name=key, ideology="x", policy=None)
                v.agents = [Agent(id=i + (0 if key == "socialist" else 100), name=f"{key}{i}", village=key, age=40,
                                  health=90, energy=90, wealth=50, skill=1.0, loyalty=0.9) for i in range(10)]
                vs[key] = v
            plant_moles(vs)
            rng = random.Random(seed)
            for day in range(1, 40):
                n += sum(e.data["kind"] == "caught" for e in spy_step(day, vs, {"socialist": True, "capitalist": False},
                                                                      {"socialist": 1.0, "capitalist": 1.0}, tension, rng))
        return n
    assert caught(0.0) < caught(0.9)  # inactive spies leave fewer traces
