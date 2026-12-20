"""Information warfare: news framing, flooding the zone, soft power, censorship, outrage, deepfakes.

The market village has a free press and social media whose algorithms reward
outrage; the planned village has state media and censors. Across the border, bot
networks flood the rival's feeds with contradictory stories (trust falls), deepfakes
land on election eve, and each side exports films and music (soft power) that
censors may ban. At war, each side's coverage frames the fight and rallies its own
people. Low trust wears stability down; polarisation feeds militancy.
"""

from __future__ import annotations

import random

from .models import DayEvent, Village

ELECTION_EVE = 6  # elections every 7 days; the day before is campaign day


def _clamp(x: float) -> float:
    return round(max(0.0, min(1.0, x)), 4)


def media_step(day: int, villages: dict[str, Village], command: dict[str, bool], tension: float, at_war: bool,
               rng: random.Random) -> list[DayEvent]:
    """One day of media for both villages."""
    events: list[DayEvent] = []
    (k1, v1), (k2, v2) = villages.items()
    for (key, v), (rk, rival) in (((k1, v1), (k2, v2)), ((k2, v2), (k1, v1))):
        alive = v.alive_agents()
        gullible = 2 * (1 - sum(a.epistemic for a in alive) / len(alive)) if alive else 1.0  # 1.0 at average
        if command[key]:
            v.trust = _clamp(v.trust + 0.002)  # one voice, no rivals: trust is high but brittle
        else:
            outrage = (0.004 + 0.01 * tension + 0.01 * v.insurgency) * gullible
            v.polarisation = _clamp(v.polarisation + outrage - 0.006)  # fact-checkers and moderators push back
            v.trust = _clamp(v.trust + 0.003 - 0.004 * v.polarisation)
            if day % 5 == 0 and v.polarisation > 0.3:
                events.append(DayEvent(day, "MEDIA", key, f"Outrage went viral on {v.name}'s social feeds",
                                       data={"kind": "outrage", "polarisation": v.polarisation}))
        if tension > 0.4:  # the rival's bot networks flood the zone
            v.trust = _clamp(v.trust - 0.01 * tension * gullible)  # critical thinkers check sources
            v.polarisation = _clamp(v.polarisation + 0.005 * tension * gullible)
            if day % 4 == 0:
                events.append(DayEvent(day, "MEDIA", key, f"{rival.name}'s bot networks flooded {v.name} with contradictory stories",
                                       data={"kind": "bots", "by": rk, "trust": v.trust}))
            if not command[key] and day % 7 == ELECTION_EVE and rng.random() < 0.5 * tension:
                v.stability = max(0.0, v.stability - 5)
                v.trust = _clamp(v.trust - 0.05)
                events.append(DayEvent(day, "MEDIA", key, f"A deepfake of {v.name}'s leader went viral on election eve",
                                       data={"kind": "deepfake", "by": rk}))
        if day % 7 == 0:  # soft power: films, series and music exported to the rival
            if command[rk] and rng.random() < rival.surveillance:
                events.append(DayEvent(day, "MEDIA", rk, f"{rival.name}'s censors banned {v.name}'s hit films and games",
                                       data={"kind": "ban", "from": key}))
            else:
                for a in rival.alive_agents():
                    if a.loyalty < 0.5:
                        a.loyalty = max(0.0, a.loyalty - 0.01)
                rival.movement += 0.02 if command[rk] else 0.0
                events.append(DayEvent(day, "MEDIA", rk, f"{v.name}'s films and music won fans in {rival.name}",
                                       data={"kind": "soft_power", "from": key}))
        if at_war:
            v.stability = min(100.0, v.stability + 1)
            if day % 3 == 0:
                events.append(DayEvent(day, "MEDIA", key, f"{v.name}'s channels streamed battlefield footage: our heroes are winning",
                                       data={"kind": "war_framing"}))
        if v.trust < 0.5:
            v.stability = max(0.0, v.stability - 2 * (0.5 - v.trust))
        v.insurgency = min(1.0, v.insurgency + 0.003 * v.polarisation)
    return events
