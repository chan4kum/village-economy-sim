"""Core data models: agents, villages, shocks and the structured per-action event log."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# Action names chosen by agents each day.
WORK = "work_hard"
INNOVATE = "innovate"
REST = "rest"
BLACK_MARKET = "black_market"
STRIKE = "strike"
LOBBY = "lobby"
MIGRATE = "defect_or_migrate"
ACTIONS: tuple[str, ...] = (WORK, INNOVATE, REST, BLACK_MARKET, STRIKE, LOBBY, MIGRATE)

#: Social roles. Socialist villages have workers and cadres; capitalist ones workers,
#: capitalists (firm owners) and landlords (housing owners).
ROLES: tuple[str, ...] = ("worker", "capitalist", "cadre", "landlord")

# Event types emitted by the engine (the UI colour-codes and animates each one).
EVENT_TYPES: tuple[str, ...] = (
    "WORK", "INNOVATE", "REST", "MIGRATE", "TAX", "STIPEND", "BAILOUT", "BONUS", "HUNGER", "BIRTH",
    "DEATH", "SHOCK", "WINNER", "MAYOR",
    # governance
    "LEADER", "PLAN", "COUP", "PURGE", "ELECTION", "LOBBY", "CABINET", "BUDGET", "RATES",
    # living control
    "RATION", "SHORTAGE", "CAPTURE", "RENT", "EVICTION",
    # economy
    "BLACK_MARKET", "CRACKDOWN", "PROFIT", "LOAN", "BANKRUPTCY", "STRIKE", "MONOPOLY",
    # realism add-ons
    "QUOTA", "BUBBLE", "CRASH", "CORRUPTION", "BOYCOTT", "INHERIT", "MEDICAL", "TRADE", "SMUGGLE", "TARIFF",
    "WELFARE",
    # faith, rackets and the deep state
    "WORSHIP", "CHARITY", "CONVERSION", "LAND_GRAB", "MAFIA_BUST", "DEEP_STATE",
    # mindsets, armies and wars
    "ARMY", "WAR",
    # upheaval and expansion
    "MILITANCY", "COUNTER_TERROR", "REVOLUTION", "EXPANSION", "ESPIONAGE",
    "OFFSHORE", "TRADE_WAR",
    "TERRITORY", "MINORITY", "MEDIA",
    "TECH", "GLOBAL_SOUTH", "LABOUR", "INSTITUTION", "SOCIETY", "FREEDOM", "MARRIAGE", "MARKETING", "POLLUTION", "RESOURCE",
    "PAYROLL", "BONDS",
)

#: Maximum number of personal events kept on each agent.
AGENT_HISTORY_LIMIT = 30


@dataclass
class DayEvent:
    """One observable thing that happened during a day.

    Attributes:
        day: Simulation day the event belongs to.
        type: One of :data:`EVENT_TYPES`.
        village: Key of the village where it happened (``"socialist"`` / ``"capitalist"``).
        message: Human-readable description for the action feed.
        agent_id: Agent concerned, if any.
        agent_name: Agent's display name, if any.
        amount: Money involved (income, tax, stipend, bonus ...), if any.
        data: Extra structured fields for animation (e.g. ``from``/``to`` for migration).
    """

    day: int
    type: str
    village: str
    message: str
    agent_id: int | None = None
    agent_name: str | None = None
    amount: float | None = None
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dict, rounding the amount for display."""
        d = asdict(self)
        if d["amount"] is not None:
            d["amount"] = round(d["amount"], 2)
        return d


@dataclass
class Agent:
    """An autonomous villager.

    Health and energy are on a 0-100 scale; ``skill`` multiplies earning power
    (roughly 0.4-3.0). ``history`` holds the agent's most recent personal events.
    """

    id: int
    name: str
    village: str
    age: float
    health: float
    energy: float
    wealth: float
    skill: float
    alive: bool = True
    last_action: str = "idle"
    last_income: float = 0.0
    #: The agent's own words for its latest LLM-made choice ("" when rules decided).
    thought: str = ""
    history: list[dict[str, Any]] = field(default_factory=list)
    born_day: int = 0
    died_day: int | None = None
    death_cause: str | None = None
    last_migration_day: int = -999
    migration_reason: str | None = None
    persona: str = "factory_worker"
    debt: float = 0.0
    loyalty: float = 0.5
    role: str = "worker"
    housed: bool = True
    employer_id: int | None = None
    power: float = 0.0
    crises_survived: int = 0
    office: str | None = None
    institution: str | None = None  # financial institution this agent heads
    shares: float = 0.0
    reputation: float = 1.0
    religion: str = "none"
    devotion: float = 0.0
    nationalism: float = 0.3
    conservatism: float = 0.3
    imperialism: float = 0.3
    competitiveness: float = 0.3
    soldier: bool = False
    mole_for: str | None = None  # village this agent secretly spies for
    left_right: float = 0.0      # economic left (-1) to right (+1)
    epistemic: float = 0.5       # critical thinking: resists propaganda and herd pressure
    resilience: float = 0.5      # social/emotional resilience of identity and support
    spouse_id: int | None = None  # married partner (gender-neutral)
    power_hunger: float = 0.3    # the urge to rule others: drives candidacies and coups
    goal: str = ""               # self-written longer-term goal (LLM brains), carried day to day
    ad_budget: float | None = None  # owner's own daily ad spend (LLM brains); None = rule of thumb
    medical_debt: float = 0.0
    insured: bool = False
    bonds: float = 0.0          # compulsory state bonds held (planned savings drive)
    illness_days: int = 0       # days left of an illness
    suspicion: float = 0.0      # how close counter-intelligence is to a mole (0-1)
    double_agent: bool = False  # a caught mole turned to feed lies back

    def remember(self, event: DayEvent) -> None:
        """Append an event to the agent's personal history, keeping it bounded."""
        self.history.append({
            "day": event.day,
            "type": event.type,
            "message": event.message,
            "amount": None if event.amount is None else round(event.amount, 2),
        })
        if len(self.history) > AGENT_HISTORY_LIMIT:
            del self.history[: len(self.history) - AGENT_HISTORY_LIMIT]

    def to_dict(self, history_items: int = 5) -> dict[str, Any]:
        """Serialise for the API, including only the latest ``history_items`` events."""
        return {
            "id": self.id,
            "name": self.name,
            "village": self.village,
            "persona": self.persona,
            "age": round(self.age, 1),
            "health": round(self.health, 1),
            "energy": round(self.energy, 1),
            "wealth": round(self.wealth, 2),
            "debt": round(self.debt, 2),
            "loyalty": round(self.loyalty, 3),
            "role": self.role,
            "housed": self.housed,
            "employer_id": self.employer_id,
            "power": round(self.power, 1),
            "office": self.office,
            "institution": self.institution,
            "shares": round(self.shares, 3),
            "reputation": round(self.reputation, 2),
            "medical_debt": round(self.medical_debt, 2),
            "insured": self.insured,
            "skill": round(self.skill, 3),
            "alive": self.alive,
            "last_action": self.last_action,
            "last_income": round(self.last_income, 2),
            "thought": self.thought,
            "religion": self.religion,
            "devotion": round(self.devotion, 2),
            "nationalism": round(self.nationalism, 2),
            "conservatism": round(self.conservatism, 2),
            "imperialism": round(self.imperialism, 2),
            "competitiveness": round(self.competitiveness, 2),
            "soldier": self.soldier,
            "mole_for": self.mole_for,
            "left_right": round(self.left_right, 2),
            "epistemic": round(self.epistemic, 2),
            "resilience": round(self.resilience, 2),
            "spouse_id": self.spouse_id,
            "power_hunger": round(self.power_hunger, 2),
            "goal": self.goal,
            "born_day": self.born_day,
            "died_day": self.died_day,
            "death_cause": self.death_cause,
            "history": self.history[-history_items:] if history_items else [],
        }


@dataclass
class Leader:
    """A village's current leader (General Secretary or Mayor)."""

    agent_id: int
    name: str
    title: str
    since: int
    platform: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CentralPlan:
    """A socialist 5-day plan: production quota per worker, fixed food price index, ration size.

    ``food_price`` is a fraction of the market cost of a day's food; ``ration`` is the
    share of each person's daily food need the plan promises.
    """

    quota: float
    food_price: float
    ration: float
    issued_day: int
    expires_day: int

    def to_dict(self) -> dict[str, Any]:
        return {k: round(v, 3) if isinstance(v, float) else v for k, v in asdict(self).items()}


@dataclass
class Village:
    """A village: its residents, treasury and running counters.

    ``policy`` is any object implementing :class:`app.policy.EconomicPolicy`; it is
    typed loosely here so this module has no dependency on the policy layer.
    """

    key: str
    name: str
    ideology: str
    policy: Any
    agents: list[Agent] = field(default_factory=list)
    dead: list[Agent] = field(default_factory=list)
    treasury: float = 0.0
    total_ever: int = 0
    total_deaths: int = 0
    total_births: int = 0
    migrants_in: int = 0
    migrants_out: int = 0
    wins: int = 0
    leader: Leader | None = None
    plan: CentralPlan | None = None
    stability: float = 70.0
    shortage_index: float = 0.0
    shortage_streak: int = 0
    granary: float = 0.0
    rent: float = 0.0
    housing_units: int = 0
    lobby_pressure: float = 0.0
    labor_protection: float = 0.5
    wage_share: float = 0.6
    bank_capital: float = 0.0
    market_price: float = 1.0
    monopoly_id: int | None = None
    cabinet: dict[str, int] = field(default_factory=dict)
    tax_advice: list = field(default_factory=list)  # latest advice from financial institutions
    tax_target: float | None = None
    tax_band: tuple[float, float] = (0.0, 0.95)  # the range ministers may move tax within
    base_tax: float = 0.12                       # centrist mandate; platforms move around it
    market_reform: float = 0.0
    preset: str = "classic"
    inflation: float = 0.0
    interest_rate: float = 0.01
    price_level: float = 1.0
    queue_hours: float = 0.0
    bm_rate: float = 1.0
    reported_output_pc: float = 0.0
    quality: float = 1.0
    asset_price: float = 1.0
    asset_fundamental: float = 1.0
    last_gdp: float = 0.0
    surveillance: float = 0.0
    new_credit: float = 0.0
    boycotted: set[int] = field(default_factory=set)
    houses: dict[str, float] = field(default_factory=dict)  # faith -> funds held by its house of worship
    racket: str | None = None                               # faith whose house runs a conversion racket
    land_mafia: float = 0.0
    deep_state: float = 0.0
    deep_factions: dict[str, float] = field(default_factory=dict)  # who drives the deep state, by weight
    military_fund: float = 0.0
    insurgency: float = 0.0
    cell: str | None = None  # ideology of the active militant cell
    movement: float = 0.0    # revolutionary (market) or reform (planned) pressure
    territory: int = 5       # land parcels; each yields resources
    claim: int = 0           # parcels lost to the rival and still claimed (irredentism)
    nation_type: str = "civic"  # civic (citizenship) or ethnic (faith/ancestry) nationalism
    at_war: bool = False
    trust: float = 0.7          # public trust in institutions and news
    polarisation: float = 0.2
    tech: float = 0.0           # era x science multiplier on military strength
    freedom: float = 0.5        # legal autonomy: rights to move, speak, own (0 closed - 1 open)
    freedom_base: float = 0.5   # the settled level (preset); the leader tightens or relaxes around it
    salary: float = 0.0         # daily public salary the Treasurer set
    payroll: float = 0.0        # paid to public servants today
    agencies: dict[str, int] = field(default_factory=dict)  # institutions the Treasurer founded -> head id
    pollution: float = 0.0      # unpriced externality (0 clean - 1 choking)
    reserves: float = 0.0       # stockpile of strategic resources
    resource_need: float = 0.0  # units the economy burnt (wanted) yesterday
    resource_shortfall: float = 0.0  # share of that need left unmet (cuts income)
    theory: dict = field(default_factory=lambda: {"surplus_value": 0.0, "calculation_gap": 0.0})
    counters: dict[str, int] = field(default_factory=dict)

    def bump(self, key: str, n: int = 1) -> None:
        """Increment a running counter (evictions, strikes, coups, ...)."""
        self.counters[key] = self.counters.get(key, 0) + n

    @property
    def tax_rate(self) -> float:
        """Current tax rate, owned by the policy."""
        return float(self.policy.tax_rate)

    def alive_agents(self) -> list[Agent]:
        """Residents who are still alive."""
        return [a for a in self.agents if a.alive]


@dataclass
class ShockState:
    """An external economic shock currently affecting both villages."""

    active: bool = False
    kind: str = ""
    days_left: int = 0
    cost_multiplier: float = 1.0
    income_multiplier: float = 1.0
    started_day: int = 0

    def to_dict(self) -> dict[str, Any]:
        """JSON-serialisable view."""
        return asdict(self)


SHOCK_KINDS: dict[str, dict[str, float]] = {
    "drought": {"cost_multiplier": 1.7, "income_multiplier": 0.85},
    "recession": {"cost_multiplier": 1.15, "income_multiplier": 0.55},
}
