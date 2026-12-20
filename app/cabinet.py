"""The cabinet: ministers who run each village under its leader.

Offices exist in both villages, with US-style titles in Ironport and China-style
titles in Redwood:

* **Prime Minister / Premier** - steadies government (daily stability bonus).
* **Home Minister** - police and border guards (crackdowns, border captures).
* **Foreign Minister** - relations and trade with the other village.
* **Economics Minister** - sets the tax rate at each weekly budget review, moving it
  toward the government's mandate (``village.tax_target``) set by elections,
  lobbying (Ironport) or the Party's plan (Redwood).
* **Central Bank Governor** - sets the interest rate against inflation.

Vacancies are filled from the matching persona first, then by the leader's choice:
loyal, powerful cadres in Redwood; donors and experts in Ironport.
"""

from __future__ import annotations

import random

from .models import Agent, DayEvent, Village
from .personas import get_persona

OFFICES: tuple[str, ...] = ("prime_minister", "home_minister", "foreign_minister", "economics_minister",
                            "central_bank", "treasurer")
OFFICE_PERSONA = {"prime_minister": "prime_minister", "home_minister": "home_minister",
                  "foreign_minister": "foreign_minister", "economics_minister": "economics_minister",
                  "central_bank": "central_banker", "treasurer": "treasurer"}
TITLES: dict[str, dict[str, str]] = {
    "capitalist": {"prime_minister": "Chief of Staff (PM)", "home_minister": "Homeland Security Secretary",
                   "foreign_minister": "Secretary of State", "economics_minister": "Treasury Secretary",
                   "central_bank": "Reserve Bank Chair", "treasurer": "Treasurer"},
    "socialist": {"prime_minister": "Premier", "home_minister": "Minister of Public Security",
                  "foreign_minister": "Foreign Minister", "economics_minister": "Finance Minister",
                  "central_bank": "People's Bank Governor", "treasurer": "State Treasurer"},
}
BUDGET_EVERY = 7
MAX_TAX_STEP = 0.03
INFLATION_TARGET = 0.02
NEUTRAL_RATE = 0.01


def title(village: Village, office: str) -> str:
    return TITLES.get(village.key, TITLES["capitalist"])[office]


def holder(village: Village, office: str) -> Agent | None:
    """The living resident holding ``office``, if any."""
    aid = village.cabinet.get(office)
    return next((a for a in village.alive_agents() if a.id == aid and a.office == office), None)


def competence(agent: Agent | None) -> float:
    """0 (vacant) to ~1.5: skill, plus loyalty where the Party values it."""
    if agent is None:
        return 0.0
    return min(1.5, agent.skill) * (0.6 + 0.4 * agent.loyalty if agent.village == "socialist" else 1.0)


def _pick(village: Village, office: str, pool: list[Agent]) -> Agent:
    persona = OFFICE_PERSONA[office]
    matching = [a for a in pool if a.persona == persona]
    if matching:
        return max(matching, key=lambda a: a.skill)
    if office == "treasurer":  # the plan wants a loyal cadre, the market the best money manager
        if village.key == "socialist":
            return max(pool, key=lambda a: (a.role == "cadre", a.loyalty + 0.3 * a.skill))
        return max(pool, key=lambda a: a.skill)
    if village.key == "socialist":
        return max(pool, key=lambda a: (a.role == "cadre", a.power + 30 * a.loyalty))
    if office == "economics_minister":
        return max(pool, key=lambda a: (a.role in ("capitalist", "landlord"), a.wealth))  # the big donor
    return max(pool, key=lambda a: a.skill * get_persona(a.persona).influence)


def fill_cabinet(village: Village, day: int, rng: random.Random) -> list[DayEvent]:
    """Appoint someone to every vacant office."""
    events: list[DayEvent] = []
    leader_id = village.leader.agent_id if village.leader else None
    for office in OFFICES:
        if holder(village, office):
            continue
        pool = [a for a in village.alive_agents() if a.office is None and a.id != leader_id]
        if not pool:
            village.cabinet.pop(office, None)
            continue
        a = _pick(village, office, pool)
        a.office = office
        if office == "treasurer":
            a.persona = "treasurer"
        village.cabinet[office] = a.id
        events.append(DayEvent(day, "CABINET", village.key, f"{a.name} appointed {title(village, office)}",
                               a.id, a.name, None, {"office": office, "title": title(village, office)}))
    return events


def budget_review(village: Village, day: int, living_cost: float, advised: float | None = None) -> DayEvent | None:
    """On budget days the Treasurer moves tax toward the target (more competent: bigger steps).

    The target is the government's mandate, or ``advised`` when the financial institutions were heard.
    """
    if day % BUDGET_EVERY or village.tax_target is None:
        return None
    lo, hi = village.tax_band
    minister = holder(village, "treasurer")
    step = MAX_TAX_STEP * (0.4 + 0.4 * competence(minister))
    before = village.tax_rate
    target = min(hi, max(lo, village.tax_target if advised is None else advised))
    floor = living_cost * len(village.alive_agents())  # fiscal rule: about a day's living cost per resident
    ruled = village.treasury < floor and target < before
    if ruled:
        target = before  # no tax cut while the treasury is below its floor
    village.policy.tax_rate = before + max(-step, min(step, target - before))
    who = minister.name if minister else "The ministry"
    return DayEvent(day, "BUDGET", village.key,
                    f"Budget: {who} ({title(village, 'treasurer')}) sets tax {before:.0%} -> "
                    f"{village.tax_rate:.0%} ({'advised' if advised is not None else 'mandate'} {target:.0%}"
                    f"{'; fiscal rule blocks a cut' if ruled else ''})",
                    minister.id if minister else None, who, None,
                    {"tax_before": before, "tax_after": village.tax_rate, "target": target})


def rate_review(village: Village, day: int) -> DayEvent | None:
    """On budget days the central bank sets the interest rate with a simple Taylor-style rule."""
    if day % BUDGET_EVERY:
        return None
    governor = holder(village, "central_bank")
    before = village.interest_rate
    target = min(0.15, max(0.0, NEUTRAL_RATE + 1.5 * (village.inflation - INFLATION_TARGET)))
    village.interest_rate = round(before + 0.5 * (target - before), 4)  # gradualism: move halfway each review
    who = governor.name if governor else "The bank"
    return DayEvent(day, "RATES", village.key,
                    f"{who} ({title(village, 'central_bank')}) sets interest {before:.1%} -> "
                    f"{village.interest_rate:.1%} (inflation {village.inflation:.1%})",
                    governor.id if governor else None, who, None,
                    {"rate_before": before, "rate_after": village.interest_rate, "inflation": village.inflation})


def cabinet_state(village: Village) -> list[dict]:
    out = []
    for office in OFFICES:
        a = holder(village, office)
        out.append({"office": office, "title": title(village, office), "id": a.id if a else None,
                    "name": a.name if a else "(vacant)", "competence": round(competence(a), 2)})
    return out
