"""Faith life: six major faiths, houses of worship and rackets.

Faith shares are stylised (every faith present, more unbelievers under state
atheism), not demographic data. Coercive conversion and land grabbing are crimes
that *any* group can commit: the richest house of worship attracts the racket,
whichever faith it is. The planned village runs a state atheism campaign instead.
"""

from __future__ import annotations

import random
from collections import Counter
from typing import Any

from .deep_state import bust_chance
from .models import Agent, DayEvent, Village

FAITHS: dict[str, dict[str, Any]] = {
    "hinduism": {"label": "Hindu", "house": "Temple", "icon": "🛕"},
    "islam": {"label": "Muslim", "house": "Mosque", "icon": "🕌"},
    "christianity": {"label": "Christian", "house": "Church", "icon": "⛪"},
    "buddhism": {"label": "Buddhist", "house": "Vihara", "icon": "☸️"},
    "sikhism": {"label": "Sikh", "house": "Gurdwara", "icon": "🪯"},
    "judaism": {"label": "Jewish", "house": "Synagogue", "icon": "🕍"},
    "none": {"label": "Non-religious", "house": None, "icon": "·"},
}
NONE = "none"
MAJOR_FAITHS: tuple[str, ...] = tuple(k for k in FAITHS if k != NONE)

TITHE_SHARE, MAX_TITHE, WORSHIP_HEAL = 0.02, 2.0, 2.0
POOR, CHARITY_GIFT, CHARITY_MIN_FUNDS = 10.0, 6.0, 20.0
RACKET_FUNDS, RACKET_START, INDUCEMENT, COERCE_SUCCESS = 60.0, 0.15, 8.0, 0.5
CLOSE_EVERY = 10
LAND_GROWTH, GRAB_CHANCE, GRAB_VALUE = 0.01, 0.3, 20.0


def house(faith: str) -> str:
    """Name of a faith's house of worship (e.g. ``"Gurdwara"``)."""
    return FAITHS[faith]["house"] or "home"


def assign_faiths(agents: list[Agent], command: bool, rng: random.Random, deck: tuple[str, ...] = (),
                  devotion: tuple[float, float] = (0.2, 0.9), folk: float = 0.0) -> None:
    """Deal faiths from a shuffled deck so every faith is present; state atheism adds unbelievers.

    A preset may pass its own ``deck`` (e.g. Hindu-majority India, mostly unaffiliated China), a
    ``devotion`` range, and a ``folk`` share of unaffiliated people who keep folk rites. Under state
    atheism, Party members (cadres and office holders) may not practise a religion.
    """
    deck = list(deck) or list(MAJOR_FAITHS) + [NONE] * (3 if command else 1)
    hand: list[str] = []
    for a in agents:
        if not hand:
            hand = deck[:]
            rng.shuffle(hand)
        a.religion = hand.pop()
        if command and (a.role == "cadre" or a.office):
            a.religion = NONE
        if a.religion == NONE:
            a.devotion = round(rng.uniform(0.05, 0.2), 3) if rng.random() < folk else 0.0
        else:
            a.devotion = round(rng.uniform(*devotion), 3)


def worship(day: int, v: Village, command: bool, rng: random.Random) -> list[DayEvent]:
    """Devout agents attend their house, tithe and gain health; under surveillance it costs loyalty."""
    attendance: Counter[str] = Counter()
    for a in v.alive_agents():
        if rng.random() >= a.devotion:
            continue
        folk = a.religion == NONE  # incense at a temple, ancestor rites: custom, not membership
        target = "buddhism" if folk else a.religion
        tithe = min(MAX_TITHE, a.wealth * TITHE_SHARE) * (0.5 if folk else 1.0)
        a.wealth -= tithe
        v.houses[target] = v.houses.get(target, 0.0) + tithe
        a.health = min(100.0, a.health + WORSHIP_HEAL)
        attendance["folk" if folk else a.religion] += 1
        if command and not folk and rng.random() < 0.2 * v.surveillance:
            a.loyalty = max(0.0, a.loyalty - 0.05)  # informants report the worshipper
    if not attendance:
        return []
    detail = ", ".join(f"{n} folk at the temple" if f == "folk" else f"{n} at the {house(f)}"
                       for f, n in attendance.most_common())
    return [DayEvent(day, "WORSHIP", v.key, f"{sum(attendance.values())} worshipped: {detail}",
                     data={"attendance": dict(attendance), "funds": {f: round(x, 1) for f, x in v.houses.items()}})]


def charity(day: int, v: Village) -> list[DayEvent]:
    """Each funded house helps its poorest member."""
    events = []
    for faith, funds in list(v.houses.items()):
        poor = [a for a in v.alive_agents() if a.religion == faith and a.wealth < POOR]
        if funds < CHARITY_MIN_FUNDS or not poor:
            continue
        a = min(poor, key=lambda x: x.wealth)
        gift = min(CHARITY_GIFT, funds)
        v.houses[faith] -= gift
        a.wealth += gift
        events.append(DayEvent(day, "CHARITY", v.key, f"The {house(faith)} gave {a.name} ${gift:.0f}", a.id, a.name,
                               gift, {"faith": faith}))
    return events


def _convert(day: int, v: Village, a: Agent, faith: str, kind: str, message: str, **data: Any) -> DayEvent:
    old, a.religion = a.religion, faith
    a.devotion = 0.0 if faith == NONE else 0.3
    return DayEvent(day, "CONVERSION", v.key, message, a.id, a.name, None,
                    {"kind": kind, "from": old, "to": faith, **data})


def conversions(day: int, v: Village, command: bool, security: float, rng: random.Random) -> list[DayEvent]:
    """Voluntary drift, a coercive conversion racket (market) or state atheism (planned)."""
    events: list[DayEvent] = []
    alive = v.alive_agents()
    if command:
        v.racket = None
        for a in alive:
            if a.religion != NONE and rng.random() < 0.02 + 0.04 * security:
                a.devotion -= 0.1
                if a.devotion <= 0:
                    events.append(_convert(day, v, a, NONE, "state",
                                           f"{a.name} renounced {FAITHS[a.religion]['label']} faith under the state atheism drive"))
            elif a.religion == NONE and a.loyalty < 0.3 and rng.random() < 0.01:
                f = rng.choice(MAJOR_FAITHS)
                events.append(_convert(day, v, a, f, "underground", f"{a.name} secretly joined an underground {house(f)}"))
        funded = [f for f, x in v.houses.items() if x > 0]
        if day % CLOSE_EVERY == 0 and funded:
            f = max(funded, key=lambda k: v.houses[k])
            seized, v.houses[f] = v.houses[f], 0.0
            v.treasury += seized
            events.append(DayEvent(day, "WORSHIP", v.key, f"The state closed the {house(f)} and seized ${seized:.0f}",
                                   amount=seized, data={"kind": "closure", "faith": f}))
        return events

    for a in alive:
        if rng.random() < 0.005:
            if a.religion != NONE and a.devotion < 0.3:
                events.append(_convert(day, v, a, NONE, "voluntary", f"{a.name} drifted away from {FAITHS[a.religion]['label']} faith"))
            elif a.religion == NONE:
                f = rng.choice(MAJOR_FAITHS)
                events.append(_convert(day, v, a, f, "voluntary", f"{a.name} freely joined the {house(f)}"))

    if v.racket is None:
        richest = max(v.houses, key=v.houses.get, default=None)
        if richest and v.houses[richest] >= RACKET_FUNDS and rng.random() < RACKET_START:
            v.racket = richest
            events.append(DayEvent(day, "CONVERSION", v.key,
                                   f"A conversion racket formed around the rich {house(richest)}",
                                   data={"kind": "racket", "racket": richest}))
        return events

    r = v.racket
    if rng.random() < bust_chance(security, v.deep_state):
        fine = v.houses.get(r, 0.0) * 0.5
        v.houses[r] = v.houses.get(r, 0.0) - fine
        v.treasury += fine
        v.racket = None
        events.append(DayEvent(day, "MAFIA_BUST", v.key, f"Police broke the conversion racket at the {house(r)} (fined ${fine:.0f})",
                               amount=fine, data={"kind": "conversion", "racket": r}))
        return events
    targets = sorted((a for a in alive if a.religion != r and a.wealth < 15), key=lambda a: a.wealth)[:2]
    for a in targets:
        if v.houses.get(r, 0.0) >= INDUCEMENT and rng.random() < 0.6:
            v.houses[r] -= INDUCEMENT
            a.wealth += INDUCEMENT
            how = "inducement"
        else:
            a.health = max(0.0, a.health - 5)
            how = "threat"
        if rng.random() < COERCE_SUCCESS:
            verb = f"paid ${INDUCEMENT:.0f}" if how == "inducement" else "threatened"
            events.append(_convert(day, v, a, r, "coerced", f"The {house(r)} racket {verb} {a.name} into converting",
                                   racket=r, by=how))
    return events


def land_grab(day: int, v: Village, command: bool, security: float, rng: random.Random) -> list[DayEvent]:
    """A land mafia (shielded by the deep state) seizes homes or a house of worship's land."""
    events: list[DayEvent] = []
    v.land_mafia = min(1.0, v.land_mafia + LAND_GROWTH * (1 + 2 * v.deep_state))
    alive = v.alive_agents()
    if v.land_mafia < 0.2 or not alive:
        return events
    if rng.random() < GRAB_CHANCE * v.land_mafia:
        cadres = [a for a in alive if a.role == "cadre"]
        boss = max(cadres if command and cadres else alive, key=lambda a: a.wealth)
        funded = [f for f, x in v.houses.items() if x > 1]
        victims = [a for a in alive if a is not boss and a.housed and a.wealth < 30
                   and a.role not in ("landlord", "cadre")]
        if funded and rng.random() < 0.2:
            f = max(funded, key=lambda k: v.houses[k])
            take = v.houses[f] * 0.4
            v.houses[f] -= take
            boss.wealth += take
            events.append(DayEvent(day, "LAND_GRAB", v.key, f"Land mafia under {boss.name} grabbed the {house(f)}'s land (${take:.0f})",
                                   boss.id, boss.name, take, {"target": "house_of_worship", "faith": f, "boss": boss.id}))
        elif victims:
            a = min(victims, key=lambda x: x.wealth)
            a.housed = False
            boss.wealth += GRAB_VALUE
            events.append(DayEvent(day, "LAND_GRAB", v.key, f"Land mafia under {boss.name} seized {a.name}'s home",
                                   a.id, a.name, GRAB_VALUE, {"target": "home", "boss": boss.id, "boss_name": boss.name}))
    if rng.random() < bust_chance(security, v.deep_state):
        v.land_mafia = 0.0
        events.append(DayEvent(day, "MAFIA_BUST", v.key, "Police smashed the land-grabbing mafia", data={"kind": "land"}))
    return events


def faith_day(day: int, v: Village, command: bool, security: float, rng: random.Random) -> list[DayEvent]:
    """Run one day of faith life and rackets for ``v``."""
    return (worship(day, v, command, rng) + charity(day, v) + conversions(day, v, command, security, rng)
            + land_grab(day, v, command, security, rng))


def faith_metrics(v: Village) -> dict[str, Any]:
    """Faith mix, house funds and crime/deep-state levels for the scoreboard."""
    counts = Counter(a.religion for a in v.alive_agents())
    return {"faiths": {f: counts.get(f, 0) for f in FAITHS},
            "folk": sum(1 for a in v.alive_agents() if a.religion == NONE and a.devotion > 0),
            "house_funds": round(sum(v.houses.values()), 1), "racket": v.racket,
            "land_mafia": round(v.land_mafia, 3), "deep_state": round(v.deep_state, 3),
            "deep_faction": max(v.deep_factions, key=v.deep_factions.get) if v.deep_factions else None}
