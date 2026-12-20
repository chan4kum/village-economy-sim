"""Balanced scorecard: six equal-weight categories decide the better policy."""

from __future__ import annotations

from app.engine import SimConfig, Simulation
from app.verdict import CATEGORIES, scorecard


def metrics(**kw) -> dict:
    base = dict(population=20, total_wealth=1000.0, treasury=0.0, survival_rate=0.9, gini=0.3,
                avg_health=80.0, earnings_per_capita=10.0)
    base.update(kw)
    return base


def hist(soc_epc: float, cap_epc: float, days: int = 3) -> list[dict]:
    return [{"day": d, "socialist": {"earnings_per_capita": soc_epc},
             "capitalist": {"earnings_per_capita": cap_epc}} for d in range(1, days + 1)]


def test_six_categories() -> None:
    assert [c.key for c in CATEGORIES] == ["prosperity", "earnings", "survival", "growth", "equality", "health"]


def test_each_category_and_overall_winner() -> None:
    soc = metrics(total_wealth=800, survival_rate=0.99, gini=0.2, avg_health=95, population=24)
    cap = metrics(total_wealth=2000, survival_rate=0.85, gini=0.5, avg_health=85, population=30)
    card = scorecard({"socialist": soc, "capitalist": cap}, hist(8, 12), initial_population=24, day=100,
                     verdict_day=100)
    winners = {c["key"]: c["winner"] for c in card["categories"]}
    assert winners == {"prosperity": "capitalist", "earnings": "capitalist", "survival": "socialist",
                       "growth": "capitalist", "equality": "socialist", "health": "socialist"}
    assert card["points"] == {"socialist": 3.0, "capitalist": 3.0}
    assert card["winner"] == "tie" and card["final"] is True


def test_treasury_counts_towards_prosperity_and_lower_gini_wins() -> None:
    soc = metrics(total_wealth=500, treasury=1500)  # 2000 / 20 = 100 per person
    cap = metrics(total_wealth=1800, gini=0.6)       # 90 per person
    card = scorecard({"socialist": soc, "capitalist": cap}, hist(10, 10), 24, day=5, verdict_day=100)
    w = {c["key"]: c for c in card["categories"]}
    assert w["prosperity"]["winner"] == "socialist" and w["prosperity"]["socialist"] == 100.0
    assert w["equality"]["winner"] == "socialist"
    assert w["earnings"]["winner"] == "tie"  # within 1%
    assert card["final"] is False and card["winner"] == "socialist"


def test_empty_village_loses_per_person_categories() -> None:
    soc = metrics(population=0, total_wealth=0, avg_health=0)
    card = scorecard({"socialist": soc, "capitalist": metrics()}, hist(0, 10), 24, day=50, verdict_day=100)
    assert card["winner"] == "capitalist"


def test_engine_state_includes_scorecard() -> None:
    sim = Simulation(seed=1, config=SimConfig(verdict_day=3))
    sim.run(3)
    card = sim.state()["scorecard"]
    assert card["final"] is True and card["day"] == 3 and len(card["categories"]) == 6
    assert card["winner"] in ("socialist", "capitalist", "tie") and card["summary"]


def test_verdict_names_the_preset_countries() -> None:
    from app.engine import SimConfig, Simulation
    s = Simulation(config=SimConfig(seed=1, socialist_preset="china", capitalist_preset="india"))
    s.run(3)
    summary = s.state()["scorecard"]["summary"]
    assert "Redwood" not in summary and "Ironport" not in summary
    if "leads" in summary:
        assert "China" in summary or "India" in summary
