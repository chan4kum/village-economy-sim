"""Incentive-driven agent decision logic.

Each day every living agent scores the actions open to it against its own state
(health, energy, wealth, skill, loyalty, role) and its village's economy (tax,
safety net, shortages, rent, shocks), then samples one with a softmax. Handlers:
``work_hard``, ``innovate``, ``rest``, ``black_market`` (socialist, low loyalty),
``strike`` (capitalist workers squeezed by rent), ``lobby`` (rich owners) and
``defect_or_migrate`` (illegal crossing from Redwood, a paid ticket from Ironport).

The decision model is pluggable: anything with a ``choose(agent, ctx, rng)``
method returning an action name can replace :class:`IncentiveDecisionModel`.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Callable, Protocol

from .models import ACTIONS, BLACK_MARKET, INNOVATE, LOBBY, MIGRATE, REST, STRIKE, WORK, Agent
from .personas import get_persona

MAX_SKILL = 3.5
MIGRATION_COOLDOWN_DAYS = 12


@dataclass
class EconomyContext:
    """What an agent knows about its economy when deciding what to do today."""

    day: int
    tax_rate: float
    other_tax_rate: float
    safety_net: bool
    other_safety_net: bool
    expected_stipend: float
    base_income: float
    living_cost: float
    income_multiplier: float = 1.0
    cost_multiplier: float = 1.0
    avg_earnings: float = 0.0
    other_avg_earnings: float = 0.0
    system: str = "market"          # "command" (socialist) or "market" (capitalist)
    shortage_index: float = 0.0
    crackdown_risk: float = 0.2
    border_closed: bool = False
    capture_risk: float = 0.0
    travel_cost: float = 10.0
    rent: float = 0.0
    wage_share: float = 1.0
    campaign_day: bool = False      # the day before an election
    surveillance: float = 0.0       # informant networks chill risk-taking
    bribe_cost: float = 0.0         # price of a corrupt cadre's silence (0 = nobody to bribe)
    job_skill_cap: float = 1.6      # state job assignment caps how much talent shows in output
    top_tax_rate: float | None = None  # marginal rate on high incomes (progressive systems)
    freedom: float = 0.5            # open societies reward non-conformist, risky ideas
    work_bias: float = 1.0          # manufacturing-led economy pulls towards steady work
    innovation_bias: float = 1.0    # services/IT-led economy pulls towards innovation


@dataclass
class ActionOutcome:
    """Result of performing an action for one day."""

    action: str
    income: float = 0.0
    skill_delta: float = 0.0
    energy_delta: float = 0.0
    health_delta: float = 0.0
    success: bool = True
    message: str = ""
    taxable: bool = True        # counted as output (black-market cash and spending are not)
    loyalty_delta: float = 0.0
    lobby: float = 0.0          # money spent lobbying City Hall
    fed: bool = False           # bought food outside the ration system
    bribe: float = 0.0          # paid to a cadre to escape a crackdown


class DecisionModel(Protocol):
    """Interface for anything that picks an agent's daily action."""

    def choose(self, agent: Agent, ctx: EconomyContext, rng: random.Random) -> str:
        """Return one of :data:`app.models.ACTIONS`."""
        ...


# --------------------------------------------------------------------------- #
# Action handlers
# --------------------------------------------------------------------------- #
def _energy_factor(agent: Agent) -> float:
    return 0.5 + 0.5 * max(0.0, agent.energy) / 100.0


def work_hard(agent: Agent, ctx: EconomyContext, rng: random.Random) -> ActionOutcome:
    """Steady labour: reliable income proportional to skill and energy."""
    skill = min(agent.skill, ctx.job_skill_cap) if ctx.system == "command" else agent.skill
    income = ctx.base_income * skill * ctx.income_multiplier * rng.uniform(0.85, 1.15) * _energy_factor(agent)
    return ActionOutcome(WORK, income=income, skill_delta=0.004, energy_delta=-22, health_delta=-1.5,
                         message=f"worked the fields and earned ${income:.1f}")


def innovate(agent: Agent, ctx: EconomyContext, rng: random.Random) -> ActionOutcome:
    """Risky R&D: may pay 2-3x a day's wages and raise skill, or mostly fail."""
    p_success = (min(0.75, max(0.15, 0.2 + 0.18 * agent.skill)) * (0.6 + 0.4 * agent.energy / 100.0)
                 * (1 - 0.4 * ctx.surveillance))
    if rng.random() < p_success:
        income = ctx.base_income * agent.skill * ctx.income_multiplier * rng.uniform(1.8, 3.2)
        gain = rng.uniform(0.06, 0.12)
        return ActionOutcome(INNOVATE, income=income, skill_delta=gain, energy_delta=-28, health_delta=-1,
                             success=True, message=f"invented something! +${income:.1f}, +{gain:.2f} skill")
    income = ctx.base_income * 0.25 * agent.skill * ctx.income_multiplier
    return ActionOutcome(INNOVATE, income=income, skill_delta=0.015, energy_delta=-28, health_delta=-1,
                         success=False, message=f"experiment failed, salvaged ${income:.1f}")


def rest(agent: Agent, ctx: EconomyContext, rng: random.Random) -> ActionOutcome:
    """Recover energy and health; earns nothing."""
    return ActionOutcome(REST, energy_delta=40, health_delta=5, message="rested at home")


def black_market(agent: Agent, ctx: EconomyContext, rng: random.Random) -> ActionOutcome:
    """Trade in the underground market: profitable in shortages, unless the police catch you."""
    if rng.random() < ctx.crackdown_risk:
        if ctx.bribe_cost and agent.wealth >= ctx.bribe_cost:
            return ActionOutcome(BLACK_MARKET, income=-ctx.bribe_cost, energy_delta=-15, success=True, taxable=False,
                                 bribe=ctx.bribe_cost, message=f"bribed a cadre ${ctx.bribe_cost:.0f} to look away")
        fine = min(agent.wealth * 0.3, 30.0) + 5.0
        return ActionOutcome(BLACK_MARKET, income=-fine, energy_delta=-15, health_delta=-5, success=False,
                             taxable=False, loyalty_delta=-0.1,
                             message=f"was caught in a black-market crackdown (fined ${fine:.0f})")
    # Goods are diverted from state supply, so there is little to trade when factories stand idle.
    goods = min(1.0, 0.2 + ctx.avg_earnings / max(ctx.base_income, 1e-9))
    gain = rng.uniform(6, 14) * (1 + ctx.shortage_index) * goods * ctx.income_multiplier
    return ActionOutcome(BLACK_MARKET, income=gain, energy_delta=-18, success=True, taxable=False,
                         loyalty_delta=-0.02, fed=True, message=f"traded on the black market (+${gain:.0f}, extra food)")


def strike(agent: Agent, ctx: EconomyContext, rng: random.Random) -> ActionOutcome:
    """Walk out to demand higher wages; earns nothing today."""
    return ActionOutcome(STRIKE, energy_delta=5, message="joined the picket line for higher wages")


def lobby(agent: Agent, ctx: EconomyContext, rng: random.Random) -> ActionOutcome:
    """Pay City Hall lobbyists for lower taxes and lighter labour rules."""
    spend = min(agent.wealth, max(15.0, 0.1 * agent.wealth))
    return ActionOutcome(LOBBY, income=-spend, energy_delta=-5, taxable=False, lobby=spend,
                         message=f"spent ${spend:.0f} lobbying City Hall")


def migrate(agent: Agent, ctx: EconomyContext, rng: random.Random) -> ActionOutcome:
    """Head for the bridge (the engine and living rules decide whether the crossing works)."""
    msg = "tried to slip across the guarded border" if ctx.border_closed else "headed for the bridge with a ticket"
    return ActionOutcome(MIGRATE, energy_delta=-15, message=msg)


ACTION_HANDLERS: dict[str, Callable[[Agent, EconomyContext, random.Random], ActionOutcome]] = {
    WORK: work_hard,
    INNOVATE: innovate,
    REST: rest,
    BLACK_MARKET: black_market,
    STRIKE: strike,
    LOBBY: lobby,
    MIGRATE: migrate,
}


# --------------------------------------------------------------------------- #
# Decision model
# --------------------------------------------------------------------------- #
def migration_reason(agent: Agent, ctx: EconomyContext) -> str | None:
    """Return why the agent would want to leave, or ``None`` if it would not.

    * ``talent_flight`` - a high-skill agent facing a much higher tax at home.
    * ``safety_net`` - a struggling agent without a safety net whose neighbour has one.
    """
    if ctx.day - agent.last_migration_day < MIGRATION_COOLDOWN_DAYS:
        return None
    if agent.energy < 20 or agent.health < 15:
        return None
    if not ctx.border_closed and agent.wealth < ctx.travel_cost:
        return None
    if agent.skill >= 1.4 and ctx.tax_rate - ctx.other_tax_rate >= 0.3:
        return "talent_flight"
    if ctx.system == "command" and agent.loyalty < 0.3 and ctx.shortage_index > 0.2:
        return "defection"
    if (not ctx.safety_net and ctx.other_safety_net
            and agent.wealth < ctx.living_cost * ctx.cost_multiplier * 2 and agent.health < 55):
        return "safety_net"
    return None


def score_actions(agent: Agent, ctx: EconomyContext) -> dict[str, float]:
    """Score every eligible action; higher is more attractive. Ineligible actions are omitted."""
    marginal = ctx.top_tax_rate if ctx.top_tax_rate is not None and agent.skill >= 1.5 else ctx.tax_rate
    keep = 1.0 - marginal  # high earners weigh the top band of a progressive tax
    cost = ctx.living_cost * ctx.cost_multiplier
    broke = agent.wealth < cost * 3
    stipend_covers = ctx.safety_net and ctx.expected_stipend >= cost * 0.6

    work_value = ctx.base_income * agent.skill * ctx.income_multiplier * keep * _energy_factor(agent) / cost
    urgency = (1.0 if not ctx.safety_net else 0.3) if broke else 0.0
    scores = {
        WORK: work_value + urgency,
        INNOVATE: 0.55 * agent.skill * keep * (agent.energy / 100.0) * (1.4 if not ctx.safety_net else 1.0)
        + 0.5 * urgency,
        REST: (100 - agent.energy) / 100 * 1.5 + (100 - agent.health) / 100 * 1.2
        + (0.9 * ctx.tax_rate if stipend_covers else 0.0),
    }
    reason = migration_reason(agent, ctx)
    if reason == "talent_flight":
        scores[MIGRATE] = (agent.skill - 1.2) * (ctx.tax_rate - ctx.other_tax_rate) * 1.5
    elif reason in ("safety_net", "defection"):
        scores[MIGRATE] = 1.0
    if MIGRATE in scores and ctx.border_closed:
        scores[MIGRATE] *= 1 - ctx.capture_risk
    # Persona traits: the same incentives land differently on different people.
    p = get_persona(agent.persona)
    scores[WORK] *= p.work
    scores[INNOVATE] *= p.risk
    scores[REST] += p.leisure * (0.9 if stipend_covers else 0.35)
    if MIGRATE in scores:
        scores[MIGRATE] *= p.mobility
        scores[MIGRATE] -= 1.2 * agent.nationalism  # patriots stay home
    # Mindsets: caution curbs risky innovation; rivalry spurs effort when the other village is ahead.
    scores[INNOVATE] *= (1 - 0.5 * agent.conservatism) * ctx.innovation_bias * (0.8 + 0.4 * ctx.freedom)
    scores[WORK] *= ctx.work_bias
    behind = max(0.0, min(1.0, (ctx.other_avg_earnings - ctx.avg_earnings) / max(ctx.avg_earnings, 1.0)))
    scores[WORK] += 0.6 * agent.competitiveness * behind
    # Options that exist only under one system.
    if ctx.system == "command" and agent.loyalty < 0.5:
        scores[BLACK_MARKET] = (((0.5 - agent.loyalty) * 3 + 1.5 * ctx.shortage_index)
                                * (1 - ctx.crackdown_risk) * (0.5 + 0.5 * p.risk))
    if ctx.system == "market" and agent.role == "worker" and agent.employer_id is not None:
        wage = max(1.0, ctx.base_income * agent.skill * ctx.wage_share * ctx.income_multiplier)
        squeeze = (ctx.rent + cost) / wage
        if squeeze > 0.8:
            scores[STRIKE] = (squeeze - 0.8) * 3
    if ctx.system == "market" and agent.role in ("capitalist", "landlord") and agent.wealth >= 150:
        scores[LOBBY] = 0.1 + ctx.tax_rate + (1.0 if ctx.campaign_day else 0.0)
    if ctx.system == "command" and agent.health > 50 and agent.energy > 30:
        # State job assignment: able-bodied citizens are expected at the factory.
        scores[REST] -= 0.6 + 0.8 * ctx.shortage_index
    return scores


class IncentiveDecisionModel:
    """Softmax over :func:`score_actions`, with hard limits for exhausted or sick agents."""

    def __init__(self, temperature: float = 0.5, migration_consideration: float = 0.2) -> None:
        self.temperature = temperature
        #: Chance per day that an eligible agent seriously considers leaving.
        self.migration_consideration = migration_consideration

    def choose(self, agent: Agent, ctx: EconomyContext, rng: random.Random) -> str:
        """Pick today's action for ``agent``."""
        if agent.energy < 15:
            return REST
        if agent.health < 20 and rng.random() < 0.7:
            return REST
        scores = score_actions(agent, ctx)
        if MIGRATE in scores and rng.random() >= self.migration_consideration:
            del scores[MIGRATE]
        top = max(scores.values())
        weights = {a: math.exp((s - top) / self.temperature) for a, s in scores.items()}
        r = rng.random() * sum(weights.values())
        for action in ACTIONS:
            if action in weights:
                r -= weights[action]
                if r <= 0:
                    return action
        return REST


def perform_action(action: str, agent: Agent, ctx: EconomyContext, rng: random.Random) -> ActionOutcome:
    """Dispatch ``action`` to its handler."""
    return ACTION_HANDLERS[action](agent, ctx, rng)
