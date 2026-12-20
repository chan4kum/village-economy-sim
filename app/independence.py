"""Personal independence: self-determination backed by options.

Four pillars per agent, each 0-1:

* economic agency - runway (savings net of debt, in days of living cost) and portable skill;
* legal autonomy  - the village's ``freedom`` (rights to move, speak, own; set by preset or slider);
* epistemic       - critical thinking; resists propaganda, bots and herd pressure;
* social          - resilience of identity and support when approval or an institution disappears.

Low-freedom societies reward conformity: independent minds pay a "non-conformity
tax" in loyalty and time. Persona biases and preset freedom levels are stylised.
"""

from __future__ import annotations

import random
from statistics import mean

from .models import Agent, DayEvent, Village

#: Persona tilts on (epistemic, social) - stylised.
BIAS: dict[str, tuple[float, float]] = {
    "scientist": (0.2, 0.0), "doctor": (0.1, 0.1), "entrepreneur": (0.1, 0.1), "official": (-0.1, 0.05),
    "free_rider": (-0.05, -0.1), "farmer": (-0.05, 0.15), "retiree": (0.0, 0.1), "merchant": (0.05, 0.05),
    "rating_analyst": (0.15, 0.0), "budget_officer": (0.1, 0.0), "party_ideologue": (-0.2, 0.1),
}


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def assign_independence(agent: Agent, rng: random.Random) -> None:
    """Draw critical thinking and social resilience, tilted by persona."""
    e, s = BIAS.get(agent.persona, (0.0, 0.0))
    agent.epistemic = round(_clamp(rng.uniform(0.25, 0.75) + e), 3)
    agent.resilience = round(_clamp(rng.uniform(0.25, 0.75) + s), 3)


def pillars(agent: Agent, v: Village, living_cost: float) -> dict[str, float]:
    """The four pillars and their mean (``overall``)."""
    runway = (agent.wealth - agent.debt) / max(living_cost, 1.0)  # days the agent could walk away
    economic = _clamp(0.6 * _clamp(runway / 10) + 0.4 * _clamp(agent.skill / 2))
    p = {"economic": round(economic, 3), "legal": round(v.freedom, 3),
         "epistemic": round(agent.epistemic, 3), "social": round(agent.resilience, 3)}
    p["overall"] = round(mean(p.values()), 3)
    return p


def conformity_tax(day: int, v: Village, rng: random.Random) -> list[DayEvent]:
    """In unfree societies, independent minds lose loyalty (and some are flagged); resilient ones cope better."""
    pressure = max(0.0, 0.5 - v.freedom) * 2  # 0 at freedom >= 0.5
    if not pressure:
        return []
    flagged = []
    for a in v.alive_agents():
        if a.epistemic <= 0.6:
            continue
        a.loyalty = max(0.0, a.loyalty - 0.01 * pressure * (1.2 - a.resilience))
        if rng.random() < 0.05 * pressure:
            a.energy = max(0.0, a.energy - 5)  # time lost to self-censorship, paperwork, meetings
            flagged.append(a)
    if not flagged or day % 5:
        return []
    names = ", ".join(a.name for a in flagged[:3])
    return [DayEvent(day, "FREEDOM", v.key,
                     f"Non-conformity tax: {names}{' and others' if len(flagged) > 3 else ''} pay for thinking aloud",
                     data={"kind": "conformity", "flagged": len(flagged), "freedom": v.freedom})]


def independence_metrics(v: Village, living_cost: float) -> dict[str, float]:
    alive = v.alive_agents()
    if not alive:
        return {"freedom": round(v.freedom, 3), "independence": 0.0, "critical_thinking": 0.0}
    return {"freedom": round(v.freedom, 3),
            "independence": round(mean(pillars(a, v, living_cost)["overall"] for a in alive), 3),
            "critical_thinking": round(mean(a.epistemic for a in alive), 3)}
