"""More judgement for the brains: persistent goals, owners' own ad budgets, and a plan that can overrule."""

from __future__ import annotations

import json
import random
import re

from app.economy import marketing
from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.llm_agents import PersonaBrains
from app.models import Agent, Village


class GoalModel:
    """Answers every id with an action, a thought, a goal and an ad budget; records prompts."""

    def __init__(self, action: str = "innovate", goal: str = "Save $500 and open my own shop", ad: float = 15) -> None:
        self.action, self.goal, self.ad, self.prompts = action, goal, ad, []

    def factory(self, provider: str, model: str):
        def chat(messages):
            self.prompts.append(messages)
            ids = re.findall(r'"id": (\d+)', messages[1]["content"])
            return json.dumps({i: {"action": self.action, "thought": "my call", "goal": self.goal,
                                   "ad_spend": self.ad} for i in ids})
        return chat


def test_agents_keep_a_self_written_goal_and_see_it_the_next_day() -> None:
    model = GoalModel()
    sim = Simulation(seed=4, decision_model=PersonaBrains(client_factory=model.factory))
    sim.run(2)
    agent = sim.villages[CAPITALIST].alive_agents()[0]
    assert agent.goal == model.goal and agent.to_dict()["goal"] == model.goal
    assert '"goal": "Save $500' in model.prompts[-1][1]["content"] and "goal" in model.prompts[-1][0]["content"]


def test_owners_choose_their_own_ad_budget_within_bounds() -> None:
    sim = Simulation(seed=4, decision_model=PersonaBrains(client_factory=GoalModel(ad=999).factory))
    sim.step()
    owners = [a for a in sim.villages[CAPITALIST].alive_agents() if a.role == "capitalist"]
    assert owners and all(a.ad_budget == 20 for a in owners)
    v = Village(CAPITALIST, "M", "x", None)
    owner = Agent(id=1, name="O", village=CAPITALIST, age=40, health=90, energy=90, wealth=300, skill=1,
                  role="capitalist", ad_budget=0.0)
    v.agents = [owner, *(Agent(id=i, name=f"C{i}", village=CAPITALIST, age=30, health=90, energy=90, wealth=80,
                               skill=1) for i in range(2, 6))]
    assert marketing(3, v, command=False, rng=random.Random(1)) == ([], 0.0)  # chose not to advertise


def test_an_unfree_plan_overrules_brains_but_a_free_market_never_does() -> None:
    model = GoalModel(action="innovate")
    sim = Simulation(seed=5, decision_model=PersonaBrains(client_factory=model.factory))
    sim.set_freedom(SOCIALIST, 0.05)
    events = sim.run(3)
    overruled = [e for e in events if e.data.get("overruled")]
    assert overruled and all(e.village == SOCIALIST for e in overruled)
    assert all("plan overruled" in e.data["thought"] for e in overruled)
