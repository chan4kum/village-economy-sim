"""Balanced scorecard: which policy did better overall?

Six equal-weight categories, each won by one village (1 point) or tied within
``TIE_TOLERANCE`` (half a point each). The village with more points wins; the
verdict is *final* once the simulation reaches ``verdict_day``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

SIDES = ("socialist", "capitalist")
TIE_TOLERANCE = 0.01  # relative difference treated as a tie


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    higher_is_better: bool
    unit: str


CATEGORIES: tuple[Category, ...] = (
    Category("prosperity", "Wealth per person (incl. treasury)", True, "$"),
    Category("earnings", "Avg daily earnings per person", True, "$"),
    Category("survival", "Survival rate", True, "%"),
    Category("growth", "Population vs start", True, "x"),
    Category("equality", "Equality (lower Gini)", False, ""),
    Category("health", "Average health", True, ""),
)


def _values(m: dict[str, Any], side: str, history: list[dict], initial_population: int) -> dict[str, float]:
    pop = m.get("population", 0)
    earned = [h[side].get("earnings_per_capita", 0.0) for h in history if side in h]
    return {
        "prosperity": (m.get("total_wealth", 0.0) + m.get("treasury", 0.0)) / pop if pop else 0.0,
        "earnings": sum(earned) / len(earned) if earned else 0.0,
        "survival": m.get("survival_rate", 0.0) * 100,
        "growth": pop / initial_population if initial_population else 0.0,
        "equality": m.get("gini", 0.0) if pop else 1.0,  # an empty village can't be "equal"
        "health": m.get("avg_health", 0.0) if pop else 0.0,
    }


def _winner(soc: float, cap: float, higher_is_better: bool) -> str:
    if abs(soc - cap) <= TIE_TOLERANCE * max(abs(soc), abs(cap), 1e-9):
        return "tie"
    better: Callable[[float, float], bool] = (lambda a, b: a > b) if higher_is_better else (lambda a, b: a < b)
    return "socialist" if better(soc, cap) else "capitalist"


def scorecard(metrics: dict[str, dict[str, Any]], history: list[dict], initial_population: int,
              day: int, verdict_day: int, names: dict[str, str] | None = None) -> dict[str, Any]:
    """Score both villages across :data:`CATEGORIES`.

    Args:
        metrics: Latest per-village metrics keyed by ``"socialist"`` / ``"capitalist"``.
        history: Daily history rows, each holding per-village metrics.
        initial_population: Starting population of each village.
        day: Current simulation day.
        verdict_day: Day on which the verdict becomes final.
    """
    vals = {s: _values(metrics.get(s, {}), s, history, initial_population) for s in SIDES}
    points = {s: 0.0 for s in SIDES}
    rows = []
    for c in CATEGORIES:
        w = _winner(vals["socialist"][c.key], vals["capitalist"][c.key], c.higher_is_better)
        if w == "tie":
            points["socialist"] += 0.5
            points["capitalist"] += 0.5
        else:
            points[w] += 1
        rows.append({"key": c.key, "label": c.label, "unit": c.unit, "higher_is_better": c.higher_is_better,
                     "socialist": round(vals["socialist"][c.key], 3),
                     "capitalist": round(vals["capitalist"][c.key], 3), "winner": w})
    if points["socialist"] == points["capitalist"]:
        winner = "tie"
    else:
        winner = max(SIDES, key=points.__getitem__)
    names = names or {"socialist": "Socialist Redwood Commons", "capitalist": "Capitalist Ironport Exchange"}
    score = f"{points['socialist']:g}–{points['capitalist']:g}"
    if winner == "tie":
        summary = f"Day {day}: dead heat, {score} across {len(CATEGORIES)} categories."
    else:
        won = [r["label"] for r in rows if r["winner"] == winner]
        summary = f"Day {day}: {names[winner]} leads {score} (wins {', '.join(won)})."
    if day >= verdict_day:
        summary = "FINAL VERDICT — " + summary
    return {"day": day, "verdict_day": verdict_day, "final": day >= verdict_day, "categories": rows,
            "points": points, "winner": winner, "summary": summary}
