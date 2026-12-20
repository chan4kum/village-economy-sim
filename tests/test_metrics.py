"""Gini edge cases, survival rate, free-rider ratio, per-capita earnings."""

from __future__ import annotations

import pytest

from app.metrics import gini, village_metrics
from app.models import Agent, Village
from app.policy import CapitalistPolicy


def test_gini_all_equal_is_zero() -> None:
    assert gini([5, 5, 5, 5]) == 0.0


def test_gini_single_holder_is_n_minus_one_over_n() -> None:
    assert gini([0, 0, 0, 100]) == pytest.approx(0.75)


def test_gini_empty_and_all_zero() -> None:
    assert gini([]) == 0.0
    assert gini([0, 0]) == 0.0


def test_gini_treats_negative_as_zero() -> None:
    assert gini([-10, 10]) == pytest.approx(0.5)


def _village(n_alive: int, ever: int, deaths: int) -> Village:
    v = Village("capitalist", "Ironport Exchange", "Capitalist", CapitalistPolicy(0.1))
    v.agents = [Agent(i, f"A{i}", "capitalist", 30, 90, 90, 10.0 * i, 1.0) for i in range(1, n_alive + 1)]
    v.total_ever, v.total_deaths = ever, deaths
    return v


def test_survival_rate() -> None:
    assert village_metrics(_village(8, ever=10, deaths=2))["survival_rate"] == 0.8
    assert village_metrics(_village(0, ever=0, deaths=0))["survival_rate"] == 1.0


def test_free_rider_ratio_and_earnings() -> None:
    v = _village(4, ever=4, deaths=0)
    m = village_metrics(v, incomes={1: 10, 2: 20, 3: 0, 4: 10},
                        actions={1: "work_hard", 2: "innovate", 3: "rest", 4: "work_hard"})
    assert m["free_rider_ratio"] == 0.25
    assert m["daily_earnings"] == 40
    assert m["earnings_per_capita"] == 10
    assert m["population"] == 4
    assert m["total_wealth"] == 100


def test_empty_village_metrics_do_not_divide_by_zero() -> None:
    m = village_metrics(_village(0, ever=3, deaths=3))
    assert m["population"] == 0 and m["avg_health"] == 0.0 and m["free_rider_ratio"] == 0.0


def test_shortage_index() -> None:
    from app.metrics import shortage_index

    assert shortage_index(supplied=100, demanded=100) == 0.0
    assert shortage_index(supplied=150, demanded=100) == 0.0
    assert shortage_index(supplied=25, demanded=100) == 0.75
    assert shortage_index(supplied=0, demanded=0) == 0.0
