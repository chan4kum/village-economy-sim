"""Health and ageing: bodies wear out, illness strikes, hard work takes a toll (stylised).

* A well-fed resident recovers toward an age ceiling (100 until 25, then lower every year), not to 100.
* Illness strikes more often with age and costs health daily until it passes or a clinic treats it.
* Hard physical work wears older bodies a little.
"""

from __future__ import annotations

import random

from .models import Agent

PRIME_AGE, WEAR, LATE_AGE, LATE_WEAR = 22.0, 0.45, 60.0, 0.9  # ceiling loss per year of age
RECOVERY = 0.15             # share of the gap to the ceiling regained per fed day
ILL_RATE = 0.0004           # daily illness chance per year of age above the prime
ILL_DAYS, ILL_HIT = (5, 15), 2.5
STRAIN_AGE, STRAIN = 50.0, 0.3


def health_ceiling(age: float) -> float:
    """The best health a body of this age can recover to."""
    loss = WEAR * max(0.0, min(age, LATE_AGE) - PRIME_AGE) + LATE_WEAR * max(0.0, age - LATE_AGE)
    return max(30.0, 100.0 - loss)


def daily_health(agent: Agent, fed: bool, worked: bool, rng: random.Random) -> bool:
    """Apply one day of recovery, wear and illness; returns True if an illness began today."""
    ceiling = health_ceiling(agent.age)
    if fed:
        agent.health += RECOVERY * (ceiling - agent.health) if agent.health < ceiling else 0.0
    agent.health = min(agent.health, ceiling)  # rest and clinics cannot make an old body young
    began = False
    if agent.illness_days == 0 and rng.random() < ILL_RATE * max(0.0, agent.age - PRIME_AGE):
        agent.illness_days, began = rng.randint(*ILL_DAYS), True
    if agent.illness_days > 0:
        agent.health -= ILL_HIT
        agent.illness_days -= 1
    if worked and agent.age > STRAIN_AGE:
        agent.health -= STRAIN
    return began
