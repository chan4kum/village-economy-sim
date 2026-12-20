"""Per-persona LLM brains with injected fake models (never the network)."""

from __future__ import annotations

import json
import re

import pytest

from app.engine import CAPITALIST, SOCIALIST, Simulation
from app.llm_agents import DEFAULT_BRAIN_MAP, PersonaBrains, brains_from_env, parse_brain_map
from app.personas import PERSONA_MIX, PERSONAS


class FakeModels:
    """Records calls per (provider, model) and answers with a fixed action for every listed id."""

    def __init__(self, action: str = "innovate", fail: set[str] | None = None, reply: str | None = None) -> None:
        self.calls: list[tuple[str, str, str]] = []
        self.action, self.fail, self.reply = action, fail or set(), reply

    def factory(self, provider: str, model: str):
        def chat(messages):
            persona = re.search(r"persona=(\w+)", messages[0]["content"]).group(1)
            self.calls.append((provider, model, persona))
            if persona in self.fail:
                raise OSError("boom")
            if self.reply is not None:
                return self.reply
            ids = re.findall(r'"id": (\d+)', messages[1]["content"])
            return json.dumps({i: self.action for i in ids})
        return chat


def test_default_map_uses_multiple_models_and_covers_all_personas() -> None:
    assert set(DEFAULT_BRAIN_MAP) == set(PERSONAS)
    assert len(set(DEFAULT_BRAIN_MAP.values())) >= 3
    assert DEFAULT_BRAIN_MAP["entrepreneur"] == ("deepseek", "deepseek-v4-pro")


def test_one_call_per_persona_group_per_village_with_mapped_model() -> None:
    fake = FakeModels()
    brains = PersonaBrains(client_factory=fake.factory)
    sim = Simulation(seed=1, decision_model=brains)
    groups = sum(len({a.persona for a in v.alive_agents()}) for v in sim.villages.values())
    events = sim.step()
    assert len(fake.calls) == groups >= 2 * len(PERSONA_MIX) - 4  # institution heads form their own groups
    for provider, model, persona in fake.calls:
        assert (provider, model) == DEFAULT_BRAIN_MAP[persona]
    innov = [e for e in events if e.type == "INNOVATE"]
    assert innov and all(e.data.get("brain") for e in innov)
    assert brains.stats["calls"] == len(fake.calls) and brains.stats["fallbacks"] >= 0


def test_same_mapping_in_both_villages() -> None:
    fake = FakeModels()
    Simulation(seed=2, decision_model=PersonaBrains(client_factory=fake.factory)).step()
    by_persona: dict[str, set] = {}
    for provider, model, persona in fake.calls:
        by_persona.setdefault(persona, set()).add((provider, model))
    assert all(len(models) == 1 for models in by_persona.values())


@pytest.mark.parametrize("reply", ["not json", '{"999": "work_hard"}', '{"1": "dance"}'])
def test_bad_replies_fall_back_to_rules(reply: str) -> None:
    brains = PersonaBrains(client_factory=FakeModels(reply=reply).factory)
    sim = Simulation(seed=3, decision_model=brains)
    events = sim.step()
    assert brains.stats["fallbacks"] > 0
    assert any(e.type in ("WORK", "INNOVATE", "REST") for e in events)


def test_failed_model_only_affects_its_group() -> None:
    fake = FakeModels(action="rest", fail={"farmer"})
    brains = PersonaBrains(client_factory=fake.factory)
    sim = Simulation(seed=4, decision_model=brains)
    sim.step()
    assert brains.stats["errors"] == 2  # farmers in both villages
    assert sim.day == 1


def test_ineligible_migration_falls_back() -> None:
    brains = PersonaBrains(client_factory=FakeModels(action="migrate").factory)
    sim = Simulation(seed=5, decision_model=brains)
    for a in sim.villages[SOCIALIST].agents:
        a.last_migration_day = 0  # inside cooldown: nobody may migrate
    sim.day = 1
    events = sim.step()
    assert not [e for e in events if e.type == "MIGRATE" and e.village == SOCIALIST
                and e.data.get("phase") == "depart"]


def test_every_n_days_uses_rules_in_between() -> None:
    fake = FakeModels()
    sim = Simulation(seed=6, decision_model=PersonaBrains(client_factory=fake.factory, every=3))
    sim.step()  # day 1: models decide
    first = len(fake.calls)
    assert first > 0
    sim.run(2)  # days 2-3: rules only
    assert len(fake.calls) == first
    sim.step()  # day 4: models again
    assert len(fake.calls) > first


def test_parse_brain_map_override() -> None:
    m = parse_brain_map("farmer=groq:openai/gpt-oss-120b; scientist=deepseek:deepseek-flash")
    assert m["farmer"] == ("groq", "openai/gpt-oss-120b")
    assert m["scientist"] == ("deepseek", "deepseek-flash")
    assert m["entrepreneur"] == DEFAULT_BRAIN_MAP["entrepreneur"]
    with pytest.raises(ValueError):
        parse_brain_map("wizard=groq:x")


def test_brains_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VILLAGE_BRAINS", raising=False)
    assert brains_from_env() is None
    monkeypatch.setenv("VILLAGE_BRAINS", "on")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY"):
        brains_from_env()


class ThinkingModel:
    """Answers every id with an action plus a first-person thought; records prompts."""

    def __init__(self, action: str = "rest", thought: str = "I am tired and need my strength back") -> None:
        self.action, self.thought, self.prompts = action, thought, []

    def factory(self, provider: str, model: str):
        def chat(messages):
            self.prompts.append(messages)
            ids = re.findall(r'"id": (\d+)', messages[1]["content"])
            return json.dumps({i: {"action": self.action, "thought": self.thought} for i in ids})
        return chat


def test_agents_explain_choices_in_their_own_words() -> None:
    model = ThinkingModel()
    sim = Simulation(seed=7, decision_model=PersonaBrains(client_factory=model.factory))
    events = sim.step()
    rests = [e for e in events if e.type == "REST" and e.data.get("brain")]
    assert rests and all(e.data["thought"] == model.thought for e in rests)
    agent = sim.villages[CAPITALIST].agents[0]  # a free market never overrules the person's own choice
    assert agent.thought == model.thought and agent.to_dict()["thought"] == model.thought


def test_long_thoughts_are_trimmed() -> None:
    model = ThinkingModel(thought="x" * 500)
    sim = Simulation(seed=7, decision_model=PersonaBrains(client_factory=model.factory))
    sim.step()
    assert len(sim.villages[SOCIALIST].agents[0].thought) <= 140


def test_agents_remember_their_past_and_act_as_individuals() -> None:
    model = ThinkingModel(thought="Working for the state gets me nowhere")
    sim = Simulation(seed=8, decision_model=PersonaBrains(client_factory=model.factory))
    sim.run(2)
    system, rows = model.prompts[-1][0]["content"], model.prompts[-1][1]["content"]
    assert "independent" in system and "thought" in system
    row = json.loads(rows.splitlines()[0])
    assert row["last_thought"] == "Working for the state gets me nowhere"
    assert row["recent"] and isinstance(row["recent"], list)
    assert "last_income" in row


def test_agents_see_their_faith_mindset_and_the_world_around_them() -> None:
    model = ThinkingModel()
    sim = Simulation(seed=9, decision_model=PersonaBrains(client_factory=model.factory))
    sim.step()
    system, rows = model.prompts[0][0]["content"], model.prompts[0][1]["content"]
    row = json.loads(rows.splitlines()[0])
    for key in ("religion", "devotion", "nationalism", "conservatism", "imperialism", "competitiveness", "soldier"):
        assert key in row
    assert "war" in system and "nationalism" in system and "deep state" in system
