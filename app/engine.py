"""Daily tick engine.

:meth:`Simulation.step` runs one day and returns every action as a
:class:`~app.models.DayEvent`, in the order it happened, so the UI can animate it:

1. Governance: General Secretary, 5-day plans, coups and purges (Redwood);
   weekly elections and lobbying (Ironport). Then any AI mayor hook.
2. Agent actions: work, innovate, rest, black market, strike, lobby, defect/migrate.
3. Economy: who gets the output (state wages vs firms, wages, credit, bankruptcy),
   then taxes, stipends, bailouts and bonuses (``policy.py``).
4. Living control: rations and queues vs rent and evictions (``living.py``);
   hunger, health, ageing and death.
5. Births.
6. Border crossings: guarded checkpoint vs paid ticket.
7. Stability, shocks wearing off, metrics and the daily winner (highest GDP).

Governments, living rules, policies and decision models are all injected, so an
LLM "AI Leader" or new economic rules plug in without editing this module.
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass
from typing import Any

from .actions import DecisionModel, EconomyContext, IncentiveDecisionModel, MAX_SKILL, migration_reason, perform_action
from .cabinet import BUDGET_EVERY, budget_review, cabinet_state, competence, fill_cabinet, holder, rate_review
from .governance import CentralCommittee, Electoral, Governance, GovContext, update_stability
from .living import MarketLiving, StateLiving
from .metrics import village_metrics
from .models import BLACK_MARKET, MIGRATE, SHOCK_KINDS, Agent, DayEvent, ShockState, Village
from .presets import get_preset
from .personas import PERSONAS, RETIREMENT_AGE, child_persona, persona_breakdown, persona_deck
from .policy import (CapitalistPolicy, EconomicPolicy, Mayor, NoOpMayor, PolicyContext, SocialistPolicy,
                     apply_mayor_decision, pad_quota, repressed_inflation, update_assets, update_inflation,
                     update_reputation)
from .deep_state import deep_state_step
from .espionage import moles_inside, plant_moles, spy_step
from .globalisation import GlobalDesk
from .media import media_step
from .economy import Accounts, marketing, pollution_step, sector_output
from . import treasury
from .conflict import conflict_step, resource_trade_war
from .command_economy import assign_labour, labour_event, state_bonds
from .health import daily_health
from .family import assign_power_hunger, family_step, widow
from .resources import SHORT_HIT, WORLD_RESOURCES, Commons, consume, extract, trade_resources, war_motive
from .independence import assign_independence, conformity_tax, freedom_review, independence_metrics, pillars
from .institutions import convene, fill_institutions
from .institutions import describe as describe_institutions
from .world import World, assign_lean, collapse_watch, fragility, labour_step, political_lean, theory_step
from .upheaval import cohesion, expansion_step, grievance, militancy_step, revolution_step
from .nation import WarRoom, ambition, border_incident, territory_step, assign_mindset, inherit_mindset, nation_metrics, recruit
from .religion import MAJOR_FAITHS, assign_faiths, faith_day, faith_metrics
from .trade import TradeDesk, exchange_rate
from .verdict import scorecard

SOCIALIST = "socialist"
CAPITALIST = "capitalist"

FIRST_NAMES = [
    "Ada", "Bram", "Cleo", "Dara", "Eli", "Fen", "Gus", "Hana", "Ivo", "Jun", "Kai", "Lena", "Milo", "Nia",
    "Otto", "Pia", "Quin", "Rhea", "Sami", "Tova", "Uma", "Vik", "Wren", "Xia", "Yuri", "Zola", "Ari", "Bea",
    "Cyd", "Dov", "Esme", "Finn", "Gia", "Hugo", "Iris", "Jax", "Kira", "Leo", "Mae", "Nico", "Oona", "Pax",
    "Rio", "Sage", "Teo", "Una", "Vera", "Wes", "Yara", "Zed", "Amos", "Bly", "Cora", "Dax", "Edda", "Flo",
    "Gil", "Hal", "Ines", "Joss", "Kit", "Lux", "Mira", "Ned", "Ola", "Pim", "Rafe", "Suki", "Tam", "Ulf",
]

#: Highest tax rate the engine accepts (validated in :meth:`Simulation.set_tax` and the API).
MAX_TAX_RATE = 0.95

ACTION_EVENT_TYPE = {"work_hard": "WORK", "innovate": "INNOVATE", "rest": "REST", "black_market": "BLACK_MARKET",
                     "strike": "STRIKE", "lobby": "LOBBY", "defect_or_migrate": "MIGRATE"}
#: Starting loyalty to the system, shifted by persona (officials believe, free riders don't).
LOYALTY_BIAS = {"official": 0.25, "doctor": 0.05, "farmer": 0.05, "free_rider": -0.2, "entrepreneur": -0.1,
                "merchant": -0.1}
INHERIT_MIN = 150.0  # estates smaller than this are not worth a will
SCHOOL_FLOOR = 1.0   # equal public schooling guarantees this skill
UNREST_TYPES = {"CAPTURE", "CRACKDOWN", "BANKRUPTCY", "COUP", "PURGE"}


@dataclass
class SimConfig:
    """Tunable simulation parameters."""

    population: int = 24
    socialist_preset: str = "classic"
    capitalist_preset: str = "classic"
    base_income: float = 20.0
    living_cost: float = 10.0
    world_resources: float = WORLD_RESOURCES  # finite stock of strategic resources in the ground
    socialist_tax: float = 0.70
    capitalist_tax: float = 0.10
    age_per_day: float = 0.25
    shock_every: int = 15
    shock_duration: int = 3
    max_population: int = 60
    birth_wealth_threshold: float = 40.0
    birth_cost: float = 25.0
    birth_chance: float = 0.3
    max_migrants_per_day: int = 2
    bank_capital: float = 400.0
    history_limit: int = 400
    graveyard_limit: int = 60
    verdict_day: int = 100
    seed: int = 42


class Simulation:
    """Owns the world state and advances it one day at a time."""

    def __init__(self, seed: int | None = None, config: SimConfig | None = None,
                 mayors: dict[str, Mayor] | None = None, decision_model: DecisionModel | None = None,
                 policies: dict[str, EconomicPolicy] | None = None,
                 governments: dict[str, Governance] | None = None,
                 living: dict[str, StateLiving | MarketLiving] | None = None) -> None:
        """Create a simulation.

        Args:
            seed: Random seed; overrides ``config.seed`` when given. Same seed, same run.
            config: Parameters; defaults to :class:`SimConfig`.
            mayors: Optional per-village :class:`~app.policy.Mayor` hooks (e.g. an LLM mayor).
            decision_model: Agent decision model; defaults to :class:`IncentiveDecisionModel`.
            policies: Optional per-village economic policy overrides.
            governments: Optional per-village governance overrides (e.g. an AI leader).
            living: Optional per-village living-control overrides.
        """
        self.config = config or SimConfig()
        if seed is not None:
            self.config.seed = seed
        self.mayors: dict[str, Mayor] = mayors or {}
        self.decision_model: DecisionModel = decision_model or IncentiveDecisionModel()
        self._policy_overrides = policies
        self._gov_overrides = governments
        self._living_overrides = living
        self.reset()

    # ------------------------------------------------------------------ setup
    def reset(self, seed: int | None = None) -> None:
        """Rebuild both villages with identical starting populations."""
        cfg = self.config
        if seed is not None:
            cfg.seed = seed
        self.rng = random.Random(cfg.seed)
        # separate stream so faith life does not perturb the economy's random draws
        self.faith_rng = random.Random(None if cfg.seed is None else cfg.seed * 7919 + 17)
        self.mind_rng = random.Random(None if cfg.seed is None else cfg.seed * 104729 + 31)
        self.life_rng = random.Random(None if cfg.seed is None else cfg.seed * 15485863 + 7)  # bodies and labour
        self.war = WarRoom()
        self.assessment: dict[str, Any] = {}
        self.globe = GlobalDesk()
        self.world = World()
        self.day = 0
        self.shock = ShockState()
        self.trade = TradeDesk()
        self.accounts = {k: Accounts() for k in (SOCIALIST, CAPITALIST)}
        self.commons = Commons(self.config.world_resources, self.config.world_resources)
        self.sectors: dict[str, dict[str, float]] = {}
        self.events: list[DayEvent] = []
        self._pending: list[DayEvent] = []
        self.history: list[dict[str, Any]] = []
        self.last_winner: dict[str, Any] | None = None
        self._next_id = 1
        self._agents: dict[int, Agent] = {}
        self._used_names: set[str] = set()

        overrides = self._policy_overrides or {}
        sp = get_preset(cfg.socialist_preset, "command")
        cp = get_preset(cfg.capitalist_preset, "market")
        soc_tax = cfg.socialist_tax if sp.key == "classic" else sp.tax_rate
        cap_tax = cfg.capitalist_tax if cp.key == "classic" else cp.tax_rate
        self.presets = {SOCIALIST: sp.key, CAPITALIST: cp.key}
        self.fertility = {SOCIALIST: sp.fertility, CAPITALIST: cp.fertility}
        self.outreach = {SOCIALIST: sp.outreach, CAPITALIST: cp.outreach}
        self.sector = {SOCIALIST: (sp.work_bias, sp.innovation_bias), CAPITALIST: (cp.work_bias, cp.innovation_bias)}
        society = {SOCIALIST: sp, CAPITALIST: cp}
        self.villages: dict[str, Village] = {
            SOCIALIST: Village(SOCIALIST, sp.village_name, "Socialist",
                               overrides.get(SOCIALIST) or SocialistPolicy(tax_rate=soc_tax, personal_tax=sp.personal_tax)),
            CAPITALIST: Village(CAPITALIST, cp.village_name, "Capitalist",
                                overrides.get(CAPITALIST) or CapitalistPolicy(tax_rate=cap_tax, welfare=cp.welfare)),
        }
        for village, preset in ((self.villages[SOCIALIST], sp), (self.villages[CAPITALIST], cp)):
            village.preset, village.tax_band, village.market_reform = preset.key, preset.tax_band, preset.market_reform
            village.freedom = preset.freedom if preset.freedom is not None else (0.3 if preset.system == "command" else 0.8)
            village.freedom_base = village.freedom
        self.villages[CAPITALIST].labor_protection = cp.labor_protection
        self.villages[CAPITALIST].base_tax = cap_tax
        self.villages[SOCIALIST].base_tax = soc_tax  # the regime's norm levy
        self.governments: dict[str, Governance] = {SOCIALIST: CentralCommittee(), CAPITALIST: Electoral(),
                                                   **(self._gov_overrides or {})}
        self.living: dict[str, StateLiving | MarketLiving] = {
            SOCIALIST: StateLiving(capture_chance=sp.capture_chance),
            CAPITALIST: MarketLiving(base_rent=cp.base_rent, travel_cost=cp.travel_cost),
            **(self._living_overrides or {})}
        # Same personas and random profiles in both villages so the comparison is fair.
        for persona_key in persona_deck(cfg.population, self.rng):
            p = PERSONAS[persona_key]
            profile = {
                "persona": persona_key,
                "age": self.rng.uniform(*p.age_range),
                "health": self.rng.uniform(70, 100),
                "energy": self.rng.uniform(60, 100),
                "wealth": self.rng.uniform(30, 80),
                "skill": max(0.4, min(2.6, self.rng.gauss(p.skill_mean, p.skill_sd))),
                "loyalty": min(1.0, max(0.0, self.rng.uniform(0.2, 0.9) + LOYALTY_BIAS.get(persona_key, 0.0))),
            }
            for key, village in self.villages.items():
                self._spawn(village, **{**profile, "age": max(18.0, profile["age"] + society[key].age_shift)})
        self.villages[CAPITALIST].bank_capital = cfg.bank_capital
        for key, village in self.villages.items():
            village.tax_target = village.tax_rate
            self.governments[key].setup(village, self.rng)
            self.living[key].setup(village)
            fill_cabinet(village, 0, self.rng)
            fill_institutions(village, 0, self.mind_rng)
            treasury.set_salary(village, cfg.living_cost)
            assign_faiths(village.agents, self.living[key].system == "state", self.faith_rng, society[key].faith_deck,
                          society[key].devotion, society[key].folk)
            village.polarisation = society[key].polarisation
            for a in village.agents:
                assign_mindset(a, self.mind_rng, self.living[key].system == "state")
                assign_lean(a, self.mind_rng)
                assign_independence(a, self.mind_rng)
                assign_power_hunger(a, self.mind_rng)
            village.houses = {f: 0.0 for f in MAJOR_FAITHS}
        plant_moles(self.villages)  # each side starts with spies inside the other
        self.last_metrics = {k: {**village_metrics(v), **self._realism_metrics(v)} for k, v in self.villages.items()}

    def _unique_name(self) -> str:
        base = self.rng.choice(FIRST_NAMES)
        name, n = base, 2
        while name in self._used_names:
            name, n = f"{base} {n}", n + 1
        self._used_names.add(name)
        return name

    def _spawn(self, village: Village, *, age: float, health: float, energy: float, wealth: float,
               skill: float, persona: str, loyalty: float = 0.5) -> Agent:
        agent = Agent(id=self._next_id, name=self._unique_name(), village=village.key, age=age,
                      health=health, energy=energy, wealth=wealth, skill=skill, born_day=self.day,
                      persona=persona, loyalty=loyalty)
        self._next_id += 1
        self._agents[agent.id] = agent
        village.agents.append(agent)
        village.total_ever += 1
        return agent

    def other(self, key: str) -> Village:
        """The village that is not ``key``."""
        return self.villages[CAPITALIST if key == SOCIALIST else SOCIALIST]

    def _context(self, village: Village) -> EconomyContext:
        other = self.other(village.key)
        living = self.living[village.key]
        command = living.system == "state"
        alive = village.alive_agents()
        cadres = sum(1 for a in alive if a.role == "cadre") / max(1, len(alive))
        security = competence(holder(village, "home_minister")) if command else 0.0
        police = 1 - 0.7 * village.market_reform  # reformers loosen the police state
        return EconomyContext(
            day=self.day,
            tax_rate=village.tax_rate,
            other_tax_rate=other.tax_rate,
            safety_net=village.policy.safety_net,
            other_safety_net=other.policy.safety_net,
            expected_stipend=village.policy.expected_stipend(),
            base_income=self.config.base_income,
            living_cost=self.config.living_cost,
            income_multiplier=(self.shock.income_multiplier if self.shock.active else 1.0)
            * (1 - SHORT_HIT * village.resource_shortfall),  # no fuel, no output
            cost_multiplier=self.shock.cost_multiplier if self.shock.active else 1.0,
            avg_earnings=self.last_metrics.get(village.key, {}).get("earnings_per_capita", 0.0),
            other_avg_earnings=self.last_metrics.get(other.key, {}).get("earnings_per_capita", 0.0),
            system="command" if command else "market",
            shortage_index=village.shortage_index,
            crackdown_risk=(0.1 + 0.5 * cadres + 0.1 * security) * police if command else 0.0,
            surveillance=min(1.0, 0.3 + cadres + 0.3 * security) * police if command else 0.0,
            job_skill_cap=1.6 + 2.0 * village.market_reform,
            bribe_cost=(15.0 + 30.0 * security) if command and cadres else 0.0,
            border_closed=living.border_closed,
            capture_risk=getattr(living, "capture_chance", 0.0),
            travel_cost=getattr(living, "travel_cost", 0.0),
            rent=village.rent,
            wage_share=max(village.wage_share, 0.4 + 0.4 * village.labor_protection) if not command else 1.0,
            campaign_day=not command and self.day % 7 == 6,
            top_tax_rate=getattr(village.policy, "top_rate", None),
            freedom=village.freedom,
            work_bias=self.sector[village.key][0],
            innovation_bias=self.sector[village.key][1],
        )

    def planning_input(self, key: str) -> float:
        """Output per worker the planners see: the padded books in a command economy."""
        village = self.villages[key]
        reported = village.reported_output_pc if self.living[key].system == "state" else 0.0
        return reported or self.last_metrics.get(key, {}).get("earnings_per_capita") or self.config.base_income * 0.8

    def privileged(self, key: str) -> set[int]:
        """Nomenklatura: the leader and cabinet are served from special shops in a command economy."""
        village = self.villages[key]
        if self.living[key].system != "state":
            return set()
        ids = {a.id for a in village.alive_agents() if a.office}
        if village.leader:
            ids.add(village.leader.agent_id)
        return ids

    # --------------------------------------------------------------- controls
    def set_tax(self, village_key: str, rate: float) -> float:
        """Set a village's tax (socialist: quota share) rate; returns the applied rate.

        Raises:
            KeyError: unknown village.
            ValueError: rate outside ``[0, MAX_TAX_RATE]``.
        """
        village = self.villages[village_key]
        if not 0.0 <= rate <= MAX_TAX_RATE:
            raise ValueError(f"tax rate must be between 0 and {MAX_TAX_RATE}, got {rate}")
        village.policy.tax_rate = rate
        return village.tax_rate

    def set_freedom(self, village_key: str, freedom: float) -> float:
        """Set a village's legal autonomy (0 closed - 1 open); returns the applied value.

        Raises:
            KeyError: unknown village.
            ValueError: freedom outside ``[0, 1]``.
        """
        village = self.villages[village_key]
        if not 0.0 <= freedom <= 1.0:
            raise ValueError(f"freedom must be between 0 and 1, got {freedom}")
        village.freedom = village.freedom_base = freedom  # a manual change resets the settled level
        return village.freedom

    def trigger_shock(self, kind: str | None = None, days: int | None = None) -> DayEvent:
        """Start a shock that affects the next ``days`` days. The SHOCK event is queued for the next step."""
        kind = kind if kind in SHOCK_KINDS else self.rng.choice(sorted(SHOCK_KINDS))
        days = days or self.config.shock_duration
        mult = SHOCK_KINDS[kind]
        self.shock = ShockState(True, kind, days, mult["cost_multiplier"], mult["income_multiplier"], self.day + 1)
        event = DayEvent(self.day, "SHOCK", "all",
                         f"{kind.upper()}! Living costs x{mult['cost_multiplier']}, income x{mult['income_multiplier']} for {days} days",
                         data={"kind": kind, "days": days, "phase": "start", "manual": True, **mult})
        self._pending.append(event)
        self.events = [*self.events, event]
        return event

    # ------------------------------------------------------------------- tick
    def step(self) -> list[DayEvent]:
        """Advance one day and return its events in chronological order."""
        cfg = self.config
        self.day += 1
        day = self.day
        events: list[DayEvent] = []
        for ev in self._pending:
            ev.day = day
        events.extend(self._pending)
        self._pending = []

        # Phase 1: governance, then any AI mayor.
        for key, village in self.villages.items():
            opw = self.planning_input(key)
            events.extend(self.governments[key].govern(village, GovContext(day, cfg.living_cost, opw), self.rng))
            events.extend(fill_cabinet(village, day, self.rng))
            events.extend(fill_institutions(village, day, self.mind_rng))
            advised = None
            if day % BUDGET_EVERY == 0 and village.tax_target is not None:
                advised, council = convene(village, day, cfg.living_cost,
                                           getattr(self.decision_model, "advise_tax", None))
                events.extend(council)
            for ev in (budget_review(village, day, cfg.living_cost, advised), rate_review(village, day)):
                if ev:
                    events.append(ev)
            if day % BUDGET_EVERY == 0:  # the Treasurer's other money calls, then the leadership's freedom review
                command = self.living[key].system == "state"
                events.extend(treasury.treasury_review(day, village, self.last_metrics.get(key, {}),
                                                       cfg.living_cost, command))
                events.extend(freedom_review(day, village, command, village.at_war))
        for key, village in self.villages.items():
            mayor = self.mayors.get(key, NoOpMayor())
            before = village.tax_rate
            changed = apply_mayor_decision(village, mayor.advise(village, self.last_metrics.get(key, {}), day))
            if changed:
                reason = getattr(mayor, "last_reason", None) or "policy review"
                events.append(DayEvent(day, "MAYOR", key,
                                       f"AI adviser of {village.name} set tax {before:.0%} -> {village.tax_rate:.0%}: {reason}",
                                       data={"changed": changed, "before": before, "after": village.tax_rate,
                                             "mayor": type(mayor).__name__}))

        # Scheduled shocks start at the beginning of the day.
        if not self.shock.active and cfg.shock_every and day % cfg.shock_every == 0:
            kind = self.rng.choice(sorted(SHOCK_KINDS))
            mult = SHOCK_KINDS[kind]
            self.shock = ShockState(True, kind, cfg.shock_duration, mult["cost_multiplier"],
                                    mult["income_multiplier"], day)
            events.append(DayEvent(day, "SHOCK", "all",
                                   f"{kind.upper()} hits both villages! Living costs x{mult['cost_multiplier']}, income x{mult['income_multiplier']}",
                                   data={"kind": kind, "days": cfg.shock_duration, "phase": "start", **mult}))

        # Phase 2: actions. Gross output is settled by the economy; side cash (black market, lobbying) is not.
        outputs: dict[str, dict[int, float]] = {k: {} for k in self.villages}
        actions: dict[str, dict[int, str]] = {k: {} for k in self.villages}
        fed: dict[str, set[int]] = {k: set() for k in self.villages}
        leaving: dict[str, list[Agent]] = {k: [] for k in self.villages}
        for key, village in self.villages.items():
            ctx = self._context(village)
            plan = getattr(self.decision_model, "plan", None)
            if plan:  # batch decision models (LLM brains) see the whole village first
                plan(village, ctx)
            brains = getattr(self.decision_model, "brains_used", {})
            thoughts = getattr(self.decision_model, "thoughts", {})
            command = self.living[key].system == "state"
            assigned = 0
            for agent in village.alive_agents():
                action = self.decision_model.choose(agent, ctx, self.rng)
                if command:
                    planned = assign_labour(agent, action, self.life_rng)
                    assigned += planned != action
                    action = planned
                out = perform_action(action, agent, ctx, self.rng)
                agent.energy = min(100.0, max(0.0, agent.energy + out.energy_delta))
                agent.health = min(100.0, max(0.0, agent.health + out.health_delta))
                agent.skill = min(MAX_SKILL, agent.skill + out.skill_delta)
                agent.loyalty = min(1.0, max(0.0, agent.loyalty + out.loyalty_delta))
                agent.last_action = action
                agent.last_income = out.income
                if out.taxable:
                    outputs[key][agent.id] = out.income
                else:
                    outputs[key][agent.id] = 0.0
                    agent.wealth = max(0.0, agent.wealth + out.income)
                if out.lobby:
                    village.lobby_pressure += out.lobby
                if out.fed:
                    fed[key].add(agent.id)
                if out.bribe:
                    village.bump("bribes")
                    events.append(DayEvent(day, "CORRUPTION", key, f"{agent.name} {out.message}", agent.id,
                                           agent.name, out.bribe, {"kind": "bribe"}))
                actions[key][agent.id] = action
                data: dict[str, Any] = {"success": out.success, "skill_delta": round(out.skill_delta, 3)}
                if agent.id in brains:
                    data["brain"] = brains[agent.id]
                agent.thought = thoughts.get(agent.id, "")
                if agent.id in getattr(self.decision_model, "overruled", ()):
                    data["overruled"] = True
                if agent.thought:
                    data["thought"] = agent.thought
                etype = ACTION_EVENT_TYPE[action]
                if action == BLACK_MARKET:
                    village.bump("black_market")
                    if not out.success:
                        etype = "CRACKDOWN"
                        village.bump("crackdowns")
                if action == MIGRATE:
                    agent.migration_reason = migration_reason(agent, ctx) or "restless"
                    data.update(phase="depart", reason=agent.migration_reason, border_closed=ctx.border_closed)
                    leaving[key].append(agent)
                if out.lobby:
                    data["lobby"] = round(out.lobby, 2)
                events.append(DayEvent(day, etype, key, f"{agent.name} {out.message}",
                                       agent.id, agent.name, out.income, data))
            labour = labour_event(day, village, assigned)
            if labour:
                events.append(labour)

        # Phase 3: economy (who gets the output), then taxes and transfers.
        cost = cfg.living_cost * (self.shock.cost_multiplier if self.shock.active else 1.0)
        for key, village in self.villages.items():
            if self.living[key].system == "state":
                n = max(1, len(village.alive_agents()))
                padded = pad_quota(village, sum(outputs[key].values()) / n, day)
                if padded:
                    events.append(padded)
            pctx = PolicyContext(day, cost)
            incomes, evs = village.policy.settle(village, outputs[key], actions[key], pctx, self.rng)
            events.extend(evs)
            for agent in village.alive_agents():
                agent.wealth += incomes.get(agent.id, 0.0)
                agent.last_income = incomes.get(agent.id, 0.0)
            events.extend(village.policy.apply_end_of_day(village, incomes, pctx))

        # Phase 4: living control (food, housing), health, ageing, death.
        for key, village in self.villages.items():
            unmet, evs = self.living[key].upkeep(village, day, cost, sum(outputs[key].values()),
                                                 fed[key] | self.privileged(key))
            events.extend(evs)
            events.extend(self.living[key].care(village, day, self.rng))
            for agent in village.alive_agents():
                short = unmet.get(agent.id, 0.0)
                if short > 0.05 * cost:
                    loss = 4 + 10 * short / cost
                    agent.health -= loss
                    events.append(DayEvent(day, "HUNGER", key,
                                           f"{agent.name} went hungry (${short:.0f} of food missing, -{loss:.0f} health)",
                                           agent.id, agent.name, short))
                if daily_health(agent, fed=short <= 0.05 * cost, worked=actions[key].get(agent.id) == "work_hard",
                                rng=self.life_rng) and agent.age > 50:
                    events.append(DayEvent(day, "MEDICAL", key, f"{agent.name} fell ill", agent.id, agent.name,
                                           data={"kind": "illness", "days": agent.illness_days}))
                agent.wealth = max(0.0, agent.wealth)
                agent.energy = min(100.0, agent.energy + 8)
                agent.age += cfg.age_per_day
                if agent.age >= RETIREMENT_AGE and agent.persona != "retiree":
                    agent.persona = "retiree"
                agent.health = min(100.0, agent.health)
                cause = None
                if agent.health <= 0:
                    cause = "starvation" if short > 0 else ("illness" if agent.illness_days else "exhaustion")
                elif agent.age > 75 and self.rng.random() < (agent.age - 75) * 0.003:
                    cause = "old age"
                if cause:
                    self._kill(village, agent, cause, events)

        # Phase 4b: faith life, rackets and the deep state.
        for key, village in self.villages.items():
            command, security = self.living[key].system == "state", competence(holder(village, "home_minister"))
            events.extend(faith_day(day, village, command=command, security=security, rng=self.faith_rng))
            events.extend(deep_state_step(day, village, command=command, security=security, rng=self.faith_rng))
            events.extend(conformity_tax(day, village, self.mind_rng))
            events.extend(treasury.pay_salaries(day, village, command))
            if command:
                events.extend(state_bonds(day, village, cfg.living_cost))
            treasury.agency_effects(village)
            events.extend(family_step(day, village, self.mind_rng))

        # Phase 5: births.
        for village in self.villages.values():
            event = self._maybe_birth(village)
            if event:
                events.append(event)

        # Phase 6: trade, then border crossings.
        soc, cap = self.villages[SOCIALIST], self.villages[CAPITALIST]
        self.trade.update_tension(soc, cap)
        hawk = max(ambition(v) for v in self.villages.values())  # expansionist mood strains the border
        incident, bump = border_incident(day, self.villages, self.mind_rng) if not self.war.active else (None, 0.0)
        if incident:
            events.append(incident)
        self.trade.tension = min(1.0, max(0.0, self.trade.tension + bump + 0.03 * (hawk - 0.4)))
        innovations = sum(1 for e in events if e.type == "INNOVATE" and e.data.get("success"))
        events.extend(self.world.advance(day, innovations))
        for key, village in self.villages.items():
            self.world.arm(village)
            strikes_won = sum(1 for e in events if e.type == "STRIKE" and e.village == key and e.agent_id is None
                              and e.data.get("success"))
            events.extend(labour_step(day, village, self.living[key].system == "state", self.world.era,
                                      strikes_won, self.mind_rng))
            profit = sum(e.amount or 0.0 for e in events if e.type == "PROFIT" and e.village == key)
            village.theory = theory_step(village, self.living[key].system == "state",
                                         self.last_metrics.get(key, {}).get("gdp", 0.0), profit, village.shortage_index)
        events.extend(self.world.cyber(day, self.villages, self.trade.tension, self.mind_rng))
        events.extend(self.world.court_south(day, soc, cap, self.war.occupier if self.war.occupied else None,
                                             self.mind_rng, self.outreach[SOCIALIST], self.outreach[CAPITALIST]))
        for village in self.villages.values():
            seen = self.assessment.get(village.key, {}).get("perceived", 1.0)  # yesterday's intel
            events.extend(recruit(day, village, at_war=self.war.active, threat=1.0 / max(seen, 1e-6)))
            events.extend(territory_step(day, village, self.mind_rng))
        events.extend(extract(day, self.commons, self.villages))
        for key, village in self.villages.items():
            consume(village, self.last_metrics.get(key, {}).get("gdp", 0.0))
        events.extend(trade_resources(day, self.villages, self.commons, self.war.active))
        scarcity = self.commons.scarcity()
        motive = {k: war_motive(v, self.other(k), self.commons) for k, v in self.villages.items()}
        if any(motive.values()):  # starvation sours relations
            self.trade.tension = min(1.0, self.trade.tension + 0.05 * scarcity)
        raids, raided, bump, self.assessment = conflict_step(
            day, self.villages, self.commons, self.war.active, self.war.occupation_until > day, self.mind_rng)
        events.extend(raids)
        self.trade.tension = min(1.0, self.trade.tension + bump)
        drive = {k: a["will"] - ambition(self.villages[k]) for k, a in self.assessment.items()}
        war_events, fallen = self.war.run(day, self.villages, self.trade.tension, self.mind_rng, drive,
                                          {k: a["perceived"] for k, a in self.assessment.items()},
                                          {k: a["goal"] for k, a in self.assessment.items()})
        events.extend(war_events)
        fallen = raided + fallen
        for key, soldier in fallen:
            if soldier.alive:
                self._kill(self.villages[soldier.village], soldier, "battle", events)
        for key, village in self.villages.items():
            command = self.living[key].system == "state"
            ev, killed = militancy_step(day, village, self.other(key), self.trade.tension,
                                        competence(holder(village, "home_minister")), command, self.mind_rng)
            events.extend(ev)
            for victim in killed:
                if victim.alive:
                    self._kill(village, victim, "attack", events)
            events.extend(revolution_step(day, village, self.other(key), command, self.mind_rng))
        events.extend(expansion_step(day, soc, cap, self.trade.tension, self.war, self.mind_rng))
        events.extend(self.globe.run(day, soc, cap, self.trade.tension, self.mind_rng))
        events.extend(resource_trade_war(day, self.globe, soc, cap, self.commons, self.trade.tension, self.mind_rng))
        events.extend(media_step(day, self.villages, {k: self.living[k].system == "state" for k in self.villages},
                                 self.trade.tension, self.war.active, self.mind_rng))
        for village in self.villages.values():
            events.extend(collapse_watch(day, village, self.shock.active))
        events.extend(spy_step(day, self.villages, {k: self.living[k].system == "state" for k in self.villages},
                               {k: competence(holder(v, "home_minister")) for k, v in self.villages.items()},
                               self.trade.tension, self.mind_rng, self.commons.scarcity()))
        for village in self.villages.values():
            village.at_war = self.war.active
        if self.war.active:
            self.trade.tension = 1.0  # war means embargo
        elif any(e.data.get("kind") == "peace" for e in war_events):
            self.trade.tension = 0.2  # a treaty cools the border
        events.extend(self.trade.run(day, soc, cap, self.rng))
        for key, movers in leaving.items():
            origin, dest = self.villages[key], self.other(key)
            for i, agent in enumerate(movers):
                if not agent.alive:
                    continue
                if i >= cfg.max_migrants_per_day or len(dest.alive_agents()) >= cfg.max_population:
                    events.append(DayEvent(day, "MIGRATE", key, f"{agent.name} was turned back at the crowded bridge",
                                           agent.id, agent.name, None, {"phase": "turned_back"}))
                    continue
                ok, ev = self.living[key].cross_border(agent, origin, dest, day, self.rng)
                events.append(ev)
                if ok:
                    self._move(agent, origin, dest)

        # Phase 7: stability, shocks wearing off, metrics, winner.
        for key, village in self.villages.items():
            alive = village.alive_agents()
            homeless = sum(1 for a in alive if not a.housed) / max(1, len(alive))
            unrest = sum(1 for e in events if e.village == key and e.type in UNREST_TYPES)
            unrest += sum(1 for e in events if e.village == key and e.type == "STRIKE" and e.data.get("success"))
            update_stability(village, homeless, unrest)
            village.stability = min(100.0, village.stability + 0.5 * competence(holder(village, "prime_minister")))
        if self.shock.active:
            self.shock.days_left -= 1
            if self.shock.days_left <= 0:
                events.append(DayEvent(day, "SHOCK", "all", f"The {self.shock.kind} is over; the economy recovers",
                                       data={"kind": self.shock.kind, "phase": "end"}))
                for village in self.villages.values():
                    for a in village.alive_agents():
                        a.crises_survived += 1
                self.shock = ShockState()

        sales = {}
        for key, village in self.villages.items():  # firms advertise, shoppers buy
            evs, sales[key] = marketing(day, village, self.living[key].system == "state", self.mind_rng)
            events.extend(evs)
        self.last_metrics = {k: village_metrics(v, outputs[k], actions[k]) for k, v in self.villages.items()}
        for key, village in self.villages.items():  # prices and markets close the day
            m = self.last_metrics[key]
            alive = village.alive_agents()
            self.sectors[key] = sector_output(alive, outputs[key], actions[key], sales[key])
            events.extend(pollution_step(day, village, self.sectors[key]["manufacturing"],
                                         self.living[key].system == "state", self.sectors[key]["agriculture"]))
            self.accounts[key].record(day, m["gdp"], len(alive),
                                      sum(1 for e in events if e.type == "BIRTH" and e.village == key),
                                      sum(1 for a in alive if 18 <= a.age <= 45))
            if self.living[key].system == "state":
                repressed_inflation(village, m["wealth_per_capita"], cost)
            else:
                update_inflation(village, village.new_credit, m["gdp"], 1 - m["unemployment_rate"])
                events.extend(update_assets(village, m["gdp"], day))
                events.extend(update_reputation(village, events, day))
            m.update(self._realism_metrics(village))
        ranked = sorted(self.villages.values(), key=lambda v: self.last_metrics[v.key]["daily_earnings"], reverse=True)
        winner, loser = ranked
        winner.wins += 1
        self.last_metrics[winner.key]["wins"] = winner.wins
        w_amt = self.last_metrics[winner.key]["daily_earnings"]
        l_amt = self.last_metrics[loser.key]["daily_earnings"]
        self.last_winner = {"day": day, "village": winner.key, "name": winner.name,
                            "earnings": w_amt, "runner_up": l_amt}
        events.append(DayEvent(day, "WINNER", winner.key,
                               f"Day {day}: {winner.name} wins with ${w_amt:.0f} GDP vs ${l_amt:.0f}",
                               amount=w_amt, data={"runner_up": loser.key, "runner_up_amount": l_amt}))
        self.history.append({"day": day, "winner": winner.key, "shock": self.shock.kind if self.shock.active else "",
                             **{k: m for k, m in self.last_metrics.items()}})
        if len(self.history) > cfg.history_limit:
            del self.history[0]

        for ev in events:
            if ev.agent_id is not None and ev.agent_id in self._agents:
                self._agents[ev.agent_id].remember(ev)
        self.events = events
        return events

    def run(self, days: int) -> list[DayEvent]:
        """Advance ``days`` days; returns all their events."""
        out: list[DayEvent] = []
        for _ in range(days):
            out.extend(self.step())
        return out

    # ---------------------------------------------------------------- helpers
    def _move(self, agent: Agent, origin: Village, dest: Village) -> None:
        origin.agents.remove(agent)
        widow(origin, agent)  # the spouse stays behind
        agent.spouse_id = None
        dest.agents.append(agent)
        agent.village = dest.key
        agent.last_migration_day = self.day
        agent.employer_id = None
        agent.office = agent.institution = None
        agent.role = "worker"
        agent.housed = self.living[dest.key].system == "state"
        agent.soldier = False
        agent.mole_for = None
        if dest.nation_type == "civic":
            agent.loyalty = max(agent.loyalty, 0.5)  # citizenship, not ancestry
        origin.migrants_out += 1
        dest.migrants_in += 1
        dest.total_ever += 1

    def _realism_metrics(self, village: Village) -> dict[str, Any]:
        other = self.other(village.key)
        command, market = (village, other) if self.living[village.key].system == "state" else (other, village)
        return {"inflation": round(village.inflation, 4), "price_level": round(village.price_level, 3),
                "interest_rate": round(village.interest_rate, 4), "queue_hours": village.queue_hours,
                "bm_rate": village.bm_rate, "quality": round(village.quality, 3), "granary": round(village.granary, 2),
                "asset_price": round(village.asset_price, 3),
                "bubble_ratio": round(village.asset_price / max(village.asset_fundamental, 1e-9), 3),
                "exchange_rate": exchange_rate(command, market), "trade_tension": round(self.trade.tension, 3),
                "medical_debt": round(sum(a.medical_debt for a in village.alive_agents()), 2),
                "boycotts": len(village.boycotted), **faith_metrics(village), **nation_metrics(village),
                "at_war": int(self.war.active), "insurgency": round(village.insurgency, 3), "cell": village.cell,
                "movement": round(village.movement, 3), "grievance": grievance(village), "moles": moles_inside(village),
                "trust": round(village.trust, 3), "polarisation": round(village.polarisation, 3),
                "political_lean": political_lean(village), "tech": village.tech, **village.theory,
                "tax_breakdown": {k: round(x, 1) for k, x in village.policy.last_breakdown.items()},
                "fragility": fragility(village, self.shock.active),
                **independence_metrics(village, self.config.living_cost),
                **self.accounts[village.key].stats(),
                "sectors": self.sectors.get(village.key, {}),
                "pollution": round(village.pollution, 3),
                "salary": village.salary, "payroll": village.payroll, "agencies": len(village.agencies),
                "reserves": round(village.reserves, 1),
                "resource_need": round(village.resource_need, 2),
                "resource_shortfall": round(village.resource_shortfall, 3),
                "scarcity": round(self.commons.scarcity(), 3),
                "world_resources": round(self.commons.stock, 1),
                "married": round(sum(1 for a in village.alive_agents() if a.spouse_id is not None)
                                 / max(1, len(village.alive_agents())), 3),
                "offshored": self.globe.offshored, "tariff": self.globe.tariff, "trade_war": int(self.globe.trade_war),
                "cohesion": cohesion(village, self.trade.tension), "market_reform": round(village.market_reform, 3)}

    def _kill(self, village: Village, agent: Agent, cause: str, events: list[DayEvent]) -> None:
        agent.alive = False
        agent.died_day = self.day
        agent.death_cause = cause
        estate = agent.wealth + agent.shares * village.asset_price
        agent.wealth = agent.shares = 0.0
        agent.office = None
        village.agents.remove(agent)
        village.dead.append(agent)
        widow(village, agent)
        village.total_deaths += 1
        heir = None
        if self.living[village.key].system != "state" and estate >= INHERIT_MIN:
            duty = estate * village.tax_rate  # estate tax
            village.treasury += duty
            heir = self._spawn(village, age=25.0, health=90.0, energy=80.0, wealth=estate - duty,
                               skill=max(0.4, agent.skill * self.rng.uniform(0.6, 1.05)),  # talent isn't inherited
                               persona=child_persona([agent.persona], self.rng), loyalty=agent.loyalty)
            heir.role, heir.housed, heir.debt = agent.role, agent.housed, agent.debt
            heir.religion, heir.devotion = agent.religion, agent.devotion
            inherit_mindset(heir, [agent], self.mind_rng)
            heir.left_right, heir.epistemic, heir.resilience = agent.left_right, agent.epistemic, agent.resilience
            heir.power_hunger = agent.power_hunger
            village.total_births += 1
            note = f"estate ${estate - duty:.0f} to heir {heir.name}"
        else:
            village.treasury += estate
            note = f"estate ${estate:.0f} to treasury"
        events.append(DayEvent(self.day, "DEATH", village.key, f"{agent.name} died of {cause} at {agent.age:.0f} ({note})",
                               agent.id, agent.name, estate, {"cause": cause}))
        if heir:
            events.append(DayEvent(self.day, "INHERIT", village.key,
                                   f"{heir.name} inherits {agent.name}'s ${heir.wealth:.0f} and becomes a {heir.role}",
                                   heir.id, heir.name, heir.wealth, {"from": agent.id}))

    def _maybe_birth(self, village: Village) -> DayEvent | None:
        cfg = self.config
        alive = village.alive_agents()
        pop = len(alive)
        if pop < 2 or pop >= cfg.max_population:
            return None
        avg_wealth = sum(a.wealth for a in alive) / pop
        prosperity = avg_wealth + (0.5 * village.treasury / pop if village.policy.safety_net else 0.0)
        if prosperity < cfg.birth_wealth_threshold:
            return None
        chance = cfg.birth_chance * self.fertility[village.key] * min(1.0, prosperity / (2 * cfg.birth_wealth_threshold))
        if self.rng.random() >= chance:
            return None
        candidates = [a for a in alive if a.health > 50 and a.age < 50 and a.wealth >= cfg.birth_cost / 2]
        if len(candidates) < 2:
            return None
        couples = [(a, b) for a in candidates for b in candidates if a.id < b.id and a.spouse_id == b.id]
        parents = list(self.rng.choice(couples)) if couples else self.rng.sample(candidates, 2)
        for parent in parents:
            parent.wealth -= cfg.birth_cost / 2
        child = self._spawn(village, age=18.0, health=90.0, energy=80.0, wealth=cfg.birth_cost * 0.8,
                            skill=self._schooling(village, parents),
                            persona=child_persona([p.persona for p in parents], self.rng),
                            loyalty=sum(p.loyalty for p in parents) / 2)
        faith_of = self.faith_rng.choice(parents)
        child.religion, child.devotion = faith_of.religion, round(faith_of.devotion * 0.8, 3)
        inherit_mindset(child, parents, self.mind_rng)
        assign_lean(child, self.mind_rng)
        assign_independence(child, self.mind_rng)  # schools and families pass on some, not all
        assign_power_hunger(child, self.mind_rng)
        child.housed = self.living[village.key].system == "state" or village.housing_units > pop
        village.total_births += 1
        return DayEvent(self.day, "BIRTH", village.key,
                        f"{child.name} was born to {parents[0].name} & {parents[1].name}",
                        child.id, child.name, None, {"parents": [p.id for p in parents]})

    def _schooling(self, village: Village, parents: list[Agent]) -> float:
        """Equal public schooling lifts the floor; market tuition favours rich families."""
        inherited = sum(p.skill for p in parents) / 2 * self.rng.uniform(0.85, 1.15)
        if self.living[village.key].system == "state":
            return max(SCHOOL_FLOOR, inherited)
        tuition = 0.3 if sum(p.wealth for p in parents) / 2 > 200 else -0.1
        return max(0.4, inherited + tuition)

    # ------------------------------------------------------------------ views
    def agent(self, agent_id: int) -> Agent | None:
        """Look up any agent, alive or dead."""
        return self._agents.get(agent_id)

    def state(self, history_points: int = 200) -> dict[str, Any]:
        """Full JSON-serialisable state for the API and UI."""
        villages = {}
        for key, v in self.villages.items():
            living = self.living[key]
            villages[key] = {
                "key": key,
                "name": v.name,
                "ideology": v.ideology,
                "policy": v.policy.describe(),
                "treasury": round(v.treasury, 2),
                "metrics": self.last_metrics.get(key, {}),
                "agents": [{**a.to_dict(), "independence": pillars(a, v, self.config.living_cost)}
                           for a in v.alive_agents()],
                "freedom": round(v.freedom, 3),
                "treasury_office": treasury.describe(v),
                "graveyard": [a.to_dict() for a in v.dead[-self.config.graveyard_limit:]],
                "personas": persona_breakdown(v.alive_agents()),
                "governance": self.governments[key].describe(v, self.day),
                "living": {"system": living.system, "border_closed": living.border_closed, "rent": round(v.rent, 2),
                           "housing_units": v.housing_units, "capture_chance": getattr(living, "capture_chance", 0.0),
                           "travel_cost": getattr(living, "travel_cost", 0.0)},
                "stability": round(v.stability, 1),
                "cabinet": cabinet_state(v),
                "institutions": describe_institutions(v),
                "monetary": {"tax_target": v.tax_target, "interest_rate": round(v.interest_rate, 4),
                             "inflation": round(v.inflation, 4), "price_level": round(v.price_level, 3),
                             "next_budget_in": BUDGET_EVERY - self.day % BUDGET_EVERY},
                "counters": dict(v.counters),
                "houses": {f: round(x, 1) for f, x in v.houses.items()},
            }
        return {
            "day": self.day,
            "shock": self.shock.to_dict(),
            "winner": self.last_winner,
            "war": self.war.describe(),
            "conflict": self.assessment,  # each side's will to rule, war goal, intel and perceived odds
            "globalisation": self.globe.describe(),
            "world": {**self.world.describe(), **self.commons.describe()},
            "villages": villages,
            "history": self.history[-history_points:],
            "scorecard": scorecard(self.last_metrics, self.history, self.config.population, self.day,
                                   self.config.verdict_day, {k: v.name for k, v in self.villages.items()}),
            "events": [e.to_dict() for e in self.events],
            "config": asdict(self.config),
            "brains": self.decision_model.describe() if hasattr(self.decision_model, "describe") else None,
            "presets": dict(self.presets),
        }
