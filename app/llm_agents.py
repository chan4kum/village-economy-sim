"""Per-persona LLM "brains": each persona group is decided by its own model.

Once per village per decision day, every persona group (e.g. all farmers in
Redwood) is described to its mapped model in a single call, which answers with an
action per agent. The same persona→model map is used in both villages, so the
comparison stays fair. Any failure, unparseable reply or ineligible action falls
back to the rule-based :class:`~app.actions.IncentiveDecisionModel` for that agent.

Opt-in only (``VILLAGE_BRAINS``); tests inject a fake ``client_factory`` and never
reach the network.
"""

from __future__ import annotations

import json
import os
import random
import re
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any, Callable

from .actions import EconomyContext, IncentiveDecisionModel, score_actions
from .llm_mayor import PROVIDERS, LLMMayor
from .models import ACTIONS, REST, WORK, Agent
from .personas import PERSONAS, get_persona

if TYPE_CHECKING:
    from .models import Village

ChatFn = Callable[[list[dict[str, str]]], str]
ClientFactory = Callable[[str, str], ChatFn]

#: Persona → (provider, model). Risk-takers and planners get the strongest model.
DEFAULT_BRAIN_MAP: dict[str, tuple[str, str]] = {
    "entrepreneur": ("deepseek", "deepseek-v4-pro"),
    "scientist": ("deepseek", "deepseek-v4-pro"),
    "official": ("groq", "openai/gpt-oss-120b"),
    "merchant": ("groq", "openai/gpt-oss-120b"),
    "free_rider": ("groq", "openai/gpt-oss-120b"),
    "factory_worker": ("deepseek", "deepseek-flash"),
    "farmer": ("deepseek", "deepseek-flash"),
    "doctor": ("deepseek", "deepseek-flash"),
    "retiree": ("deepseek", "deepseek-flash"),
    "businessman": ("deepseek", "deepseek-v4-pro"),
    "prime_minister": ("deepseek", "deepseek-v4-pro"),
    "home_minister": ("groq", "openai/gpt-oss-120b"),
    "foreign_minister": ("groq", "openai/gpt-oss-120b"),
    "economics_minister": ("deepseek", "deepseek-v4-pro"),
    "central_banker": ("deepseek", "deepseek-v4-pro"),
    "treasurer": ("deepseek", "deepseek-flash"),
    # Financial-institution heads: cheap model, one short call per institution per budget.
    "budget_officer": ("deepseek", "deepseek-flash"),
    "tax_commissioner": ("deepseek", "deepseek-flash"),
    "bank_lobbyist": ("deepseek", "deepseek-flash"),
    "rating_analyst": ("deepseek", "deepseek-flash"),
    "state_planner": ("deepseek", "deepseek-flash"),
    "price_controller": ("deepseek", "deepseek-flash"),
    "party_ideologue": ("deepseek", "deepseek-flash"),
}

_OFF = {"", "0", "off", "none", "false", "no"}
#: Longest thought kept per agent (characters).
MAX_THOUGHT = 140
MAX_GOAL = 80
MAX_AD = 20.0
#: Personal events each agent remembers in its prompt.
MEMORY_EVENTS = 3


def parse_brain_map(spec: str) -> dict[str, tuple[str, str]]:
    """Override :data:`DEFAULT_BRAIN_MAP` with ``"persona=provider:model; ..."``."""
    mapping = dict(DEFAULT_BRAIN_MAP)
    for part in filter(None, (p.strip() for p in spec.split(";"))):
        persona, _, target = part.partition("=")
        provider, _, model = target.strip().partition(":")
        persona, provider, model = persona.strip(), provider.strip(), model.strip()
        if persona not in PERSONAS:
            raise ValueError(f"unknown persona {persona!r}; choose from {sorted(PERSONAS)}")
        if provider not in PROVIDERS or not model:
            raise ValueError(f"bad brain {part!r}; use persona=provider:model with provider in {sorted(PROVIDERS)}")
        mapping[persona] = (provider, model)
    return mapping


def _http_factory(provider: str, model: str) -> ChatFn:
    return LLMMayor(provider, model=model)._http_chat


class PersonaBrains:
    """Decision model where each persona group's actions come from its own LLM."""

    def __init__(self, brain_map: dict[str, tuple[str, str]] | None = None, every: int = 1,
                 client_factory: ClientFactory | None = None, fallback: IncentiveDecisionModel | None = None,
                 max_workers: int = 9) -> None:
        if every < 1:
            raise ValueError("every must be >= 1")
        self.brain_map = brain_map or dict(DEFAULT_BRAIN_MAP)
        self.every = every
        self.fallback = fallback or IncentiveDecisionModel()
        self.max_workers = max_workers
        self._factory = client_factory or _http_factory
        self._clients: dict[tuple[str, str], ChatFn] = {}
        self._decisions: dict[int, tuple[str, str, str]] = {}  # agent id -> (action, thought, brain)
        self.overruled: set[int] = set()  # today's choices the plan overrode
        #: The agent's own reason behind each LLM-made action today.
        self.thoughts: dict[int, str] = {}
        #: Brain ("provider:model") behind each agent's last LLM-made action.
        self.brains_used: dict[int, str] = {}
        self.stats = {"calls": 0, "errors": 0, "fallbacks": 0, "decided": 0}
        self.last_error: str | None = None

    def _client(self, brain: tuple[str, str]) -> ChatFn:
        if brain not in self._clients:
            self._clients[brain] = self._factory(*brain)
        return self._clients[brain]

    @staticmethod
    def build_messages(persona_key: str, village: Village, ctx: EconomyContext,
                       agents: list[Agent]) -> list[dict[str, str]]:
        p = get_persona(persona_key)
        system = (
            f"You voice several villagers who share a temperament. Each is an independent, self-aware person "
            f"with their own memory, goals, family and judgement: the temperament is where they start, not a "
            f"script. They notice how their past choices paid off, may change their minds, disagree with each "
            f"other, and question whether their village's system serves them.\n"
            f"persona={p.key} ({p.label}): {p.description}\n"
            f"Village: {village.name} ({village.ideology}). Tax {ctx.tax_rate:.0%}; "
            f"safety net {'yes' if ctx.safety_net else 'no'} (expected stipend ${ctx.expected_stipend:.0f}); "
            f"the other village taxes {ctx.other_tax_rate:.0%}. Living cost ${ctx.living_cost * ctx.cost_multiplier:.0f}/day; "
            f"base wage ${ctx.base_income * ctx.income_multiplier:.0f} x skill.\n"
            f"Situation: {'AT WAR' if village.at_war else 'no war'}; "
            f"{village.nation_type} nationalism; militancy {village.insurgency:.0%}"
            f"{f' ({village.cell} cell)' if village.cell else ''}; deep state {village.deep_state:.0%}; "
            f"territory {village.territory} parcels{f', claiming {village.claim} lost to the rival' if village.claim else ''}; "
            f"profit share of output {village.theory.get('surplus_value', 0):.0%}; "
            f"plan shortages without prices {village.theory.get('calculation_gap', 0):.0%}; "
            f"freedom to move, speak and own {village.freedom:.0%} (low freedom punishes non-conformists).\n"
            "Each person has a faith (religion, devotion) and outlooks from 0 to 1: nationalism (stays home, "
            "serves), conservatism (avoids risk), imperialism (wants expansion), competitiveness (pushes harder "
            "when the rival village is ahead), and left_right politics (-1 left: equality, welfare; +1 right: markets, "
            "tradition, order), critical_thinking (checks sources, resists herd pressure) and resilience (keeps "
            "identity and support when approval disappears). Savings net of debt are a person's runway: "
            "the longer it is, the freer they are to refuse a bad deal. Soldiers are serving in the army; a secret mole spies for the rival.\n"
            f"Actions: work_hard (steady pay), innovate (risky, can raise skill), rest (recover energy/health), "
            f"black_market, strike, lobby (only if listed in allowed), defect_or_migrate (cross the border).\n"
            f"In a free society nobody overrules a person's choice; where freedom is below half, the plan may "
            f"overrule anything but work_hard.\n"
            "Each row shows the person's recent experiences, last_income and last_thought (their own words yesterday).\n"
            'Reply with ONLY a JSON object mapping each id to {"action": <one allowed action>, '
            '"thought": <their private first-person reason, at most 15 words>, '
            '"goal": <their own longer-term goal, at most 12 words; keep it unless they change their mind>, '
            f'"ad_spend": <owners (role capitalist) only: dollars 0-{MAX_AD:.0f} on ads today, or 0>}}.'
        )
        rows = [json.dumps({"id": a.id, "name": a.name, "age": round(a.age), "health": round(a.health),
                            "energy": round(a.energy), "wealth": round(a.wealth), "skill": round(a.skill, 2),
                            "role": a.role, "office": a.office, "loyalty": round(a.loyalty, 2),
                            "housed": a.housed, "debt": round(a.debt), "last_action": a.last_action,
                            "last_income": round(a.last_income, 1), "last_thought": a.thought, "goal": a.goal,
                            "married": a.spouse_id is not None, "hunger_to_rule": round(a.power_hunger, 2),
                            "recent": [h["message"] for h in a.history[-MEMORY_EVENTS:]],
                            "religion": a.religion, "devotion": round(a.devotion, 2),
                            "nationalism": round(a.nationalism, 2), "conservatism": round(a.conservatism, 2),
                            "imperialism": round(a.imperialism, 2), "competitiveness": round(a.competitiveness, 2),
                            "left_right": round(a.left_right, 2), "critical_thinking": round(a.epistemic, 2),
                            "resilience": round(a.resilience, 2), "soldier": a.soldier, **({"secret_mole_for": a.mole_for} if a.mole_for else {}),
                            "allowed": sorted(score_actions(a, ctx))}) for a in agents]
        return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(rows)}]

    def _ask(self, persona_key: str, village: Village, ctx: EconomyContext,
             agents: list[Agent]) -> tuple[str, dict[int, tuple[str, str]] | None, str | None]:
        brain = self.brain_map.get(persona_key, DEFAULT_BRAIN_MAP[persona_key])
        label = f"{brain[0]}:{brain[1]}"
        try:
            reply = self._client(brain)(self.build_messages(persona_key, village, ctx, agents))
        except Exception as exc:  # network, HTTP, missing key: fall back to rules
            return label, None, f"{label}: {type(exc).__name__}: {exc}"
        match = re.search(r"\{.*\}", reply or "", re.DOTALL)
        try:
            raw = json.loads(match.group(0)) if match else {}
        except json.JSONDecodeError:
            raw = {}
        by_id, choices = {a.id: a for a in agents}, {}
        for k, v in raw.items():
            action, thought = (v.get("action"), v.get("thought", "")) if isinstance(v, dict) else (v, "")
            if not (str(k).isdigit() and int(k) in by_id and action in ACTIONS):
                continue
            choices[int(k)] = (action, str(thought or "").strip()[:MAX_THOUGHT])
            if isinstance(v, dict):  # the person's own plans: a goal, and for owners an ad budget
                agent = by_id[int(k)]
                if isinstance(v.get("goal"), str) and v["goal"].strip():
                    agent.goal = v["goal"].strip()[:MAX_GOAL]
                if agent.role == "capitalist" and isinstance(v.get("ad_spend"), (int, float)):
                    agent.ad_budget = max(0.0, min(MAX_AD, float(v["ad_spend"])))
        return label, choices, None

    def plan(self, village: Village, ctx: EconomyContext) -> None:
        """Ask each persona group's model for today's actions (one call per group)."""
        if (ctx.day - 1) % self.every:
            return
        groups: dict[str, list[Agent]] = {}
        for a in village.alive_agents():
            groups.setdefault(a.persona, []).append(a)
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {k: pool.submit(self._ask, k, village, ctx, members) for k, members in groups.items()}
        for key, fut in futures.items():
            label, actions, error = fut.result()
            self.stats["calls"] += 1
            if error:
                self.stats["errors"] += 1
                self.last_error = error
            for a in groups[key]:
                if actions and a.id in actions:
                    self._decisions[a.id] = (*actions[a.id], label)

    def choose(self, agent: Agent, ctx: EconomyContext, rng: random.Random) -> str:
        """Use the model's action when it is valid today, otherwise the rule-based fallback."""
        decided = self._decisions.pop(agent.id, None)
        self.brains_used.pop(agent.id, None)
        self.thoughts.pop(agent.id, None)
        self.overruled.discard(agent.id)
        if decided:
            action, thought, label = decided
            if agent.energy < 15:
                action = REST
            allowed = score_actions(agent, ctx)
            if action not in (WORK, REST) and WORK in allowed and rng.random() < max(0.0, 0.5 - ctx.freedom) * 1.2:
                thought = f"The plan overruled me ({action}): {thought}"[:MAX_THOUGHT]  # unfree: the state decides
                action = WORK
                self.overruled.add(agent.id)
                self.stats["overruled"] = self.stats.get("overruled", 0) + 1
            if action in allowed:
                self.stats["decided"] += 1
                self.brains_used[agent.id] = label
                if thought:
                    self.thoughts[agent.id] = thought
                return action
        if (ctx.day - 1) % self.every == 0:
            self.stats["fallbacks"] += 1
        return self.fallback.choose(agent, ctx, rng)

    def advise_tax(self, village: Village, seat: Any, facts: dict[str, Any]) -> tuple[float, str] | None:
        """Speak for a financial institution at the budget: its head's model proposes a tax rate."""
        persona = seat.persona or "central_banker"
        brain = self.brain_map.get(persona, DEFAULT_BRAIN_MAP.get(persona, DEFAULT_BRAIN_MAP["central_banker"]))
        messages = [
            {"role": "system", "content": (
                f"You head the {seat.title} in {village.name} ({village.ideology} system). "
                f"{PERSONAS[persona].description} Advise the government on the tax rate for next week, "
                "from your institution's point of view and interests. Reply only with JSON: "
                '{"tax": number between band[0] and band[1], "reason": "<= 15 words"}')},
            {"role": "user", "content": f"Facts: {json.dumps(facts)}"},
        ]
        self.stats["calls"] += 1
        try:
            reply = self._client(brain)(messages)
            raw = json.loads(re.search(r"\{.*\}", reply or "", re.DOTALL).group(0))
            return float(raw["tax"]), str(raw.get("reason", "")).strip()[:MAX_THOUGHT]
        except Exception as exc:  # bad reply or network: the institution falls back to its rule
            self.stats["errors"] += 1
            self.last_error = f"{seat.title}: {type(exc).__name__}"
            return None

    def describe(self) -> dict[str, Any]:
        return {"every": self.every, "map": {k: f"{p}:{m}" for k, (p, m) in self.brain_map.items()},
                "stats": dict(self.stats), "last_error": self.last_error}


def brains_from_env() -> PersonaBrains | None:
    """Build brains from ``VILLAGE_BRAINS`` (``on`` or a map override) and ``VILLAGE_BRAINS_EVERY``.

    Raises:
        ValueError: If a mapped provider's API key is missing.
    """
    spec = os.environ.get("VILLAGE_BRAINS", "").strip()
    if spec.lower() in _OFF:
        return None
    brain_map = DEFAULT_BRAIN_MAP if spec.lower() in {"on", "1", "true", "yes"} else parse_brain_map(spec)
    missing = sorted({PROVIDERS[p]["key_env"] for p, _ in brain_map.values()
                      if not os.environ.get(PROVIDERS[p]["key_env"])})
    if missing:
        raise ValueError(f"VILLAGE_BRAINS needs {', '.join(missing)} (set it in .env)")
    return PersonaBrains(dict(brain_map), every=int(os.environ.get("VILLAGE_BRAINS_EVERY", "1")))
