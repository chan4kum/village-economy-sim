"""Why villages fight: the will to rule, border raids, intelligence and resource trade wars (stylised).

* **Will to rule** = the village's imperial ambition + its ruler's hunger for power + lost land it
  still claims + resource desperation. It drives raids and, past a threshold, war.
* **Intelligence.** A side judges the rival's strength through its moles: with good intel the
  estimate is sharp; blind, it can badly misjudge (and start a war it should not, or miss one it
  could win). Turned double agents feed lies.
* **Raids.** Short of war, a motivated side sends soldiers over the bridge to carry off part of the
  rival's resource stockpile or seize a parcel of land. Each raid kills and raises tension, so
  raids can escalate into war.
* **Resource trade war.** Once resources grow scarce and relations sour, the market side bans
  resource exports and both sides raise tariffs.
"""

from __future__ import annotations

import random
from typing import Any

from .models import Agent, DayEvent, Village
from .nation import ambition, strength
from .resources import Commons, war_motive

HUNGER_WEIGHT, CLAIM_WEIGHT, MAX_CLAIM = 0.3, 0.1, 3
RAID_WILL, RAID_CHANCE, RAID_LOOT, RAID_DEATH = 0.45, 0.06, 0.15, 0.12
RAID_TENSION = 0.1
BAN_SCARCITY, BAN_TENSION, BAN_CHANCE = 0.3, 0.3, 0.04


def _ruler(v: Village) -> Agent | None:
    if v.leader is None:
        return None
    return next((a for a in v.alive_agents() if a.id == v.leader.agent_id), None)


def motives(v: Village, rival: Village, commons: Commons) -> dict[str, float]:
    """The parts of a village's will to rule, by goal."""
    ruler = _ruler(v)
    alive = v.alive_agents()
    hunger = ruler.power_hunger if ruler else (max((a.power_hunger for a in alive), default=0.0))
    return {"conquest": ambition(v) + HUNGER_WEIGHT * hunger,
            "land": CLAIM_WEIGHT * min(v.claim, MAX_CLAIM),
            "resources": war_motive(v, rival, commons)}


def will_to_rule(v: Village, rival: Village, commons: Commons) -> float:
    return round(sum(motives(v, rival, commons).values()), 3)


def war_goal(v: Village, rival: Village, commons: Commons) -> str:
    """The goal that weighs most beyond plain conquest (resources or land), else conquest."""
    m = motives(v, rival, commons)
    extra = {k: x for k, x in m.items() if k != "conquest" and x > 0}
    return max(extra, key=extra.get) if extra else "conquest"


def intel(spy: str, target: Village) -> float:
    """0 (blind) to 1 (well informed): working moles inside the target, minus turned ones' lies."""
    moles = [a for a in target.alive_agents() if a.mole_for == spy]
    true = sum(not a.double_agent for a in moles)
    doubles = len(moles) - true
    return max(0.0, min(1.0, (true - 2 * doubles) / 3))


def perceived_ratio(own: float, rival: float, info: float, rng: random.Random) -> float:
    """Own strength over the estimated rival strength; poor intel means a noisy estimate."""
    noise = 0.05 + 0.45 * (1.0 - info)
    estimate = max(1e-6, rival) * max(0.2, rng.gauss(1.0, noise))
    return own / estimate


def raid(day: int, attacker: str, villages: dict[str, Village],
         rng: random.Random) -> tuple[list[DayEvent], list[tuple[str, Agent]]]:
    """A cross-border raid: both sides lose soldiers; the raider takes resources or a parcel."""
    a = villages[attacker]
    dk = next(k for k in villages if k != attacker)
    d = villages[dk]
    sa, sd = strength(a), strength(d)
    total = (sa + sd) or 1.0
    dead: list[tuple[str, Agent]] = []
    for key, v, enemy in ((attacker, a, sd), (dk, d, sa)):
        dead += [(key, x) for x in v.alive_agents() if x.soldier and rng.random() < RAID_DEATH * enemy / total]
    lost = {k: sum(1 for kk, _ in dead if kk == k) for k in villages}
    for v in (a, d):
        v.stability = max(0.0, v.stability - 2)
    grab_land = d.territory > 1 and (a.claim > 0 or d.reserves < 1.0 or rng.random() < 0.3)
    if grab_land:
        d.territory -= 1
        a.territory += 1
        d.claim += 1
        a.claim = max(0, a.claim - 1)
        msg = f"{a.name} raiders seized a parcel of {d.name}'s land"
        data: dict[str, Any] = {"kind": "land_grab", "parcels": 1}
    else:
        loot = RAID_LOOT * d.reserves
        d.reserves -= loot
        a.reserves += loot
        msg = f"{a.name} raiders crossed the bridge and carried off {loot:.0f} units of {d.name}'s resources"
        data = {"kind": "raid", "loot": round(loot, 1)}
    data.update(attacker=attacker, defender=dk, losses=lost)
    msg += " (" + ", ".join(f"{villages[k].name} lost {n}" for k, n in lost.items() if n) + ")" if any(lost.values()) else ""
    return [DayEvent(day, "WAR", attacker, msg, data=data)], dead


def conflict_step(day: int, villages: dict[str, Village], commons: Commons, at_war: bool, occupied: bool,
                  rng: random.Random) -> tuple[list[DayEvent], list[tuple[str, Agent]], float, dict[str, Any]]:
    """Assess each side's will and intel; maybe raid. Returns events, dead, tension bump and the assessment."""
    (k1, v1), (k2, v2) = villages.items()
    assess: dict[str, Any] = {}
    for key, v, rival, rk in ((k1, v1, v2, k2), (k2, v2, v1, k1)):
        info = intel(key, rival)
        assess[key] = {"will": will_to_rule(v, rival, commons), "goal": war_goal(v, rival, commons),
                       "intel": round(info, 2),
                       "perceived": round(perceived_ratio(strength(v), strength(rival), info, rng), 3)}
    events: list[DayEvent] = []
    dead: list[tuple[str, Agent]] = []
    bump = 0.0
    if at_war or occupied:
        return events, dead, bump, assess
    for key in (k1, k2):
        s = assess[key]
        if s["will"] < RAID_WILL or s["perceived"] < 0.9 or rng.random() >= RAID_CHANCE * s["will"]:
            continue
        evs, killed = raid(day, key, villages, rng)
        events += evs
        dead += killed
        bump += RAID_TENSION
    return events, dead, bump, assess


def resource_trade_war(day: int, desk: Any, command: Village, market: Village, commons: Commons,
                       tension: float, rng: random.Random) -> list[DayEvent]:
    """Scarcity plus bad blood: the market side bans resource exports and tariffs go up."""
    if commons.export_ban and not desk.trade_war:
        commons.export_ban = False
        return [DayEvent(day, "TRADE_WAR", market.key, f"{market.name} lifted its resource export ban",
                         data={"kind": "ban_lifted"})]
    if desk.trade_war or commons.scarcity() < BAN_SCARCITY or tension < BAN_TENSION or rng.random() >= BAN_CHANCE:
        return []
    commons.export_ban = True
    desk.tariff = max(desk.tariff, 0.25)
    desk.counter_tariff = max(desk.counter_tariff, 0.2)
    return [DayEvent(day, "TRADE_WAR", market.key,
                     f"{market.name} banned resource exports to {command.name} and raised tariffs to {desk.tariff:.0%}",
                     data={"kind": "resource_ban", "tariff": desk.tariff}),
            DayEvent(day, "TRADE_WAR", command.key,
                     f"{command.name} retaliated with {desk.counter_tariff:.0%} tariffs",
                     data={"kind": "retaliation", "tariff": desk.counter_tariff})]
