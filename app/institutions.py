"""Financial institutions: the bodies a government listens to before setting tax.

Each system has its own institutions, staffed by agents who take on the
institution's persona when appointed:

* Market: the central bank (a cabinet office), a Budget Office (fiscal watchdog),
  a Revenue Service (tax authority), a Bankers' Association (lobby) and a credit
  rating agency.
* Planned: the state bank (a cabinet office), a State Planning Committee, a State
  Price Committee (which also sets the hidden turnover tax) and the Party
  Secretariat for the economy.

On budget days every staffed institution proposes a tax rate with a reason. Its
voice is weighted by the institution's clout and its head's competence; the
government then blends the weighted advice with its own mandate (elections,
lobbying or the Party plan). An injected ``advisor`` (e.g. an LLM) may speak for
any institution; advice outside the tax band falls back to the institution's
rule. Doctrines and weights are stylised, not calibrated.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .cabinet import competence, holder
from .models import Agent, DayEvent, Village

BUDGET_EVERY = 7
MANDATE_WEIGHT = 0.5  # the government's own mandate vs the institutions' advice
STEP = 0.03           # largest change any one institution proposes per budget


@dataclass(frozen=True)
class Seat:
    """An institution. ``office`` = a cabinet office that heads it; else ``persona`` staffs it."""

    key: str
    title: str
    clout: float
    persona: str | None = None
    office: str | None = None
    recruit_from: tuple[str, ...] = ()


SEATS: dict[str, tuple[Seat, ...]] = {
    "capitalist": (
        Seat("central_bank", "Reserve Bank", 1.2, office="central_bank"),
        Seat("budget_office", "Budget Office", 1.0, "budget_officer", recruit_from=("official", "scientist")),
        Seat("revenue", "Revenue Service", 0.8, "tax_commissioner", recruit_from=("official", "merchant")),
        Seat("bankers", "Bankers' Association", 1.0, "bank_lobbyist", recruit_from=("businessman", "merchant")),
        Seat("rating", "Credit Rating Agency", 0.7, "rating_analyst", recruit_from=("scientist", "merchant")),
    ),
    "socialist": (
        Seat("central_bank", "State Bank", 0.8, office="central_bank"),
        Seat("planning", "State Planning Committee", 1.4, "state_planner", recruit_from=("official", "scientist")),
        Seat("prices", "State Price Committee", 0.9, "price_controller", recruit_from=("official", "merchant")),
        Seat("party", "Party Secretariat (Economy)", 1.2, "party_ideologue", recruit_from=("official",)),
    ),
}

Advisor = Callable[[Village, Seat, dict[str, Any]], "tuple[float, str] | None"]


def holder_of(v: Village, seat: Seat) -> Agent | None:
    """The living agent heading ``seat``."""
    if seat.office:
        return holder(v, seat.office)
    return next((a for a in v.alive_agents() if a.institution == seat.key), None)


def fill_institutions(v: Village, day: int, rng: random.Random) -> list[DayEvent]:
    """Staff vacant institutions; the appointee takes on the institution's persona."""
    events = []
    leader_id = v.leader.agent_id if v.leader else None
    for seat in SEATS.get(v.key, ()):
        if seat.office or holder_of(v, seat):
            continue
        pool = [a for a in v.alive_agents() if a.office is None and a.institution is None and a.id != leader_id]
        if not pool:
            continue
        preferred = [a for a in pool if a.persona in seat.recruit_from] or pool
        if v.key == "socialist":  # the Party appoints the reliable
            a = max(preferred, key=lambda x: (x.role == "cadre", x.loyalty + 0.2 * x.skill, -x.id))
        else:
            a = max(preferred, key=lambda x: (x.skill, -x.id))
        a.institution, a.persona = seat.key, seat.persona
        events.append(DayEvent(day, "INSTITUTION", v.key, f"{a.name} now heads the {seat.title}", a.id, a.name,
                               data={"kind": "appoint", "seat": seat.key, "title": seat.title}))
    return events


def facts(v: Village, living_cost: float) -> dict[str, Any]:
    """What institutions look at."""
    pop = max(1, len(v.alive_agents()))
    return {"tax": round(v.tax_rate, 3), "band": list(v.tax_band), "mandate": v.tax_target,
            "treasury": round(v.treasury, 1), "reserve_goal": round(5 * living_cost * pop, 1),
            "inflation": round(v.inflation, 3), "bank_capital": round(v.bank_capital, 1),
            "stability": round(v.stability, 1), "queue_hours": round(v.queue_hours, 2),
            "shortage": round(v.shortage_index, 3), "black_market_rate": round(v.bm_rate, 2),
            "sheltered": round(sum(getattr(v.policy, "last_sheltered", {}).values()), 1),
            "turnover": getattr(v.policy, "turnover", None)}


def _clip(x: float) -> float:
    return max(-1.0, min(1.0, x))


def doctrine(seat: Seat, f: dict[str, Any], planned: bool = False) -> tuple[float, str]:
    """Each institution's rule of thumb: (proposed tax, reason)."""
    t, gap = f["tax"], _clip((f["reserve_goal"] - f["treasury"]) / max(f["reserve_goal"], 1.0))
    if seat.key == "central_bank" and not planned:
        d = _clip((f["inflation"] - 0.02) / 0.03)
        return t + STEP * d, "tighten to cool inflation" if d > 0 else "room to ease; inflation is tame"
    if seat.key == "central_bank":
        d = _clip(f["black_market_rate"] - 1.2)
        return t + STEP * d, "soak up the cash overhang" if d > 0 else "money supply in balance"
    if seat.key == "budget_office":
        return t + STEP * gap, "rebuild reserves; the deficit is unsustainable" if gap > 0 else "reserves are healthy"
    if seat.key == "revenue":
        evasion = min(1.0, f["sheltered"] / max(1.0, f["treasury"] if f["treasury"] > 0 else 1.0))
        d = 0.5 * gap - evasion
        return t + STEP * _clip(d), "broaden the base, cut rates to curb avoidance" if d < 0 else "collections are short"
    if seat.key == "bankers":
        pull = min(1.0, f["bank_capital"] / 500) if f["bank_capital"] > 0 else 0.3
        return t - STEP * (0.5 + pull), "lower taxes free capital for lending"
    if seat.key == "rating":
        d = 1.0 if f["treasury"] < 0 else 0.3 * gap
        return t + STEP * d, "downgrade risk: fix the deficit" if d > 0.5 else "outlook stable"
    if seat.key == "planning":
        d = _clip(gap + f["shortage"])
        return t + STEP * d, "the plan needs more investment" if d > 0 else "plan targets funded"
    if seat.key == "prices":
        return t, "prices, not the levy, should clear the queues"
    if seat.key == "party":
        if f["stability"] < 40:
            return t - STEP, "ease the burden before unrest spreads"
        m = f["mandate"] if f["mandate"] is not None else t
        return t + max(-STEP, min(STEP, m - t)), "hold to the Party line"
    return t, "no view"


def _valid(advice: Any, band: list[float]) -> bool:
    return (isinstance(advice, tuple) and len(advice) == 2 and isinstance(advice[0], (int, float))
            and band[0] <= advice[0] <= band[1])


def convene(v: Village, day: int, living_cost: float, advisor: Advisor | None = None) -> tuple[float, list[DayEvent]]:
    """Hear every staffed institution; return the blended tax target and a council event."""
    f = facts(v, living_cost)
    lo, hi = v.tax_band
    advice, weight_sum, weighted = [], 0.0, 0.0
    for seat in SEATS.get(v.key, ()):
        head = holder_of(v, seat)
        if head is None:
            continue
        by, proposal = "rules", None
        if advisor is not None:
            try:
                proposal = advisor(v, seat, f)
            except Exception:  # an LLM failure never stops the budget
                proposal = None
            by = "llm" if _valid(proposal, [lo, hi]) else "rules"
        if by == "rules":
            proposal = doctrine(seat, f, planned=v.key == "socialist")
        tax, reason = round(max(lo, min(hi, float(proposal[0]))), 4), str(proposal[1])[:140]
        w = seat.clout * (0.5 + 0.5 * competence(head))
        weighted, weight_sum = weighted + w * tax, weight_sum + w
        advice.append({"seat": seat.key, "title": seat.title, "holder": head.name, "holder_id": head.id,
                       "tax": tax, "reason": reason, "weight": round(w, 2), "by": by})
    if v.key == "socialist" and hasattr(v.policy, "turnover"):  # the Price Committee sets the hidden tax
        if any(a["seat"] == "prices" for a in advice):
            nudge = 0.02 if v.queue_hours > 3 else -0.01 if v.queue_hours < 1 else 0.0
            v.policy.turnover = round(max(0.05, min(0.5, v.policy.turnover + nudge)), 3)
    mandate = v.tax_target if v.tax_target is not None else v.tax_rate
    advised = mandate if not weight_sum else MANDATE_WEIGHT * mandate + (1 - MANDATE_WEIGHT) * weighted / weight_sum
    advised = round(max(lo, min(hi, advised)), 4)
    for a in advice:
        head = next((x for x in v.alive_agents() if x.id == a["holder_id"]), None)
        if head:
            head.thought = f"{a['title']}: {a['tax']:.0%} — {a['reason']}"[:140]
    v.tax_advice = advice
    summary = "; ".join(f"{a['title']} {a['tax']:.0%}" for a in advice)
    turnover = f", turnover tax {v.policy.turnover:.0%}" if v.key == "socialist" and hasattr(v.policy, "turnover") else ""
    return advised, [DayEvent(day, "INSTITUTION", v.key,
                              f"Tax council: {summary} -> advised {advised:.0%} (mandate {mandate:.0%}){turnover}",
                              data={"kind": "council", "advice": advice, "advised": advised, "mandate": mandate})]


def describe(v: Village) -> list[dict[str, Any]]:
    """Seats, heads and their latest advice, for the API/UI."""
    last = {a["seat"]: a for a in v.tax_advice}
    out = []
    for seat in SEATS.get(v.key, ()):
        head = holder_of(v, seat)
        out.append({"seat": seat.key, "title": seat.title, "holder": head.name if head else None,
                    "holder_id": head.id if head else None, "advice": last.get(seat.key)})
    return out
