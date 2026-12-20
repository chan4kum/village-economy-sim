"""Agent / Village / DayEvent invariants."""

from __future__ import annotations

from app.models import AGENT_HISTORY_LIMIT, Agent, DayEvent, Village
from app.policy import SocialistPolicy


def make_agent(i: int = 1, wealth: float = 50.0, alive: bool = True) -> Agent:
    return Agent(id=i, name=f"A{i}", village="socialist", age=30, health=80, energy=70,
                 wealth=wealth, skill=1.0, alive=alive)


def test_history_is_bounded_and_keeps_latest() -> None:
    agent = make_agent()
    for day in range(AGENT_HISTORY_LIMIT + 10):
        agent.remember(DayEvent(day, "WORK", "socialist", f"day {day}", agent.id, agent.name, 1.234))
    assert len(agent.history) == AGENT_HISTORY_LIMIT
    assert agent.history[-1]["day"] == AGENT_HISTORY_LIMIT + 9
    assert agent.history[-1]["amount"] == 1.23


def test_to_dict_exposes_last_five_events() -> None:
    agent = make_agent()
    for day in range(8):
        agent.remember(DayEvent(day, "REST", "socialist", "rested", agent.id, agent.name))
    d = agent.to_dict()
    assert [h["day"] for h in d["history"]] == [3, 4, 5, 6, 7]
    assert {"id", "name", "age", "health", "wealth", "skill", "village", "last_action", "alive"} <= d.keys()


def test_village_alive_agents_and_total_wealth() -> None:
    village = Village("socialist", "Redwood Commons", "Socialist", SocialistPolicy(0.7))
    village.agents = [make_agent(1, 10), make_agent(2, 20), make_agent(3, 99, alive=False)]
    alive = village.alive_agents()
    assert [a.id for a in alive] == [1, 2]
    assert sum(a.wealth for a in alive) == 30
    assert village.tax_rate == 0.7


def test_day_event_to_dict_rounds_amount() -> None:
    d = DayEvent(3, "TAX", "capitalist", "paid", 1, "A1", 2.34567).to_dict()
    assert d["amount"] == 2.35 and d["type"] == "TAX" and d["day"] == 3
    assert DayEvent(3, "SHOCK", "all", "storm").to_dict()["amount"] is None


def test_new_agent_fields_and_roles() -> None:
    from app.models import ACTIONS, ROLES, CentralPlan, Leader

    a = make_agent()
    d = a.to_dict()
    assert {"debt", "loyalty", "role", "housed", "power", "employer_id"} <= d.keys()
    assert a.role in ROLES and set(ROLES) == {"worker", "capitalist", "cadre", "landlord"}
    assert set(ACTIONS) == {"work_hard", "innovate", "rest", "black_market", "strike", "lobby",
                            "defect_or_migrate"}
    assert Leader(1, "A", "Mayor", 3, "pro_labor").to_dict()["platform"] == "pro_labor"
    assert CentralPlan(10, 0.5, 1.0, 1, 5).to_dict()["quota"] == 10
