"""The deep state: unelected, permanent power that shapes policy without votes.

Factions follow how the term is used for each system. Market village: career civil
service, intelligence agencies, the military-industrial complex, banks and the
corporate lobby. Planned village: the party secretariat, state security (secret
police) and the nomenklatura. Organised crime feeds both. The dominant faction
decides what the deep state does when it is strong; whistleblowers can expose it.
"""

from __future__ import annotations

import random

from .models import DayEvent, Village

ACT_THRESHOLD = 0.6


def bust_chance(security: float, deep_state: float) -> float:
    """Daily chance police break a racket: competent security helps, deep-state protection hurts."""
    return (0.05 + 0.12 * security) * (1.0 - 0.8 * deep_state)


OVERSIGHT = 0.04


def factions(v: Village, command: bool, security: float) -> dict[str, float]:
    """Daily growth pressure from each faction (their relative weights say who is in charge)."""
    alive = v.alive_agents()
    crime = 0.005 * v.land_mafia + (0.005 if v.racket else 0.0)
    if command:
        cadres = sum(a.role == "cadre" for a in alive) / max(1, len(alive))
        offices = sum(1 for a in alive if a.office)
        return {"party secretariat": 0.03 * cadres, "state security": 0.008 * security + 0.004 * v.surveillance,
                "nomenklatura": 0.0006 * offices, "organised crime": crime}
    return {"civil service": 0.004, "intelligence agencies": 0.005 * security,
            "military-industrial complex": 0.006 * min(1.0, v.military_fund / 200),
            "banks": 0.003 * min(1.0, v.bank_capital / 500),
            "corporate lobby": (0.004 if v.monopoly_id is not None else 0.0) + 0.002 * min(1.0, v.lobby_pressure / 150),
            "organised crime": crime}


def deep_state_step(day: int, v: Village, command: bool, security: float, rng: random.Random) -> list[DayEvent]:
    """Grow or shrink the deep state, then let its dominant faction act."""
    pull = factions(v, command, security)
    v.deep_factions = {k: round(x, 4) for k, x in pull.items()}
    decay = 0.02 * v.deep_state + (0.006 if v.stability > 80 else 0.0)  # turnover, oversight
    if not command:
        decay += OVERSIGHT * v.freedom * v.trust  # a free press, courts and audits expose it
    v.deep_state = max(0.0, min(1.0, v.deep_state + sum(pull.values()) - decay))
    boss = max(pull, key=pull.get)
    data = {"power": round(v.deep_state, 2), "faction": boss}
    if v.deep_state > ACT_THRESHOLD and rng.random() < 0.15:
        current = getattr(v.policy, "tax_rate", None)
        if boss in ("state security", "organised crime") or (command and boss == "nomenklatura"):
            cut = 0.1 * max(0.0, v.treasury)
            v.treasury -= cut
            return [DayEvent(day, "DEEP_STATE", v.key, f"{boss.capitalize()} diverted ${cut:.0f} to a black budget",
                             amount=cut, data={**data, "kind": "black_budget"})]
        if boss == "military-industrial complex":
            deal = 0.1 * max(0.0, v.treasury)
            v.treasury -= deal
            v.military_fund += deal
            return [DayEvent(day, "DEEP_STATE", v.key, f"Defence contractors won a ${deal:.0f} arms deal nobody voted for",
                             amount=deal, data={**data, "kind": "arms_deal"})]
        if boss == "intelligence agencies":
            v.stability = max(0.0, v.stability - 6)
            return [DayEvent(day, "DEEP_STATE", v.key, "Intelligence leaks embarrassed the elected leadership",
                             data={**data, "kind": "leak"})]
        if v.tax_target is not None and current is not None and abs(v.tax_target - current) > 0.005:
            v.tax_target = current
            who = "The party secretariat overruled" if command else f"The {boss} quietly blocked"
            return [DayEvent(day, "DEEP_STATE", v.key, f"{who} the announced tax change",
                             data={**data, "kind": "veto"})]
    if v.deep_state > 0.3 and rng.random() < 0.01:
        v.deep_state *= 0.5
        return [DayEvent(day, "DEEP_STATE", v.key, f"A whistleblower exposed the {boss}; the deep state's grip weakens",
                         data={**data, "kind": "exposed"})]
    return []
