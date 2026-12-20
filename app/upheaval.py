"""Upheaval: militancy, counter-terrorism, revolution, reform/collapse and expansion.

Militancy is tied to grievance, not to any faith: a cell takes the identity its
recruits feel most strongly (their own faith, the nation, or revolution). Foreign
sponsors (the rival's deep state under high tension), crime and online
radicalisation feed it; cohesion (education, trade, stability) buffers it.
Intelligence-led raids shrink cells; heavy-handed crackdowns breed more grievance.

Revolution follows the 20th-century pattern: unequal, war-weary market villages can
rise up and redistribute land; stagnant planned villages reform (as Vietnam and
China did) or collapse. Expansion: the market bank lends to a planned village in
crisis on condition of reform (Bretton Woods style), capitalists pool money in
joint-stock ventures, and an occupier extracts from the occupied village.
"""

from __future__ import annotations

import random
from statistics import mean

from .metrics import gini
from .models import Agent, DayEvent, Village
from .religion import FAITHS, NONE

ATTACK_CHANCE, CELL_THRESHOLD = 0.12, 0.25
AID_LOAN, AID_COOLDOWN = 100.0, 20


def grievance(v: Village) -> float:
    """0-1: homelessness, poverty, disloyalty, inequality and shortages."""
    alive = v.alive_agents()
    if not alive:
        return 0.0
    n = len(alive)
    homeless = sum(not a.housed for a in alive) / n
    poor = sum(a.wealth < 10 for a in alive) / n
    disloyal = sum(a.loyalty < 0.3 for a in alive) / n
    unequal = max(0.0, gini([a.wealth for a in alive]) - 0.3)
    return round(min(1.0, 0.3 * homeless + 0.25 * poor + 0.2 * disloyal + 0.3 * unequal + 0.3 * v.shortage_index), 3)


def cohesion(v: Village, tension: float) -> float:
    """0-1 buffer: education, trade interdependence (low tension) and stable institutions."""
    alive = v.alive_agents()
    schooling = min(1.0, mean(a.skill for a in alive) / 2) if alive else 0.0
    return round(0.3 * schooling + 0.3 * (1 - tension) + 0.4 * v.stability / 100, 3)


def _aggrieved(v: Village) -> list[Agent]:
    return [a for a in v.alive_agents() if not a.housed or a.wealth < 15 or a.loyalty < 0.3]


def cell_ideology(v: Village) -> str:
    """The identity the aggrieved feel most strongly: a faith, the nation, or revolution."""
    weight: dict[str, float] = {}
    for a in _aggrieved(v) or v.alive_agents():
        if a.religion != NONE:
            key = f"{FAITHS[a.religion]['label']} extremist"
            weight[key] = weight.get(key, 0.0) + a.devotion
        weight["ultra-nationalist"] = weight.get("ultra-nationalist", 0.0) + a.nationalism
        weight["revolutionary"] = weight.get("revolutionary", 0.0) + 0.5 * (1 - a.loyalty)
    return max(weight, key=weight.get)


def militancy_step(day: int, v: Village, rival: Village, tension: float, security: float, command: bool,
                   rng: random.Random) -> tuple[list[DayEvent], list[Agent]]:
    """Grow or shrink the insurgency, then maybe an attack and a police response.

    Returns events and the people killed (the engine records the deaths).
    """
    sponsor = rival.deep_state * tension  # proxy backing from across the border
    online = rng.uniform(0.0, 0.01)
    pressure = 0.03 * grievance(v) + 0.02 * sponsor + 0.005 * v.land_mafia + online
    v.insurgency = max(0.0, min(1.0, v.insurgency + pressure - 0.02 * cohesion(v, tension)))
    events: list[DayEvent] = []
    victims: list[Agent] = []
    if v.insurgency < CELL_THRESHOLD:
        v.cell = None
        return events, victims
    if v.cell is None:
        v.cell = cell_ideology(v)
        events.append(DayEvent(day, "MILITANCY", v.key, f"A {v.cell} cell formed among the aggrieved",
                               data={"kind": "cell", "ideology": v.cell, "sponsored": sponsor > 0.3}))
    alive = v.alive_agents()
    if alive and rng.random() < ATTACK_CHANCE * v.insurgency:
        victims = rng.sample(alive, min(len(alive), rng.choice((1, 1, 2))))
        v.stability = max(0.0, v.stability - 10)
        for a in alive:
            a.nationalism = min(1.0, a.nationalism + 0.03)  # attacks harden the public mood
        events.append(DayEvent(day, "MILITANCY", v.key,
                               f"{v.cell.capitalize()} attack killed {', '.join(a.name for a in victims)}",
                               data={"kind": "attack", "ideology": v.cell, "victims": [a.id for a in victims]}))
    heavy = command or v.deep_state > 0.7
    if rng.random() < 0.05 + 0.15 * security:
        if heavy:
            for a in _aggrieved(v):
                a.loyalty = max(0.0, a.loyalty - 0.05)
            v.insurgency = min(1.0, v.insurgency * 0.8 + 0.05)  # mass arrests feed tomorrow's recruits
            events.append(DayEvent(day, "COUNTER_TERROR", v.key, "Security forces carried out mass arrests; resentment grows",
                                   data={"kind": "crackdown"}))
        else:
            v.insurgency *= 0.5
            events.append(DayEvent(day, "COUNTER_TERROR", v.key, f"An intelligence-led raid broke up the {v.cell} cell",
                                   data={"kind": "raid", "ideology": v.cell}))
    return events, victims


def revolution_step(day: int, v: Village, rival: Village, command: bool, rng: random.Random) -> list[DayEvent]:
    """Build the revolutionary (market) or reform (planned) movement; when it boils over, act."""
    alive = v.alive_agents()
    if not alive:
        return []
    weary = max(0.0, 0.4 - v.stability / 100)
    if command:
        lag = max(0.0, (rival.last_gdp - v.last_gdp) / max(rival.last_gdp, 1.0))
        disloyal = 1 - mean(a.loyalty for a in alive)
        right = max(0.0, mean(a.left_right for a in alive))  # a right-leaning public wants markets
        v.movement += 0.01 * lag + 0.01 * v.shortage_index + 0.008 * disloyal + 0.02 * weary + 0.01 * right - 0.006
    else:
        left = max(0.0, -mean(a.left_right for a in alive))  # a left-leaning public wants redistribution
        v.movement += 0.02 * grievance(v) + 0.02 * weary + 0.01 * left - 0.006
    v.movement = max(0.0, v.movement)
    if v.movement < 1.0 or rng.random() > 0.3:
        return []
    v.movement = 0.0
    if command:
        if v.stability < 30:
            v.market_reform = min(0.9, v.market_reform + 0.4)
            v.leader = None
            v.stability = 50.0
            return [DayEvent(day, "REVOLUTION", v.key, f"The regime in {v.name} collapsed; the wall comes down",
                             data={"kind": "collapse", "market_reform": v.market_reform})]
        v.market_reform = min(0.9, v.market_reform + 0.2)
        return [DayEvent(day, "REVOLUTION", v.key, f"{v.name} launched market reforms to end stagnation",
                         data={"kind": "reform", "market_reform": v.market_reform})]
    ranked = sorted(alive, key=lambda a: -a.wealth)
    top = ranked[: max(1, len(ranked) // 10)]
    seized = sum(a.wealth * 0.5 for a in top)
    for a in top:
        a.wealth *= 0.5
    share = seized / len(alive)
    for a in alive:
        a.wealth += share
        a.housed = True
    v.tax_target = round(min(v.tax_band[1], (v.tax_target or 0.0) + 0.2), 4)
    v.monopoly_id = None
    v.stability = 40.0
    return [DayEvent(day, "REVOLUTION", v.key,
                     f"Revolution in {v.name}: ${seized:.0f} of land and wealth redistributed to the people",
                     amount=seized, data={"kind": "revolution", "seized": seized})]


def expansion_step(day: int, command: Village, market: Village, tension: float, war: object,
                   rng: random.Random) -> list[DayEvent]:
    """How each system spreads without (or after) war: aid with strings, ventures, occupation extraction."""
    events: list[DayEvent] = []
    if (command.treasury < 50 and command.shortage_index > 0.1 and tension < 0.6 and market.bank_capital > AID_LOAN
            and day - command.counters.get("aid_day", -AID_COOLDOWN) >= AID_COOLDOWN):
        market.bank_capital -= AID_LOAN
        command.treasury += AID_LOAN
        command.market_reform = min(0.9, command.market_reform + 0.1)
        command.counters["aid_day"] = day
        events.append(DayEvent(day, "EXPANSION", market.key,
                               f"{market.name}'s bank lent {command.name} ${AID_LOAN:.0f} on condition of market reform",
                               amount=AID_LOAN, data={"kind": "aid_with_strings"}))
    if day % 10 == 0 and tension < 0.7:
        backers = [a for a in market.alive_agents() if a.role == "capitalist" and a.wealth > 100]
        if backers:
            stake = sum(a.wealth * 0.05 for a in backers)
            ret = rng.choice((0.6, 1.2, 1.3, 1.5))  # ventures can fail
            for a in backers:
                a.wealth += a.wealth * 0.05 * (ret - 1)
            events.append(DayEvent(day, "EXPANSION", market.key,
                                   f"A joint-stock trading venture of {len(backers)} investors returned {ret:.0%} on ${stake:.0f}",
                                   amount=stake * (ret - 1), data={"kind": "joint_stock", "return": ret}))
    occupier, occupied = getattr(war, "occupier", None), getattr(war, "occupied", None)
    if occupier and occupied and day <= getattr(war, "occupation_until", 0):
        villages = {command.key: command, market.key: market}
        taker, giver = villages[occupier], villages[occupied]
        take = 0.03 * max(0.0, giver.treasury)
        giver.treasury -= take
        taker.treasury += take
        if day % 5 == 0:
            events.append(DayEvent(day, "EXPANSION", occupier, f"{taker.name} extracted ${take:.0f} from occupied {giver.name}",
                                   amount=take, data={"kind": "extraction"}))
    return events
