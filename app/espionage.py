"""The shadow war: moles, tech theft, propaganda, active measures, sabotage, counter-intelligence.

Each village's security service runs operations against the other while border
tension is high (broadcast propaganda never stops). Moles are disillusioned
insiders, preferably office holders. The planned side steals technology; the
market side feeds flawed designs back after a theft. Competent security catches moles.
Moles practise tradecraft: suspicion builds with every operation, watched moles go quiet,
blown ones are exfiltrated, and caught ones may be turned into double agents.
"""

from __future__ import annotations

import random

from .models import Agent, DayEvent, Village

COVERT_TENSION, SABOTAGE_WINDOW = 0.3, 10
START_SPIES = 5  # moles each side has planted in the other on day 0
CATCH_BASE, CATCH_SECURITY = 0.003, 0.012  # daily chance a mole is unmasked: trained cover is hard to crack
LIE_LOW = 0.5  # in a thaw moles stay inactive and leave half the traces
OP_SUSPICION, SUSPICION_DECAY, QUIET, FLEE = 0.1, 0.01, 0.5, 0.8  # tradecraft
TURN = 0.3            # chance (x security) a caught mole is turned into a double agent
RECRUIT = 0.05        # daily chance (x 1 + security) to recruit while below strength
SCARCE_MINES, MINE_SABOTAGE = 0.3, 0.1  # past this scarcity moles hit the rival's mines


def _moles(v: Village, spy: str) -> list[Agent]:
    return [a for a in v.alive_agents() if a.mole_for == spy]


def _propaganda(day: int, spy: Village, target: Village, spy_command: bool, tension: float) -> list[DayEvent]:
    if spy_command:
        if tension < COVERT_TENSION:
            return []
        target.stability = max(0.0, target.stability - 3)
        for a in target.alive_agents():  # divide: push opinions to the extremes
            a.nationalism = min(1.0, max(0.0, a.nationalism + (0.02 if a.nationalism >= 0.5 else -0.02)))
        return [DayEvent(day, "ESPIONAGE", target.key, f"{spy.name}'s active measures planted fake stories to divide {target.name}",
                         data={"kind": "active_measures", "spy": spy.key})]
    for a in target.alive_agents():
        if a.loyalty < 0.5:
            a.loyalty = max(0.0, a.loyalty - 0.01)
    target.movement += 0.03
    return [DayEvent(day, "ESPIONAGE", target.key, f"{spy.name}'s radio broadcasts reached {target.name}: uncensored news and music",
                     data={"kind": "propaganda", "spy": spy.key})]


def _exfiltrate(day: int, mole: Agent, target: Village, home: Village) -> DayEvent:
    """A blown mole slips back across the bridge before the arrest."""
    target.agents.remove(mole)
    for a in target.alive_agents():
        if a.spouse_id == mole.id:
            a.spouse_id = None
    mole.spouse_id = None
    mole.village, mole.mole_for, mole.office, mole.institution = home.key, None, None, None
    mole.suspicion, mole.loyalty = 0.0, 0.9
    home.agents.append(mole)
    return DayEvent(day, "ESPIONAGE", home.key, f"{mole.name}, a mole about to be arrested in {target.name}, "
                    f"was exfiltrated home to {home.name}", mole.id, mole.name,
                    data={"kind": "exfiltrated", "spy": home.key, "from": target.key})


def _operation(day: int, mole: Agent, spy: Village, target: Village, sk: str, tk: str, command: dict[str, bool],
               scarcity: float, rng: random.Random) -> DayEvent:
    """One covert operation, chosen by what the handler needs most."""
    if scarcity >= SCARCE_MINES and target.reserves > 1.0 and rng.random() < 0.4:
        lost = MINE_SABOTAGE * target.reserves
        target.reserves -= lost
        return DayEvent(day, "ESPIONAGE", tk, f"Saboteurs working for {spy.name} flooded a {target.name} mine "
                        f"({lost:.0f} units lost)", mole.id, mole.name, lost, {"kind": "mine_sabotage", "spy": sk})
    if command[sk] and not command[tk]:
        best = max((a.skill for a in target.alive_agents()), default=1.0)
        for a in sorted(spy.alive_agents(), key=lambda a: -a.skill)[:3]:
            a.skill = min(best, a.skill + 0.05)
        spy.counters["stolen_day"] = day
        return DayEvent(day, "ESPIONAGE", sk, f"Industrial spies passed {target.name}'s blueprints to {spy.name}",
                        mole.id, mole.name, data={"kind": "tech_theft", "spy": sk})
    target.military_fund *= 0.85
    return DayEvent(day, "ESPIONAGE", tk, f"A mole leaked {target.name}'s military secrets to {spy.name}",
                    mole.id, mole.name, data={"kind": "secrets", "spy": sk})


def spy_step(day: int, villages: dict[str, Village], command: dict[str, bool], security: dict[str, float],
             tension: float, rng: random.Random, scarcity: float = 0.0) -> list[DayEvent]:
    """One day of the intelligence war between the two villages.

    Every operation raises a mole's suspicion; watched moles go quiet, and badly blown ones are
    exfiltrated before arrest. Counter-intelligence catches moles more easily the more suspicious
    they look, and a competent service may turn a caught mole into a double agent who feeds lies.
    """
    events: list[DayEvent] = []
    (k1, v1), (k2, v2) = villages.items()
    for (sk, spy), (tk, target) in (((k1, v1), (k2, v2)), ((k2, v2), (k1, v1))):
        if day % 3 == 0:
            events += _propaganda(day, spy, target, command[sk], tension)
        lying_low = LIE_LOW if tension < COVERT_TENSION else 1.0
        for mole in _moles(target, sk):
            mole.suspicion = max(0.0, mole.suspicion - SUSPICION_DECAY)
            if mole.suspicion >= FLEE and not mole.double_agent:
                events.append(_exfiltrate(day, mole, target, spy))
                continue
            if rng.random() < (CATCH_BASE + CATCH_SECURITY * security[tk]) * lying_low * (0.5 + 2 * mole.suspicion):
                if not mole.double_agent and rng.random() < TURN * security[tk]:
                    mole.double_agent, mole.suspicion = True, 0.0
                    events.append(DayEvent(day, "ESPIONAGE", tk, f"Counter-intelligence turned {mole.name}: "
                                           f"{spy.name} will now get false reports", mole.id, mole.name,
                                           data={"kind": "turned", "spy": sk}))
                    continue
                mole.mole_for, mole.office, mole.loyalty, mole.double_agent = None, None, 0.0, False
                if command[tk]:
                    mole.health = max(1.0, mole.health - 30)
                events.append(DayEvent(day, "ESPIONAGE", tk, f"Counter-intelligence unmasked {mole.name} as a {spy.name} mole",
                                       mole.id, mole.name, data={"kind": "caught", "spy": sk}))
        if tension < COVERT_TENSION:
            continue
        if len(_moles(target, sk)) < START_SPIES and rng.random() < RECRUIT * (1 + security[sk]):
            pool = [a for a in target.alive_agents() if a.loyalty < 0.35 and not a.mole_for and not a.soldier]
            if pool:
                mole = max(pool, key=lambda a: (a.office is not None, -a.loyalty))
                mole.mole_for = sk
                events.append(DayEvent(day, "ESPIONAGE", tk, f"{spy.name} recruited a disillusioned insider in {target.name}",
                                       mole.id, mole.name, data={"kind": "recruit", "spy": sk, "office": mole.office}))
        for mole in _moles(target, sk):
            if mole.double_agent or mole.suspicion >= QUIET or rng.random() >= 0.2:
                continue  # turned moles only pretend; watched ones keep their heads down
            events.append(_operation(day, mole, spy, target, sk, tk, command, scarcity, rng))
            mole.suspicion = min(1.0, mole.suspicion + OP_SUSPICION * (1 + security[tk]))
        if (not command[sk] and command[tk] and day - target.counters.get("stolen_day", -99) <= SABOTAGE_WINDOW
                and rng.random() < 0.15):
            target.quality = max(0.5, target.quality - 0.1)
            loss = min(30.0, max(0.0, target.treasury))
            target.treasury -= loss
            events.append(DayEvent(day, "ESPIONAGE", tk, f"Flawed designs fed by {spy.name} blew up a {target.name} pipeline (${loss:.0f})",
                                   amount=loss, data={"kind": "sabotage", "spy": sk}))
    return events


def plant_moles(villages: dict[str, Village], n: int = START_SPIES) -> None:
    """At the start each side already runs ``n`` moles: the rival's least loyal residents (never soldiers)."""
    (k1, v1), (k2, v2) = villages.items()
    for sk, target in ((k1, v2), (k2, v1)):
        pool = sorted((a for a in target.alive_agents() if not a.soldier and not a.mole_for), key=lambda a: a.loyalty)
        for a in pool[:n]:
            a.mole_for = sk


def moles_inside(v: Village) -> int:
    """Residents secretly working for the other village."""
    return sum(1 for a in v.alive_agents() if a.mole_for)
