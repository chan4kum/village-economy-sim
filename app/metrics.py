"""Per-village analytics: inequality, earnings, survival, health and free-riding."""

from __future__ import annotations

from typing import Any, Iterable

from .models import REST, Village


def gini(values: Iterable[float]) -> float:
    """Gini coefficient of non-negative values (0 = perfect equality, 1 = one holds everything)."""
    xs = sorted(max(0.0, v) for v in values)
    n = len(xs)
    total = sum(xs)
    if n == 0 or total == 0:
        return 0.0
    weighted = sum((i + 1) * x for i, x in enumerate(xs))
    return (2 * weighted) / (n * total) - (n + 1) / n


def village_metrics(village: Village, incomes: dict[int, float] | None = None,
                    actions: dict[int, str] | None = None) -> dict[str, Any]:
    """Compute the scoreboard metrics for one village.

    Args:
        village: The village to measure.
        incomes: Today's gross income per agent id (missing = 0).
        actions: Today's chosen action per agent id, used for the free-rider ratio.
    """
    incomes = incomes or {}
    actions = actions or {}
    alive = village.alive_agents()
    pop = len(alive)
    earnings = sum(incomes.values())
    wealth = sum(a.wealth for a in alive)
    n_actions = len(actions)
    resting = sum(1 for act in actions.values() if act == REST)
    return {
        "population": pop,
        "daily_earnings": round(earnings, 2),
        "earnings_per_capita": round(earnings / pop, 2) if pop else 0.0,
        "total_wealth": round(wealth, 2),
        "wealth_per_capita": round(wealth / pop, 2) if pop else 0.0,
        "treasury": round(village.treasury, 2),
        "gini": round(gini(a.wealth for a in alive), 3),
        "avg_health": round(sum(a.health for a in alive) / pop, 1) if pop else 0.0,
        "avg_skill": round(sum(a.skill for a in alive) / pop, 3) if pop else 0.0,
        "survival_rate": round(1 - village.total_deaths / village.total_ever, 3) if village.total_ever else 1.0,
        "free_rider_ratio": round(resting / n_actions, 3) if n_actions else 0.0,
        "tax_rate": round(village.tax_rate, 3),
        "births": village.total_births,
        "deaths": village.total_deaths,
        "migrants_in": village.migrants_in,
        "migrants_out": village.migrants_out,
        "wins": village.wins,
        "gdp": round(earnings, 2),
        "stability": round(village.stability, 1),
        "shortage_index": round(village.shortage_index, 3),
        "rent": round(village.rent, 2),
        "homeless_rate": round(sum(1 for a in alive if not a.housed) / pop, 3) if pop else 0.0,
        "unemployment_rate": _unemployment(alive),
        "total_debt": round(sum(a.debt for a in alive), 2),
        "wage_share": round(village.wage_share, 3),
        "labor_protection": round(village.labor_protection, 3),
        "market_price": round(village.market_price, 3),
        "bank_capital": round(village.bank_capital, 2),
        "counters": dict(village.counters),
    }


def _unemployment(alive: list) -> float:
    """Share of market workers with no employer (0 where the state employs everyone)."""
    workers = [a for a in alive if a.role == "worker" and a.village == "capitalist"]
    return round(sum(1 for a in workers if a.employer_id is None) / len(workers), 3) if workers else 0.0


def shortage_index(supplied: float, demanded: float) -> float:
    """Share of demand left unmet, in [0, 1] (0 when nothing is demanded)."""
    if demanded <= 0:
        return 0.0
    return max(0.0, 1.0 - supplied / demanded)
