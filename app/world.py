"""The wider world: technology eras and resources, cyber war, left-right politics,
the Global South, and the working class.

Combined innovation moves the world through eras that change the decisive resource
and multiply the military strength of the more scientific village; in the digital
era rivals can black out each other's grids. Agents sit on a left-right axis. The
non-aligned Global South is courted by both villages, pulls towards strategic
autonomy, turns against imperialists and occupiers, and trades with its friends.
The working class urbanises, wins reforms through strikes, and faces automation.
Eras, thresholds and biases are stylised, not historical calibration.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from statistics import mean
from typing import Any

from .models import Agent, DayEvent, Village
from .nation import ambition

ERAS: tuple[tuple[str, str], ...] = (("Industrial dawn", "coal & iron"), ("Mechanised", "oil & steel"),
                                     ("Space & computing", "uranium & silicon"), ("Digital", "rare earths & chips"))
ERA_AT: tuple[int, ...] = (0, 40, 120, 260)  # cumulative successful innovations
SOUTH_DEMANDS = ("debt relief", "technology transfer", "fairer trade", "climate finance", "IMF voting reform")


def assign_lean(agent: Agent, rng: random.Random) -> None:
    """Economic left (-1) to right (+1): owners and traditionalists lean right, workers and cadres left."""
    role = {"capitalist": 0.5, "landlord": 0.4, "cadre": -0.3, "worker": -0.15}.get(agent.role, 0.0)
    agent.left_right = round(max(-1.0, min(1.0, rng.uniform(-0.4, 0.4) + role + 0.6 * (agent.conservatism - 0.4))), 3)


def political_lean(v: Village) -> float:
    alive = v.alive_agents()
    return round(mean(a.left_right for a in alive), 3) if alive else 0.0


@dataclass
class World:
    """World-level state shared by both villages."""

    innovations: int = 0
    era: int = 0
    south_alignment: float = 0.0  # -1 planned bloc ... +1 market bloc
    south_demand: str = SOUTH_DEMANDS[0]
    history: list[str] = field(default_factory=list)

    def advance(self, day: int, innovations: int) -> list[DayEvent]:
        """Count breakthroughs; cross into a new era when enough accumulate."""
        self.innovations += innovations
        events = []
        while self.era + 1 < len(ERAS) and self.innovations >= ERA_AT[self.era + 1]:
            self.era += 1
            name, resource = ERAS[self.era]
            events.append(DayEvent(day, "TECH", "all", f"A new era dawns: {name} — wars now turn on {resource}",
                                   data={"kind": "era", "era": self.era, "name": name, "resource": resource}))
        return events

    def arm(self, v: Village) -> None:
        """Science multiplies military strength more in later eras."""
        alive = v.alive_agents()
        science = min(1.0, mean(a.skill for a in alive) / 2) if alive else 0.0
        v.tech = round(0.25 * self.era * science, 3)

    def cyber(self, day: int, villages: dict[str, Village], tension: float, rng: random.Random) -> list[DayEvent]:
        """Digital-era grid attacks between rivals under high tension."""
        if self.era < len(ERAS) - 1 or tension <= 0.6:
            return []
        events = []
        for key, v in villages.items():
            if rng.random() < 0.05:
                loss = min(20.0, max(0.0, v.treasury))
                v.treasury -= loss
                v.stability = max(0.0, v.stability - 5)
                events.append(DayEvent(day, "TECH", key, f"A cyberattack blacked out {v.name}'s power grid (${loss:.0f})",
                                       amount=loss, data={"kind": "cyber"}))
        return events

    def court_south(self, day: int, command: Village, market: Village, occupier: str | None,
                    rng: random.Random, command_reach: float = 1.0, market_reach: float = 1.0) -> list[DayEvent]:
        """Both blocs court the Global South; it rewards its friends with trade."""
        favoured = market if self.south_alignment > 0 else command
        favoured.treasury += 3 * abs(self.south_alignment)
        if day % 10:
            return []
        invest = market_reach * min(25.0, 0.05 * (max(0.0, market.treasury) + max(0.0, market.bank_capital)))
        aid = command_reach * min(25.0, 0.05 * max(0.0, command.treasury))  # e.g. Belt-and-Road lending
        from_bank = min(invest, max(0.0, market.bank_capital))
        market.bank_capital -= from_bank
        market.treasury -= invest - from_bank
        command.treasury -= aid
        pull = 0.01 * (invest - aid) - 0.25 * (ambition(market) - ambition(command))
        if occupier:
            pull += -0.2 if occupier == market.key else 0.2  # anti-colonial memory
        self.south_alignment = round(max(-1.0, min(1.0, 0.7 * self.south_alignment + pull)), 3)  # strategic autonomy
        self.south_demand = rng.choice(SOUTH_DEMANDS)
        side = "neutral" if abs(self.south_alignment) < 0.15 else (market.name if self.south_alignment > 0 else command.name)
        return [DayEvent(day, "GLOBAL_SOUTH", "all",
                         f"The Global South took ${invest:.0f} investment and ${aid:.0f} aid, demands {self.south_demand}; leans {side}",
                         data={"kind": "courted", "alignment": self.south_alignment, "demand": self.south_demand})]

    def describe(self) -> dict[str, Any]:
        name, resource = ERAS[self.era]
        nxt = ERA_AT[self.era + 1] if self.era + 1 < len(ERAS) else None
        return {"era": self.era, "era_name": name, "resource": resource, "innovations": self.innovations,
                "next_era_at": nxt, "south_alignment": self.south_alignment, "south_demand": self.south_demand}


def labour_step(day: int, v: Village, command: bool, era: int, strikes_won: int, rng: random.Random) -> list[DayEvent]:
    """Urbanisation, labour reforms won by strikes, and digital-era automation."""
    events: list[DayEvent] = []
    alive = v.alive_agents()
    farmers = [a for a in alive if a.persona == "farmer"]
    if day % 10 == 0 and farmers and rng.random() < (0.6 if command else 0.3):
        a = rng.choice(farmers)
        a.persona = "factory_worker"
        how = "the plan sent" if command else "factory wages pulled"
        events.append(DayEvent(day, "LABOUR", v.key, f"{how.capitalize()} {a.name} from the fields into a factory",
                               a.id, a.name, data={"kind": "urbanise"}))
    if command:
        return events
    v.counters["strikes_won"] = v.counters.get("strikes_won", 0) + strikes_won
    if v.counters["strikes_won"] >= 3:
        v.counters["strikes_won"] = 0
        v.labor_protection = round(min(0.9, v.labor_protection + 0.05), 3)
        events.append(DayEvent(day, "LABOUR", v.key, f"Unions won shorter hours and safer factories (labour protection {v.labor_protection:.0%})",
                               data={"kind": "reform", "labor_protection": v.labor_protection}))
    if era >= len(ERAS) - 1 and day % 10 == 5:
        employed = [a for a in alive if a.role == "worker" and a.employer_id is not None]
        if employed:
            a = rng.choice(employed)
            a.employer_id = None
            a.wealth = max(0.0, a.wealth - 5)
            events.append(DayEvent(day, "LABOUR", v.key, f"Automation took {a.name}'s job; gig work now",
                                   a.id, a.name, data={"kind": "automation"}))
    return events


def theory_step(v: Village, command: bool, gdp: float, profit: float, shortage: float) -> dict[str, float]:
    """Marx vs Hayek, as pressures on opinion rather than verdicts.

    Market: the profit share of output ("surplus value") pulls workers left (class consciousness).
    Planned: shortages without price signals (the "calculation problem") pull everyone right.
    """
    surplus = round(max(0.0, profit) / gdp, 3) if gdp > 0 and not command else 0.0
    gap = round(shortage, 3) if command else 0.0
    for a in v.alive_agents():
        if not command and a.role == "worker" and surplus > 0.3:
            a.left_right = max(-1.0, a.left_right - 0.03 * (surplus - 0.3) / 0.7 - 0.005)
        elif command and gap > 0.2:
            a.left_right = min(1.0, a.left_right + 0.02 * gap)
    return {"surplus_value": surplus, "calculation_gap": gap}


COLLAPSE_AT = 0.6


def fragility(v: Village, shock: bool) -> float:
    """0-1: how close a society is to fraying. Shocks, war, eroded trust, captured elites,
    inequality and low stability together (one alone rarely brings a society down)."""
    from .metrics import gini
    alive = v.alive_agents()
    parts = (1.0 if shock else 0.0, 1.0 if v.at_war else 0.0, 1 - v.trust, v.deep_state,
             gini([a.wealth for a in alive]) if alive else 0.0, 1 - v.stability / 100)
    return round(sum(parts) / len(parts), 3)


def collapse_watch(day: int, v: Village, shock: bool) -> list[DayEvent]:
    """Warn once when fragility crosses the line; the crisis itself costs stability."""
    f = fragility(v, shock)
    crisis = v.counters.get("in_crisis", 0)
    if f < COLLAPSE_AT:
        v.counters["in_crisis"] = 0
        return []
    if crisis:
        return []
    v.counters["in_crisis"] = 1
    v.stability = max(0.0, v.stability - 8)
    return [DayEvent(day, "SOCIETY", v.key,
                     f"{v.name} is fraying: shocks, captured elites and eroding trust (fragility {f:.0%})",
                     data={"kind": "collapse_warning", "fragility": f})]
