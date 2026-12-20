"""Country presets: stylised party-state and market economies."""

from __future__ import annotations

import pytest

from app.engine import CAPITALIST, SOCIALIST, SimConfig, Simulation
from app.presets import PRESETS, get_preset, presets_for


def sim(soc: str = "classic", cap: str = "classic", seed: int = 1) -> Simulation:
    return Simulation(config=SimConfig(seed=seed, socialist_preset=soc, capitalist_preset=cap))


def test_every_preset_is_valid_for_its_side() -> None:
    assert {p.key for p in presets_for("command")} >= {"classic", "ussr", "china", "cuba", "laos", "north_korea", "vietnam"}
    assert {p.key for p in presets_for("market")} >= {"classic", "usa", "singapore", "switzerland", "sweden", "india"}
    for p in PRESETS.values():
        lo, hi = p.tax_band
        assert 0.0 <= lo <= p.tax_rate <= hi <= 0.95 and p.blurb


def test_unknown_or_wrong_side_preset_fails_fast() -> None:
    with pytest.raises(ValueError):
        get_preset("atlantis", "market")
    with pytest.raises(ValueError):
        get_preset("sweden", "command")


def test_classic_presets_keep_the_default_world() -> None:
    a, b = Simulation(seed=3), sim(seed=3)
    a.run(15)
    b.run(15)
    assert a.state()["villages"] == b.state()["villages"]


def test_presets_rename_villages_and_set_policy() -> None:
    s = sim("china", "sweden")
    soc, cap = s.villages[SOCIALIST], s.villages[CAPITALIST]
    assert "China" in soc.name and "Sweden" in cap.name
    assert soc.tax_rate == get_preset("china", "command").tax_rate
    assert cap.tax_rate == get_preset("sweden", "market").tax_rate
    assert s.living[SOCIALIST].capture_chance == get_preset("china", "command").capture_chance
    assert cap.labor_protection == get_preset("sweden", "market").labor_protection


def test_market_reform_loosens_the_police_state() -> None:
    china, nk = sim("china"), sim("north_korea")
    c, n = china._context(china.villages[SOCIALIST]), nk._context(nk.villages[SOCIALIST])
    assert c.crackdown_risk < n.crackdown_risk and c.surveillance < n.surveillance
    assert c.job_skill_cap > n.job_skill_cap


def test_nordic_welfare_tops_up_the_poor() -> None:
    def welfare(cap: str) -> int:
        s = sim(cap=cap, seed=2)
        return sum(1 for e in s.run(20) if e.type == "WELFARE")
    assert welfare("sweden") > 0 and welfare("usa") == 0


def test_mandate_stays_inside_the_preset_band() -> None:
    s = sim("vietnam", "sweden", seed=5)
    s.run(40)
    for key, v in s.villages.items():
        lo, hi = v.tax_band
        assert lo - 1e-9 <= v.tax_rate <= hi + 1e-9


def test_india_vs_china_differ_in_demography_faith_media_outreach_and_sector() -> None:
    from statistics import mean
    from app.actions import EconomyContext, score_actions
    from app.models import Agent
    from app.religion import NONE
    s = sim("china", "india")
    china, india = s.villages[SOCIALIST], s.villages[CAPITALIST]
    # Young, growing India vs an older, shrinking China (stylised).
    assert mean(a.age for a in china.agents) > mean(a.age for a in india.agents) + 8
    assert s.fertility[SOCIALIST] < 1.0 < s.fertility[CAPITALIST]
    # Pluralist, Hindu-majority India; mostly non-religious China.
    faiths = lambda v: [a.religion for a in v.agents]
    assert faiths(india).count("hinduism") > len(india.agents) / 2 and "islam" in faiths(india)
    assert faiths(china).count(NONE) > len(china.agents) / 2
    # Open, contentious media vs censorship; Belt and Road outreach vs multi-alignment.
    assert india.polarisation > china.polarisation
    assert s.outreach[SOCIALIST] > s.outreach[CAPITALIST]
    # Manufacturing vs services: same person, different pull towards factory work or innovation.
    a = Agent(id=1, name="x", village="x", age=30, health=90, energy=90, wealth=50, skill=1.5)
    base = dict(day=1, tax_rate=0.2, other_tax_rate=0.2, safety_net=False, other_safety_net=False,
                expected_stipend=0, base_income=20, living_cost=8)
    mfg = score_actions(a, EconomyContext(**base, work_bias=1.2))
    svc = score_actions(a, EconomyContext(**base, innovation_bias=1.3))
    assert mfg["work_hard"] / mfg["innovate"] > svc["work_hard"] / svc["innovate"]
