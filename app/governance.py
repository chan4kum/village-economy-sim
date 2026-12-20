"""Who rules each village, and how.

* :class:`CentralCommittee` (Redwood, socialist): no elections. The most powerful
  cadre becomes **General Secretary** and rules indefinitely, issuing a 5-day
  :class:`~app.models.CentralPlan`. A rival whose ``power`` exceeds the leader's by
  :data:`COUP_MARGIN` launches a **coup**; shortages and low stability weaken the
  leader and make that easier. A crisis (stability below :data:`PURGE_STABILITY` or
  :data:`SHORTAGE_PURGE_DAYS` days of shortages) forces a **party purge**.
* :class:`Electoral` (Ironport, capitalist): every :data:`ELECTION_EVERY` days all
  residents elect a **Mayor** from 2-3 candidates with distinct platforms. Lobbying
  money shifts policy toward low tax / weak labour rules and sways votes.

Both implement :class:`Governance`, so an LLM "AI Leader" can replace either
without touching ``engine.py``.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Protocol

from .models import Agent, CentralPlan, DayEvent, Leader, Village
from .family import COUP_MARGIN, coup_margin
from .personas import get_persona

PLAN_EVERY = 5
ELECTION_EVERY = 7
PLAN_LEAN_LEVY, PLAN_SHORTAGE_RELIEF = 0.06, 0.05
ELECTION_LEGITIMACY = 6.0  # stability a fresh mandate restores
PURGE_STABILITY = 25.0
SHORTAGE_PURGE_DAYS = 3
PURGE_COOLDOWN = 10  # a new leader gets this many days before the Party can purge them
LOBBY_THRESHOLD = 150.0
CADRE_SHARE = 0.2

PLATFORMS: dict[str, dict[str, float]] = {
    "pro_business": {"labor": -0.10},
    "pro_labor": {"labor": +0.15},
    "centrist": {"labor": +0.05},
}
#: The tax mandate each platform hands the Economics Minister.
PLATFORM_TAX_OFFSET = {"pro_business": -0.06, "pro_labor": 0.06, "centrist": 0.0}  # around the village's base tax
PLATFORM_LABEL = {"pro_business": "Pro-Business (low tax, deregulation)",
                  "pro_labor": "Pro-Labor (wage floor, moderate tax)",
                  "centrist": "Centrist (steady as she goes)"}


@dataclass
class GovContext:
    """What a government knows at the start of the day."""

    day: int
    living_cost: float
    output_per_worker: float


class Governance(Protocol):
    """Pluggable leadership system."""

    system: str

    def setup(self, village: Village, rng: random.Random) -> None: ...

    def govern(self, village: Village, ctx: GovContext, rng: random.Random) -> list[DayEvent]: ...

    def describe(self, village: Village, day: int) -> dict[str, Any]: ...


def _clamp(x: float, lo: float, hi: float) -> float:
    return min(hi, max(lo, x))


def current_leader(village: Village) -> Agent | None:
    """The leader if still alive and resident."""
    if village.leader is None:
        return None
    return next((a for a in village.alive_agents() if a.id == village.leader.agent_id), None)


def compute_power(agent: Agent, is_leader: bool) -> float:
    """Socialist power: loyalty, cadre rank, faction influence, crises survived, a little money."""
    return (40.0 * agent.loyalty
            + (30.0 if agent.role == "cadre" else 0.0)
            + (25.0 if is_leader else 0.0)
            + 15.0 * get_persona(agent.persona).influence
            + 3.0 * agent.crises_survived
            + 15.0 * agent.power_hunger
            + 0.05 * min(agent.wealth, 200.0))


def days_to_election(day: int) -> int:
    """Days until the next election (elections fall on days divisible by 7)."""
    return ELECTION_EVERY - day % ELECTION_EVERY


NORMAL_STABILITY, STABILITY_PULL, UNREST_CAP = 70.0, 0.05, 4.0


def update_stability(village: Village, homeless_rate: float, unrest_events: int) -> None:
    """Daily drift toward a normal level; shortages, homelessness and unrest push it down.

    Societies neither stay perfectly calm nor stay collapsed: absent new trouble, stability
    returns toward ``NORMAL_STABILITY``; one day's unrest costs at most ``UNREST_CAP``.
    """
    village.stability = _clamp(village.stability + STABILITY_PULL * (NORMAL_STABILITY - village.stability)
                               - 12.0 * village.shortage_index - 10.0 * homeless_rate
                               - min(UNREST_CAP, 1.0 * unrest_events), 0.0, 100.0)


# --------------------------------------------------------------------------- #
# Socialist: Central Committee
# --------------------------------------------------------------------------- #
class CentralCommittee:
    """Vanguard party rule: indefinite General Secretary, 5-day plans, coups and purges."""

    system = "central_committee"
    title = "General Secretary"

    def setup(self, village: Village, rng: random.Random) -> None:
        """Make the most loyal fifth of residents party cadres."""
        ranked = sorted(village.alive_agents(), key=lambda a: a.loyalty, reverse=True)
        for i, a in enumerate(ranked):
            a.role = "cadre" if i < max(1, round(len(ranked) * CADRE_SHARE)) else "worker"
            a.housed = True

    def _refresh_power(self, village: Village) -> None:
        lid = village.leader.agent_id if village.leader else None
        for a in village.alive_agents():
            a.power = compute_power(a, a.id == lid)

    def leader_power(self, village: Village) -> float:
        """The leader's power, weakened by shortages and instability."""
        leader = current_leader(village)
        if leader is None:
            return 0.0
        weakness = (1 - 0.4 * village.shortage_index) * min(1.0, 0.5 + village.stability / 140.0)
        return compute_power(leader, True) * weakness

    def _install(self, village: Village, agent: Agent, day: int) -> None:
        agent.role = "cadre"
        village.leader = Leader(agent.id, agent.name, self.title, day)

    @staticmethod
    def _depose(agent: Agent) -> None:
        agent.role, agent.loyalty = "worker", 0.1
        agent.health = max(1.0, agent.health - 10)

    def govern(self, village: Village, ctx: GovContext, rng: random.Random) -> list[DayEvent]:
        events: list[DayEvent] = []
        self._refresh_power(village)
        residents = village.alive_agents()
        if not residents:
            return events
        leader = current_leader(village)
        rivals = sorted((a for a in residents if a is not leader), key=lambda a: a.power, reverse=True)
        if leader is None:
            pool = [a for a in residents if a.role == "cadre"] or residents
            new = max(pool, key=lambda a: a.power)
            self._install(village, new, ctx.day)
            events.append(DayEvent(ctx.day, "LEADER", village.key,
                                   f"{new.name} becomes General Secretary of {village.name}",
                                   new.id, new.name, None, {"new_id": new.id, "power": round(new.power, 1)}))
        elif rivals:
            settled = village.leader is None or ctx.day - village.leader.since >= PURGE_COOLDOWN
            reason = None if not settled else (
                "shortages" if village.shortage_streak >= SHORTAGE_PURGE_DAYS
                else "instability" if village.stability < PURGE_STABILITY else None)
            rival = rivals[0]
            lp = self.leader_power(village)
            if reason or rival.power > lp * coup_margin(rival.power_hunger):
                kind = "PURGE" if reason else "COUP"
                self._depose(leader)
                self._install(village, rival, ctx.day)
                for a in residents:
                    if a.role == "cadre" and a is not rival:
                        a.crises_survived += 1
                if reason:
                    village.shortage_streak = 0
                    village.stability = min(100.0, village.stability + 15)
                    msg = f"PURGE! The Party blames {leader.name} for {reason}; {rival.name} takes Party Hall"
                else:
                    village.stability = max(0.0, village.stability - 10)
                    msg = f"COUP! {rival.name} deposed {leader.name} (power {rival.power:.0f} vs {lp:.0f})"
                village.bump(kind.lower() + "s")
                events.append(DayEvent(ctx.day, kind, village.key, msg, rival.id, rival.name, None,
                                       {"old_id": leader.id, "old_name": leader.name, "new_id": rival.id,
                                        "reason": reason or "power", "rival_power": round(rival.power, 1),
                                        "leader_power": round(lp, 1)}))
                self._refresh_power(village)
        if (ctx.day - 1) % PLAN_EVERY == 0:
            events.append(self.issue_plan(village, ctx, rng))
        return events

    def issue_plan(self, village: Village, ctx: GovContext, rng: random.Random) -> DayEvent:
        """Set the next 5-day quota (planners mis-estimate demand), fixed food price and ration."""
        pop = max(1, len(village.alive_agents()))
        quota = max(1.0, ctx.output_per_worker * rng.uniform(0.75, 1.05))
        ration = 1.0 if village.treasury / pop >= ctx.living_cost else 0.85
        # The plan's levy settles around the regime's norm: a bit higher in lean times, lower amid
        # shortages (to keep workers working); it moves a third of the way each plan, so it cannot ratchet.
        want = village.base_tax + (PLAN_LEAN_LEVY if ration < 1 else 0.0) - (PLAN_SHORTAGE_RELIEF if village.shortage_index > 0.2 else 0.0)
        base = village.tax_target if village.tax_target is not None else village.tax_rate
        village.tax_target = _clamp(base + (want - base) / 3, *village.tax_band)
        village.plan = CentralPlan(quota, 0.5, ration, ctx.day, ctx.day + PLAN_EVERY - 1)
        who = village.leader.name if village.leader else "The Committee"
        return DayEvent(ctx.day, "PLAN", village.key,
                        f"{who}'s 5-Day Plan: quota ${quota:.0f}/worker, ration {ration:.0%}, food at 50% price",
                        village.leader.agent_id if village.leader else None, who, None, village.plan.to_dict())

    def describe(self, village: Village, day: int) -> dict[str, Any]:
        leader = current_leader(village)
        rivals = sorted((a for a in village.alive_agents() if a is not leader), key=lambda a: a.power, reverse=True)
        return {"system": self.system, "title": self.title,
                "leader": village.leader.to_dict() if leader and village.leader else None,
                "leader_power": round(self.leader_power(village), 1),
                "top_rival": {"id": rivals[0].id, "name": rivals[0].name, "power": round(rivals[0].power, 1)}
                if rivals else None,
                "coup_margin": COUP_MARGIN, "plan": village.plan.to_dict() if village.plan else None,
                "next_plan_in": PLAN_EVERY - (day - 1) % PLAN_EVERY if day else 0}


# --------------------------------------------------------------------------- #
# Capitalist: elections + lobbying
# --------------------------------------------------------------------------- #
class Electoral:
    """Weekly mayoral elections; lobbying money moves policy and votes."""

    system = "electoral"
    title = "Mayor"

    def setup(self, village: Village, rng: random.Random) -> None:
        """Initial classes by wealth: top 2 landlords, next fifth capitalists, the rest workers."""
        ranked = sorted(village.alive_agents(), key=lambda a: a.wealth, reverse=True)
        n_cap = max(1, round(len(ranked) * 0.2))
        for i, a in enumerate(ranked):
            a.role = "landlord" if i < 2 else "capitalist" if i < 2 + n_cap else "worker"

    def govern(self, village: Village, ctx: GovContext, rng: random.Random) -> list[DayEvent]:
        events: list[DayEvent] = []
        if village.lobby_pressure >= LOBBY_THRESHOLD:
            tax = village.tax_target if village.tax_target is not None else village.tax_rate
            lab = village.labor_protection
            village.tax_target = max(village.tax_band[0], tax - 0.01)
            village.labor_protection = max(0.1, lab - 0.05)
            village.lobby_pressure -= LOBBY_THRESHOLD
            village.bump("lobby_wins")
            events.append(DayEvent(ctx.day, "LOBBY", village.key,
                                   f"Lobbyists win at City Hall: tax mandate {tax:.0%} -> {village.tax_target:.0%}, "
                                   f"labour protection {lab:.0%} -> {village.labor_protection:.0%}",
                                   data={"tax_before": tax, "tax_after": village.tax_target,
                                         "labor_before": lab, "labor_after": village.labor_protection}))
        if current_leader(village) is None or ctx.day % ELECTION_EVERY == 0:
            ev = self.hold_election(village, ctx, rng)
            if ev:
                events.append(ev)
        return events

    @staticmethod
    def _candidates(voters: list[Agent]) -> list[tuple[Agent, str]]:
        owners = sorted((a for a in voters if a.role in ("capitalist", "landlord")), key=lambda a: a.wealth,
                        reverse=True)
        business = owners[0] if owners else max(voters, key=lambda a: a.wealth)
        rest = [a for a in voters if a is not business]
        if not rest:
            return [(business, "pro_business")]
        workers = [a for a in rest if a.role == "worker"] or rest
        labor = max(workers, key=lambda a: a.skill * (0.5 + a.power_hunger))  # the ambitious stand
        out = [(business, "pro_business"), (labor, "pro_labor")]
        others = [a for a in rest if a is not labor]
        if len(voters) >= 6 and others:
            out.append((max(others, key=lambda a: a.skill * get_persona(a.persona).influence * (0.5 + a.power_hunger)),
                        "centrist"))
        return out

    def hold_election(self, village: Village, ctx: GovContext, rng: random.Random) -> DayEvent | None:
        """Everyone votes in their own interest; campaign money tilts the field."""
        voters = village.alive_agents()
        if not voters:
            return None
        cands = self._candidates(voters)
        platforms = [p for _, p in cands]
        swing = min(0.6, village.lobby_pressure / 600.0)
        need = village.rent + ctx.living_cost
        votes = {p: 0 for p in platforms}
        for v in voters:
            if v.role in ("capitalist", "landlord"):
                base = {"pro_business": 1.0, "centrist": 0.4, "pro_labor": 0.0}
            else:
                squeeze = min(2.0, 3.0 * need / (v.wealth + 1.0))
                base = {"pro_business": 0.3 + 0.2 * v.skill, "centrist": 0.5, "pro_labor": squeeze}
            base["pro_business"] += swing
            pick = max(platforms, key=lambda p: base[p] + rng.gauss(0.0, 0.25))
            votes[pick] += 1
        winner, platform = max(cands, key=lambda c: (votes[c[1]], c[0].wealth))
        tax, lab = village.tax_rate, village.labor_protection
        village.tax_target = _clamp(village.base_tax + PLATFORM_TAX_OFFSET[platform], *village.tax_band)
        village.labor_protection = _clamp(lab + PLATFORMS[platform]["labor"], 0.1, 0.9)
        village.leader = Leader(winner.id, winner.name, self.title, ctx.day, platform)
        village.lobby_pressure = 0.0
        village.stability = min(100.0, village.stability + ELECTION_LEGITIMACY)  # a fresh mandate
        village.bump("elections")
        return DayEvent(ctx.day, "ELECTION", village.key,
                        f"{village.name} elects {winner.name} Mayor ({PLATFORM_LABEL[platform]}) with "
                        f"{votes[platform]}/{len(voters)} votes; tax mandate {village.tax_target:.0%}",
                        winner.id, winner.name, None,
                        {"candidates": [{"id": a.id, "name": a.name, "platform": p, "votes": votes[p]} for a, p in cands],
                         "votes": votes, "turnout": len(voters), "winner_id": winner.id, "winner_platform": platform,
                         "campaign_swing": round(swing, 3), "tax_before": tax, "tax_target": village.tax_target,
                         "labor_before": lab, "labor_after": village.labor_protection})

    def describe(self, village: Village, day: int) -> dict[str, Any]:
        return {"system": self.system, "title": self.title,
                "leader": village.leader.to_dict() if current_leader(village) and village.leader else None,
                "election_in": days_to_election(day), "lobby_pressure": round(village.lobby_pressure, 1),
                "lobby_threshold": LOBBY_THRESHOLD, "labor_protection": round(village.labor_protection, 3)}
