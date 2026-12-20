"""Mindsets, armies and wars between the two villages.

Every agent carries four outlooks (0-1): nationalism (stays home, rallies to the
flag, joins the army), conservatism (avoids risky innovation), imperialism (wants
expansion) and competitiveness (works harder when the rival village is ahead).
Village ambition = imperialism and nationalism; it funds an army and, under high
border tension, can tip into war. Wars kill soldiers, drain treasuries, embargo
trade and end in a peace with tribute. Trait biases are stylised, not survey data.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from collections import Counter
from statistics import mean
from typing import Any

from .models import Agent, DayEvent, Village
from .resources import plunder

TRAITS: tuple[str, ...] = ("nationalism", "conservatism", "imperialism", "competitiveness")

#: Persona tilt per trait (added to a uniform 0.1-0.6 draw).
TRAIT_BIAS: dict[str, dict[str, float]] = {
    "entrepreneur": {"competitiveness": 0.35, "conservatism": -0.1},
    "scientist": {"conservatism": -0.15, "nationalism": -0.1},
    "official": {"nationalism": 0.3, "imperialism": 0.15},
    "merchant": {"competitiveness": 0.2},
    "free_rider": {"nationalism": -0.15, "competitiveness": -0.2},
    "factory_worker": {"nationalism": 0.1},
    "farmer": {"conservatism": 0.25},
    "doctor": {"imperialism": -0.15},
    "retiree": {"conservatism": 0.35, "competitiveness": -0.2},
    "businessman": {"competitiveness": 0.3, "imperialism": 0.1},
    "prime_minister": {"nationalism": 0.2, "imperialism": 0.15},
    "home_minister": {"nationalism": 0.3, "conservatism": 0.15},
    "foreign_minister": {"imperialism": 0.1, "nationalism": 0.1},
    "economics_minister": {"competitiveness": 0.15},
    "central_banker": {"conservatism": 0.2},
}

SOLDIER_PAY, DRILL_ENERGY = 4.0, 3.0
MIN_ARMY = 5  # standing army floor; ambition and war raise it
TRUCE_DAYS, OCCUPATION_DAYS = 12, 30
WAR_TENSION, MAX_WAR_DAYS, WAR_AMBITION, INCIDENT_BUMP = 0.4, 15, 0.38, 0.45


def _clamp(x: float) -> float:
    return round(max(0.0, min(1.0, x)), 3)


def assign_mindset(agent: Agent, rng: random.Random, command: bool) -> None:
    """Draw the four outlooks; the planned village's propaganda adds nationalism."""
    bias = TRAIT_BIAS.get(agent.persona, {})
    for t in TRAITS:
        setattr(agent, t, _clamp(rng.uniform(0.1, 0.6) + bias.get(t, 0.0) + (0.1 if command and t == "nationalism" else 0.0)))


def inherit_mindset(child: Agent, parents: list[Agent], rng: random.Random) -> None:
    """Children take their parents' average outlook with some drift."""
    for t in TRAITS:
        setattr(child, t, _clamp(mean(getattr(p, t) for p in parents) + rng.uniform(-0.1, 0.1)))


def trait_mean(v: Village, trait: str) -> float:
    alive = v.alive_agents()
    return round(mean(getattr(a, trait) for a in alive), 3) if alive else 0.0


def ambition(v: Village) -> float:
    """Appetite for expansion: imperialism weighted with nationalism, plus any irredentist claim."""
    return round(0.6 * trait_mean(v, "imperialism") + 0.4 * trait_mean(v, "nationalism") + 0.05 * v.claim, 3)


def strength(v: Village) -> float:
    """Military strength: soldiers (skill, morale) times equipment."""
    troops = sum(1 + 0.3 * a.skill + 0.5 * a.nationalism for a in v.alive_agents() if a.soldier)
    return round(troops * (1 + v.military_fund ** 0.5 / 10) * (1 + v.tech), 2)


def recruit(day: int, v: Village, at_war: bool = False, threat: float = 1.0) -> list[DayEvent]:
    """Size the army to the village's ambition and the threat it sees, pay soldiers and fund equipment.

    ``threat`` is the rival's strength over this village's, as its intelligence estimates it: a
    village that sees itself outgunned arms (up to twice the army, more arms spending) - an arms race.
    """
    alive = v.alive_agents()
    amb = ambition(v)
    fear = min(2.0, max(1.0, threat))
    target = max(MIN_ARMY, round(len(alive) * (0.04 + 0.12 * amb) * (1.5 if at_war else 1.0) * fear))
    eligible = sorted((a for a in alive if 18 <= a.age <= 45 and not a.office), key=lambda a: -a.nationalism)
    for i, a in enumerate(eligible):
        a.soldier = i < target
    soldiers = [a for a in alive if a.soldier]
    for a in soldiers:
        pay = min(SOLDIER_PAY, max(0.0, v.treasury))
        v.treasury -= pay
        a.wealth += pay
        a.energy = max(0.0, a.energy - DRILL_ENERGY)
        if pay < SOLDIER_PAY:
            a.loyalty = max(0.0, a.loyalty - 0.02)
    arms = max(0.0, v.treasury) * (0.02 + 0.08 * amb + 0.04 * (fear - 1.0))
    v.treasury -= arms
    v.military_fund += arms
    if day % 5:
        return []
    return [DayEvent(day, "ARMY", v.key, f"Army of {len(soldiers)} drilled; ${arms:.0f} spent on arms (ambition {amb:.0%})",
                     amount=arms, data={"kind": "drill", "soldiers": len(soldiers), "strength": strength(v)})]


@dataclass
class WarRoom:
    """War between the two villages: declaration, daily battles, peace."""

    active: bool = False
    attacker: str | None = None
    defender: str | None = None
    started: int = 0
    wars: int = 0
    start_strength: dict[str, float] = field(default_factory=dict)
    losses: dict[str, int] = field(default_factory=dict)
    last_result: str | None = None
    last_peace: int = -999
    occupier: str | None = None
    occupied: str | None = None
    occupation_until: int = 0

    def run(self, day: int, villages: dict[str, Village], tension: float, rng: random.Random,
            motive: dict[str, float] | None = None, perceived: dict[str, float] | None = None,
            goals: dict[str, str] | None = None) -> tuple[list[DayEvent], list[tuple[str, Agent]]]:
        """One day of geopolitics; returns events and soldiers killed (village key, agent).

        ``motive`` adds to a side's ambition (the ruler's hunger, lost land, resource desperation);
        ``perceived`` is each side's intel-based estimate of its strength ratio (true ratio if absent);
        ``goals`` names what each side would fight for.
        """
        if not self.active:
            return self._maybe_declare(day, villages, tension, rng, motive or {}, perceived or {}, goals or {}), []
        return self._battle(day, villages, rng)

    def _maybe_declare(self, day: int, villages: dict[str, Village], tension: float, rng: random.Random,
                       motive: dict[str, float], perceived: dict[str, float],
                       goals: dict[str, str]) -> list[DayEvent]:
        if tension < WAR_TENSION or day - self.last_peace < TRUCE_DAYS:
            return []
        (k1, v1), (k2, v2) = villages.items()
        for (att, a), (dfn, d) in (((k1, v1), (k2, v2)), ((k2, v2), (k1, v1))):
            amb = ambition(a) + motive.get(att, 0.0)
            ratio = perceived.get(att, strength(a) / max(strength(d), 1e-9))  # what its spies tell it
            if amb > WAR_AMBITION and ratio > 1.15 and rng.random() < 0.1 + 0.5 * (amb - WAR_AMBITION):
                self.active, self.attacker, self.defender, self.started = True, att, dfn, day
                self.start_strength = {att: strength(a), dfn: strength(d)}
                self.losses = {att: 0, dfn: 0}
                for v in (a, d):  # rally round the flag
                    v.stability = min(100.0, v.stability + 5)
                    for x in v.alive_agents():
                        x.nationalism = _clamp(x.nationalism + 0.05)
                reason = goals.get(att) or ("resources" if motive.get(att, 0.0) > 0 else "ambition")
                why = {"resources": " to seize its resources", "land": " to take back its lost land",
                       "conquest": " to rule it"}.get(reason, "")
                return [DayEvent(day, "WAR", att, f"{a.name} declared war on {d.name}{why}!",
                                 data={"kind": "declare", "attacker": att, "defender": dfn, "ambition": amb,
                                       "reason": reason})]
        return []

    def _battle(self, day: int, villages: dict[str, Village],
                rng: random.Random) -> tuple[list[DayEvent], list[tuple[str, Agent]]]:
        s = {k: strength(v) for k, v in villages.items()}
        total = sum(s.values()) or 1.0
        dead: list[tuple[str, Agent]] = []
        lost: dict[str, int] = {}
        for k, v in villages.items():
            enemy = total - s[k]
            killed = [a for a in v.alive_agents() if a.soldier and rng.random() < 0.08 * enemy / total]
            dead += [(k, a) for a in killed]
            lost[k] = len(killed)
            self.losses[k] = self.losses.get(k, 0) + len(killed)
            cost = min(max(0.0, v.treasury), 5 + 2 * sum(a.soldier for a in v.alive_agents()))
            v.treasury -= cost
            v.military_fund *= 0.95
            v.stability = max(0.0, v.stability - 1 - 2 * len(killed))  # war weariness
        names = {k: v.name for k, v in villages.items()}
        events = [DayEvent(day, "WAR", self.attacker or "all",
                           "Battle at the bridge: " + ", ".join(f"{names[k]} lost {n}" for k, n in lost.items()),
                           data={"kind": "battle", "losses": lost, "strength": s})]
        after = {k: strength(v) - sum(a.soldier for _, a in dead if a.village == k) for k, v in villages.items()}
        broken = [k for k in villages if after[k] < 0.4 * max(self.start_strength.get(k, 0), 1e-9)]
        if broken or day - self.started >= MAX_WAR_DAYS:
            events.append(self._peace(day, villages, after, broken))
        return events, dead

    def _peace(self, day: int, villages: dict[str, Village], after: dict[str, float], broken: list[str]) -> DayEvent:
        ratio = {k: after[k] / max(self.start_strength.get(k, 0), 1e-9) for k in villages}
        winner = max(ratio, key=ratio.get)
        loser = next(k for k in villages if k != winner)
        w, lo = villages[winner], villages[loser]
        tribute = 0.2 * max(0.0, lo.treasury)
        lo.treasury -= tribute
        w.treasury += tribute
        seized = plunder(w, lo)
        for x in w.alive_agents():
            x.imperialism = _clamp(x.imperialism + 0.03)
        for x in lo.alive_agents():
            x.nationalism = _clamp(x.nationalism + 0.05)  # revanchism
        occupied = loser in broken  # a broken army means occupation and a loyal government
        annexed = min(lo.territory - 1, 2 if occupied else 1)
        lo.territory -= annexed
        w.territory += annexed
        lo.claim += annexed
        w.claim = max(0, w.claim - annexed)  # recovering lost land settles the claim
        if occupied:
            win_tax = getattr(w.policy, "tax_rate", lo.tax_target or 0.0)
            lo.tax_target = round(max(lo.tax_band[0], min(lo.tax_band[1], win_tax)), 4)
            lo.stability = max(0.0, lo.stability - 10)
            self.occupier, self.occupied, self.occupation_until = winner, loser, day + OCCUPATION_DAYS
        self.active, self.wars, self.last_peace = False, self.wars + 1, day
        self.last_result = f"{w.name} won; {lo.name} paid ${tribute:.0f}" + (" and was occupied" if occupied else "")
        what = f"{w.name} occupies {lo.name} and installs a loyal government" if occupied else f"{w.name} won the war"
        return DayEvent(day, "WAR", winner, f"Peace: {what}; {lo.name} pays ${tribute:.0f} tribute, cedes {annexed} parcels"
                        f" and loses {seized:.0f} units of resources",
                        amount=tribute, data={"kind": "peace", "winner": winner, "loser": loser, "occupation": occupied,
                                              "annexed": annexed, "seized": round(seized, 1),
                                              "losses": dict(self.losses), "tribute": tribute})

    def describe(self) -> dict[str, Any]:
        return {"active": self.active, "attacker": self.attacker, "defender": self.defender, "started": self.started,
                "wars": self.wars, "losses": dict(self.losses), "last_result": self.last_result,
                "occupier": self.occupier, "occupied": self.occupied, "occupation_until": self.occupation_until}


def border_incident(day: int, villages: dict[str, Village], rng: random.Random) -> tuple[DayEvent | None, float]:
    """Nationalist clashes at the bridge: the hotter the mood, the likelier; returns (event, tension bump)."""
    hot = max(villages.values(), key=lambda v: trait_mean(v, "nationalism"))
    if rng.random() >= 0.04 * trait_mean(hot, "nationalism"):
        return None, 0.0
    return DayEvent(day, "WAR", hot.key, f"Border incident: {hot.name} nationalists clashed with guards at the bridge",
                    data={"kind": "incident", "nationalism": trait_mean(hot, "nationalism")}), INCIDENT_BUMP


LAND_YIELD, ETHNIC_TURN, CIVIC_TURN = 0.5, 0.6, 0.45


def territory_step(day: int, v: Village, rng: random.Random) -> list[DayEvent]:
    """Land yields resources; nationalism turns civic or ethnic; ethnic nations squeeze minorities."""
    v.treasury += LAND_YIELD * v.territory
    alive = v.alive_agents()
    if not alive:
        return []
    events: list[DayEvent] = []
    mood = trait_mean(v, "nationalism")
    turn = "ethnic" if mood > ETHNIC_TURN else "civic" if mood < CIVIC_TURN else v.nation_type
    if turn != v.nation_type:
        v.nation_type = turn
        what = ("belonging now hinges on faith and ancestry" if turn == "ethnic"
                else "belonging is citizenship again, whatever one's background")
        events.append(DayEvent(day, "MINORITY", v.key, f"{v.name} turned to {turn} nationalism: {what}",
                               data={"kind": "shift", "nation_type": turn}))
    if v.nation_type != "ethnic":
        return events
    majority = Counter(a.religion for a in alive).most_common(1)[0][0]
    minorities = [a for a in alive if a.religion != majority or a.last_migration_day > -999]
    for a in minorities:
        a.loyalty = max(0.0, a.loyalty - 0.01)
    if (minorities and len(minorities) / len(alive) >= 0.2 and mean(a.loyalty for a in minorities) < 0.4
            and rng.random() < 0.05):
        v.stability = max(0.0, v.stability - 4)
        v.insurgency = min(1.0, v.insurgency + 0.05)
        events.append(DayEvent(day, "MINORITY", v.key,
                               f"{len(minorities)} minority residents of {v.name} demanded autonomy",
                               data={"kind": "autonomy", "minorities": len(minorities), "majority": majority}))
    return events


def nation_metrics(v: Village) -> dict[str, Any]:
    """Average outlooks plus army size and strength."""
    return {**{t: trait_mean(v, t) for t in TRAITS}, "ambition": ambition(v),
            "soldiers": sum(a.soldier for a in v.alive_agents()), "army_strength": strength(v),
            "military_fund": round(v.military_fund, 1), "territory": v.territory, "claim": v.claim,
            "nation_type": v.nation_type}
