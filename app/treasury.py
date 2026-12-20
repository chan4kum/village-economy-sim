"""The Treasurer: each village's dedicated financial decision-maker.

Every budget day the Treasurer (a cabinet office) makes three money decisions:

* tax - ``cabinet.budget_review`` moves the rate toward the council's advice
  (bigger steps for a more competent Treasurer);
* public salaries - pays the cabinet, institution heads and agency heads a daily
  salary out of the treasury: flat in the planned village, scaled by competence
  in the market village; unpaid staff lose loyalty;
* new institutions - founds at most one needed agency per review when the treasury
  can afford twice its cost, and appoints a head.

Agencies, per side (stylised):

* both: an environment agency (pollution is cleaned up faster);
* market: a Consumer Protection Bureau (ads pull half the sales);
* planned: a Party Control Commission (the deep state shrinks a little every day).
"""

from __future__ import annotations

from typing import Any, Callable

from .cabinet import BUDGET_EVERY, competence, holder
from .models import Agent, DayEvent, Village

SALARY_CAP = 0.5        # x living cost: a public salary tops up, it doesn't replace work
SALARY_SHARE = 0.05     # share of the treasury the whole payroll may take per day
UNPAID_LOYALTY = 0.02
AGENCY_HEAD = "agency:"

Trigger = Callable[[Village, dict[str, Any]], bool]
#: side -> agency key -> (title, founding cost, when it is needed)
AGENCIES: dict[str, dict[str, tuple[str, float, Trigger]]] = {
    "capitalist": {
        "environment": ("Environmental Protection Agency", 120.0, lambda v, m: v.pollution >= 0.08),
        "consumer": ("Consumer Protection Bureau", 100.0, lambda v, m: m.get("gini", 0.0) > 0.5),
    },
    "socialist": {
        "environment": ("Environmental Inspectorate", 120.0, lambda v, m: v.pollution >= 0.08),
        "control": ("Party Control Commission", 100.0, lambda v, m: v.deep_state > 0.3),
    },
}


def servants(v: Village) -> list[Agent]:
    """Everyone on the public payroll: cabinet, institution heads and agency heads."""
    return [a for a in v.alive_agents() if a.office or a.institution]


def set_salary(v: Village, living_cost: float) -> float:
    """The Treasurer's salary decision: as much as the treasury can carry, up to the cap."""
    n = max(1, len(servants(v)))
    v.salary = round(min(SALARY_CAP * living_cost, SALARY_SHARE * max(0.0, v.treasury) / n), 2)
    return v.salary


def pay_salaries(day: int, v: Village, command: bool) -> list[DayEvent]:
    """Pay today's salaries out of the treasury; staff who go unpaid lose loyalty."""
    staff = servants(v)
    paid = 0.0
    for a in staff:
        due = v.salary if command else v.salary * (0.5 + competence(a) / 1.5)  # flat vs merit pay
        pay = min(due, max(0.0, v.treasury))
        v.treasury -= pay
        a.wealth += pay
        paid += pay
        if pay < due:  # a promised salary went unpaid
            a.loyalty = max(0.0, a.loyalty - UNPAID_LOYALTY)
    v.payroll = round(paid, 2)
    if day % BUDGET_EVERY or not staff or v.salary <= 0:  # nothing budgeted, nothing to report
        return []
    return [DayEvent(day, "PAYROLL", v.key, f"Public payroll: {len(staff)} servants paid ${paid:.0f} today",
                     amount=paid, data={"kind": "salary", "staff": len(staff), "salary": v.salary})]


def _appoint_head(v: Village, key: str, command: bool) -> Agent | None:
    pool = [a for a in v.alive_agents() if not a.office and not a.institution and not a.soldier]
    if not pool:
        return None
    head = max(pool, key=(lambda a: (a.role == "cadre", a.loyalty)) if command else (lambda a: a.skill))
    head.institution = AGENCY_HEAD + key
    v.agencies[key] = head.id
    return head


def treasury_review(day: int, v: Village, metrics: dict[str, Any], living_cost: float,
                    command: bool) -> list[DayEvent]:
    """Budget-day decisions after tax: salaries, then perhaps one new institution."""
    events: list[DayEvent] = []
    treasurer = holder(v, "treasurer")
    who = treasurer.name if treasurer else "The treasury"
    set_salary(v, living_cost)
    for key in v.agencies:  # re-staff agencies whose head died or left
        if not any(a.id == v.agencies[key] and a.institution == AGENCY_HEAD + key for a in v.alive_agents()):
            _appoint_head(v, key, command)
    for key, (name, cost, needed) in AGENCIES[v.key].items():
        if key in v.agencies or not needed(v, metrics) or v.treasury < 2 * cost:
            continue
        v.treasury -= cost
        head = _appoint_head(v, key, command)
        events.append(DayEvent(day, "INSTITUTION", v.key,
                               f"{who} founded the {name} (${cost:.0f})"
                               + (f", headed by {head.name}" if head else ""),
                               treasurer.id if treasurer else None, who, cost,
                               {"kind": "founded", "agency": key, "title": name,
                                "head": head.id if head else None}))
        break  # one new institution per budget
    return events


def agency_effects(v: Village) -> None:
    """Daily effects of agencies that work outside other modules."""
    if "control" in v.agencies:
        v.deep_state = max(0.0, v.deep_state - 0.005)


def describe(v: Village) -> dict[str, Any]:
    treasurer = holder(v, "treasurer")
    names = {a.id: a.name for a in v.alive_agents()}
    return {"treasurer": treasurer.name if treasurer else None, "salary": v.salary, "payroll": v.payroll,
            "staff": len(servants(v)), "freedom_base": v.freedom_base,
            "agencies": [{"key": k, "title": AGENCIES[v.key][k][0], "head": names.get(aid)}
                         for k, aid in v.agencies.items()]}
