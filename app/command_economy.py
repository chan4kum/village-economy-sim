"""How a planned economy really handled idleness and idle money (stylised).

* **Compulsory labour.** Able-bodied adults who choose to idle are assigned work by the
  labour office (anti-"parasitism" rules); some absenteeism always survives.
* **Forced savings.** With little to buy, cash piles up (the "monetary overhang"). Every
  ``BOND_EVERY`` days savers above a floor must put part of the excess into state bonds,
  which move money to the treasury instead of chasing scarce goods.
"""

from __future__ import annotations

import random

from .models import Agent, DayEvent, Village

ABSENTEEISM = 0.12          # share of assigned idlers who still skip work
WORK_AGE = (18.0, 60.0)
FIT_HEALTH, FIT_ENERGY = 50.0, 35.0
BOND_EVERY = 10
BOND_FLOOR_DAYS = 30        # savings below this many days of living cost are left alone
BOND_SHARE = 0.25            # share of the excess subscribed each time


def assign_labour(agent: Agent, action: str, rng: random.Random) -> str:
    """The labour office turns an able adult's idle day into work (except for a little absenteeism)."""
    if action != "rest" or agent.soldier or agent.office:
        return action
    if not WORK_AGE[0] <= agent.age < WORK_AGE[1] or agent.health < FIT_HEALTH or agent.energy < FIT_ENERGY:
        return action
    return action if rng.random() < ABSENTEEISM else "work_hard"


def labour_event(day: int, v: Village, assigned: int) -> DayEvent | None:
    if not assigned:
        return None
    return DayEvent(day, "LABOUR", v.key, f"The labour office assigned {assigned} idle adults to work",
                    data={"kind": "labour", "assigned": assigned})


def overhang(v: Village, living_cost: float) -> float:
    """Average cash per resident in months of living cost: money with nothing to buy."""
    alive = v.alive_agents()
    if not alive:
        return 0.0
    return round(sum(a.wealth for a in alive) / len(alive) / (30 * living_cost), 3)


def state_bonds(day: int, v: Village, living_cost: float) -> list[DayEvent]:
    """Subscription day: savers above the floor buy compulsory state bonds."""
    if day % BOND_EVERY:
        return []
    floor = BOND_FLOOR_DAYS * living_cost
    raised = 0.0
    for a in v.alive_agents():
        if a.wealth > floor:
            amount = BOND_SHARE * (a.wealth - floor)
            a.wealth -= amount
            a.bonds += amount
            raised += amount
    if raised <= 0:
        return []
    v.treasury += raised
    return [DayEvent(day, "BONDS", v.key, f"State bond drive: savers subscribed ${raised:.0f} to the plan",
                     amount=raised, data={"kind": "bonds", "raised": round(raised, 1)})]
