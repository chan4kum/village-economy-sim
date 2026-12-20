"""Pluggable end-of-day economic rules, plus the "Mayor" hook.

A policy only sees a :class:`~app.models.Village`, the day's gross incomes and a
:class:`PolicyContext`; it moves money and returns :class:`~app.models.DayEvent`
objects. The engine never inspects policy internals, so new policies (or an
LLM-driven "AI Mayor" that tunes them) plug in without touching ``engine.py``.

To add a policy: subclass :class:`EconomicPolicy`, implement ``redistribute``
and call :func:`register_policy`. To add a mayor: implement :class:`Mayor` and
pass it to ``Simulation(mayors={"socialist": MyMayor()})``.
"""

from __future__ import annotations

import random
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Protocol

from .models import STRIKE, Agent, DayEvent, Village

# Free-market parameters.
BANK_LOAN = 60.0          # size of one bank loan
LOAN_TRIGGER = 40.0       # firms below this cash ask for credit
FIRM_FIXED_COST = 4.0     # daily overhead of running a firm
FIRM_CAPACITY = 6         # workers per firm
CAPITALIST_WEALTH = 150.0 # a worker this rich founds a firm
STRIKE_SHARE = 0.25       # share of workers needed for a strike to bite
MONOPOLY_SHARE = 0.6      # output share that gives pricing power
MONOPOLY_MARKUP = 1.3
SHELTER_SHARE = 0.3       # share of monopoly profit hidden off-ledger
EXPANSION_RATE = 0.02     # below this interest rate, healthy firms borrow to expand
NEUTRAL_RATE = 0.01
BUBBLE_WARN_RATIO = 1.4
BUBBLE_CRASH_RATIO = 1.8
INVEST_THRESHOLD = 300.0  # cash above this is put into shares


def _clamp(x: float, lo: float, hi: float) -> float:
    return min(hi, max(lo, x))


@dataclass
class PolicyContext:
    """Facts the policy needs at the end of a day."""

    day: int
    living_cost: float  # already includes any shock multiplier


class EconomicPolicy(ABC):
    """Base class: flat income tax into the treasury, then a subclass-specific redistribution."""

    key: str = "base"
    label: str = "Base policy"
    #: Whether residents can count on stipends/bailouts (agents use this to decide).
    safety_net: bool = False

    def __init__(self, tax_rate: float) -> None:
        self._tax_rate = 0.0
        self.tax_rate = tax_rate
        self.last_stipend_per_capita = 0.0
        #: Profit hidden from the taxman today, per agent id (tax avoidance).
        self.last_sheltered: dict[int, float] = {}
        #: Revenue by tax kind on the last day (e.g. income, vat, enterprise, turnover).
        self.last_breakdown: dict[str, float] = {}

    @property
    def tax_rate(self) -> float:
        """Flat tax on each agent's gross daily income, in [0, 1]."""
        return self._tax_rate

    @tax_rate.setter
    def tax_rate(self, value: float) -> None:
        self._tax_rate = min(1.0, max(0.0, float(value)))

    def expected_stipend(self) -> float:
        """Per-capita transfer residents received yesterday (agents expect the same today)."""
        return self.last_stipend_per_capita

    def income_tax(self, income: float, living_cost: float) -> float:
        """Tax owed on one day's income. Default: flat ``tax_rate``."""
        return max(0.0, income) * self.tax_rate

    def consumption_tax(self, living_cost: float) -> float:
        """Tax embedded in each resident's daily spending. Default: none."""
        return 0.0

    #: Tax kinds this system levies (shown even on days they raise nothing).
    tax_kinds: tuple[str, ...] = ("income", "vat")

    def taxes_on(self, agent: Agent, income: float, living_cost: float) -> list[tuple[str, float]]:
        """What one resident owes today, by kind. Default: income tax plus a consumption tax."""
        return [("income", self.income_tax(income, living_cost)), ("vat", self.consumption_tax(living_cost))]

    def collect_taxes(self, village: Village, incomes: dict[int, float], ctx: PolicyContext) -> tuple[float, list[DayEvent]]:
        """Collect each kind of tax into the treasury. Returns (revenue, events)."""
        events: list[DayEvent] = []
        self.last_breakdown = {k: 0.0 for k in self.tax_kinds}
        for agent in village.alive_agents():
            income = incomes.get(agent.id, 0.0) - self.last_sheltered.get(agent.id, 0.0)
            for kind, tax in self.taxes_on(agent, income, ctx.living_cost):
                if kind == "deferred":  # untaxed today: recorded, not collected
                    self.last_breakdown[kind] = self.last_breakdown.get(kind, 0.0) + tax
                    continue
                if kind in ("vat", "turnover"):
                    tax = min(max(0.0, agent.wealth), tax)
                if tax <= 0.005:
                    continue
                agent.wealth -= tax
                village.treasury += tax
                self.last_breakdown[kind] = self.last_breakdown.get(kind, 0.0) + tax
                events.append(DayEvent(ctx.day, "TAX", village.key, f"{agent.name} paid ${tax:.1f} {self.tax_label(kind)}",
                                       agent.id, agent.name, tax, {"kind": kind}))
        return sum(x for k, x in self.last_breakdown.items() if k != "deferred"), events

    def tax_label(self, kind: str) -> str:
        return {"income": "income tax", "vat": "VAT", "enterprise": "to the plan (enterprise levy)",
                "capital": "capital-gains/profit tax",
                "turnover": "turnover tax (hidden in state prices)"}.get(kind, "tax")

    @abstractmethod
    def redistribute(self, village: Village, incomes: dict[int, float], revenue: float,
                     ctx: PolicyContext) -> list[DayEvent]:
        """Move treasury money back to residents according to the policy's rules."""

    def settle(self, village: Village, outputs: dict[int, float], actions: dict[int, str], ctx: PolicyContext,
               rng: random.Random) -> tuple[dict[int, float], list[DayEvent]]:
        """Turn each agent's gross output into income. Default: everyone keeps their own output."""
        return {a.id: outputs.get(a.id, 0.0) for a in village.alive_agents()}, []

    def apply_end_of_day(self, village: Village, incomes: dict[int, float], ctx: PolicyContext) -> list[DayEvent]:
        """Run the full end-of-day policy: taxes, then redistribution."""
        revenue, events = self.collect_taxes(village, incomes, ctx)
        events.extend(self.redistribute(village, incomes, revenue, ctx))
        return events

    def describe(self) -> dict[str, Any]:
        """Parameters for the API/UI."""
        return {"key": self.key, "label": self.label, "tax_rate": round(self.tax_rate, 3),
                "safety_net": self.safety_net}


class SocialistPolicy(EconomicPolicy):
    """Command economy: the state takes the quota share of all output from its factories,
    pays equal state wages (stipends) regardless of individual output, and bails out
    anyone who cannot cover living costs (soft budget constraint)."""

    key = "socialist"
    label = "Command economy: state wages + soft budget"
    safety_net = True

    tax_kinds = ("enterprise", "income", "turnover")

    def __init__(self, tax_rate: float = 0.70, stipend_share: float = 0.9, bailout_target: float = 1.2,
                 turnover: float = 0.15, personal_tax: float = 0.08) -> None:
        super().__init__(tax_rate)
        self.personal_tax = personal_tax  # small flat personal tax on the wage left after the levy
        self.turnover = turnover  # markup on state-priced goods, as a share of a day's living cost
        self.stipend_share = stipend_share  # share of today's revenue paid out as equal stipends
        self.bailout_target = bailout_target  # top struggling agents up to this many days of living cost

    def redistribute(self, village: Village, incomes: dict[int, float], revenue: float,
                     ctx: PolicyContext) -> list[DayEvent]:
        events: list[DayEvent] = []
        alive = village.alive_agents()
        if not alive:
            return events
        pool = min(village.treasury, revenue * self.stipend_share)
        share = pool / len(alive)
        self.last_stipend_per_capita = share
        if share > 0.005:
            for agent in alive:
                agent.wealth += share
                village.treasury -= share
                events.append(DayEvent(ctx.day, "STIPEND", village.key,
                                       f"{agent.name} received a ${share:.1f} equal stipend",
                                       agent.id, agent.name, share))
        target = ctx.living_cost * self.bailout_target
        for agent in sorted(alive, key=lambda a: a.wealth):
            if agent.wealth >= ctx.living_cost:
                break
            need = min(target - agent.wealth, village.treasury)
            if need <= 0.005:
                events.append(DayEvent(ctx.day, "BAILOUT", village.key,
                                       f"Treasury empty: no bailout for {agent.name}",
                                       agent.id, agent.name, 0.0, {"failed": True}))
                continue
            agent.wealth += need
            village.treasury -= need
            events.append(DayEvent(ctx.day, "BAILOUT", village.key,
                                   f"{agent.name} was bailed out with ${need:.1f}",
                                   agent.id, agent.name, need))
        return events

    def taxes_on(self, agent: Agent, income: float, living_cost: float) -> list[tuple[str, float]]:
        """The levy is withheld at the enterprise, a small personal tax on what is left, and a
        turnover tax hidden in state prices (the state sets prices above cost and keeps the gap)."""
        levy = max(0.0, income) * self.tax_rate
        return [("enterprise", levy), ("income", (max(0.0, income) - levy) * self.personal_tax),
                ("turnover", self.turnover * living_cost)]

    def describe(self) -> dict[str, Any]:
        return {**super().describe(), "stipend_share": self.stipend_share, "bailout_target": self.bailout_target,
                "tax_system": f"the plan withholds {self.tax_rate:.0%} of output at the enterprise, a "
                              f"{self.turnover:.0%} turnover tax is hidden in state prices, and a "
                              + (f"{self.personal_tax:.0%} flat personal income tax" if self.personal_tax
                                 else "personal income tax is abolished")}


class CapitalistPolicy(EconomicPolicy):
    """Free market: capitalists own firms and hire workers at the market wage share,
    borrow from the village bank, go bankrupt when they cannot repay, face strikes, and
    can gain monopoly pricing power. Low tax; top earners win a market bonus."""

    key = "capitalist"
    label = "Free market: firms, wages, credit"
    safety_net = False

    def __init__(self, tax_rate: float = 0.10, top_n: int = 2, bonus_share: float = 0.6,
                 reserve_share: float = 0.05, skill_boost: float = 0.05, welfare: float = 0.0,
                 vat: float = 0.05, top_band: float = 4.0, capital_discount: float = 0.6,
                 deferral: float = 0.3) -> None:
        super().__init__(tax_rate)
        self.capital_discount = capital_discount  # capital income pays this share of the base rate
        self.deferral = deferral  # share of owners' gains left unrealised (borrowing against holdings)
        self.vat = vat            # sales tax on daily spending
        self.top_band = top_band  # income above this many days of living cost pays the top rate
        if not 0.0 <= welfare <= 1.0:
            raise ValueError(f"welfare must be in [0, 1], got {welfare}")
        self.welfare = welfare  # share of each poor agent's gap to a day's living cost the treasury tops up
        self.top_n = top_n
        self.bonus_share = bonus_share  # share of today's revenue paid as bonuses
        self.reserve_share = reserve_share  # plus this share of the standing treasury
        self.skill_boost = skill_boost

    @property
    def top_rate(self) -> float:
        """Marginal rate on the top band: double the base rate, capped at 95%."""
        return min(0.95, 2 * self.tax_rate)

    def income_tax(self, income: float, living_cost: float) -> float:
        """Progressive: a day's living cost is tax-free, the middle band pays ``tax_rate``, the top band ``top_rate``."""
        allowance, top = living_cost, self.top_band * living_cost
        middle = max(0.0, min(income, top) - allowance)
        return middle * self.tax_rate + max(0.0, income - top) * self.top_rate

    def consumption_tax(self, living_cost: float) -> float:
        """VAT on what each resident spends to live."""
        return self.vat * living_cost

    tax_kinds = ("income", "capital", "vat")

    @property
    def capital_rate(self) -> float:
        """Flat, preferential rate on profits and rents."""
        return self.tax_rate * self.capital_discount

    def taxes_on(self, agent: Agent, income: float, living_cost: float) -> list[tuple[str, float]]:
        """Wages pay the progressive schedule; owners' profits and rents pay the lower capital rate,
        and part of them is never realised this year, so it is not taxed at all."""
        vat = ("vat", self.consumption_tax(living_cost))
        if agent.role in ("capitalist", "landlord") and income > 0:
            deferred = income * self.deferral
            return [("capital", (income - deferred) * self.capital_rate), ("deferred", deferred), vat]
        return [("income", self.income_tax(income, living_cost)), vat]


    def redistribute(self, village: Village, incomes: dict[int, float], revenue: float,
                     ctx: PolicyContext) -> list[DayEvent]:
        events: list[DayEvent] = []
        self.last_stipend_per_capita = 0.0
        if self.welfare:
            events.extend(self._welfare(village, ctx))
        earners = sorted((a for a in village.alive_agents() if incomes.get(a.id, 0.0) > 0),
                         key=lambda a: incomes[a.id], reverse=True)[: self.top_n]
        if not earners:
            return events
        pool = min(village.treasury, revenue * self.bonus_share + village.treasury * self.reserve_share)
        total = sum(incomes[a.id] for a in earners)
        for rank, agent in enumerate(earners, start=1):
            bonus = pool * incomes[agent.id] / total
            agent.wealth += bonus
            village.treasury -= bonus
            agent.skill += self.skill_boost
            events.append(DayEvent(ctx.day, "BONUS", village.key,
                                   f"#{rank} earner {agent.name} won a ${bonus:.1f} market bonus (+{self.skill_boost} skill)",
                                   agent.id, agent.name, bonus, {"rank": rank, "skill_boost": self.skill_boost}))
        return events

    def _welfare(self, village: Village, ctx: PolicyContext) -> list[DayEvent]:
        """Nordic-style safety net: top up the poor toward one day's living cost."""
        floor = ctx.living_cost * village.price_level + village.rent
        paid, helped = 0.0, 0
        for a in village.alive_agents():
            gap = floor - a.wealth
            grant = min(max(0.0, gap) * self.welfare, village.treasury)
            if grant > 0.01:
                a.wealth += grant
                village.treasury -= grant
                paid += grant
                helped += 1
        if not helped:
            return []
        self.last_stipend_per_capita = paid / max(1, len(village.alive_agents()))
        return [DayEvent(ctx.day, "WELFARE", village.key,
                         f"Welfare state paid ${paid:.0f} to {helped} low-income residents", amount=paid,
                         data={"helped": helped, "welfare": self.welfare})]

    def describe(self) -> dict[str, Any]:
        return {**super().describe(), "top_n": self.top_n, "bonus_share": self.bonus_share, "welfare": self.welfare,
                "tax_system": f"progressive tax on wages: first day's living cost tax-free, {self.tax_rate:.0%} middle "
                              f"band, {self.top_rate:.0%} top band; profits and rents pay a flat {self.capital_rate:.0%} "
                              f"with {self.deferral:.0%} deferred; plus {self.vat:.0%} VAT on spending"}

    # ------------------------------------------------------------ market settle
    def settle(self, village: Village, outputs: dict[int, float], actions: dict[int, str], ctx: PolicyContext,
               rng: random.Random) -> tuple[dict[int, float], list[DayEvent]]:
        """Firms pay wages, keep profit, borrow, go bankrupt; strikes and monopolies happen here."""
        events: list[DayEvent] = []
        alive = village.alive_agents()
        for a in alive:  # class mobility: a rich worker founds a firm
            if a.role == "worker" and a.wealth >= CAPITALIST_WEALTH:
                a.role, a.employer_id = "capitalist", None
                village.bump("new_firms")
        firms = sorted((a for a in alive if a.role == "capitalist"), key=lambda a: a.id)
        firm_ids = {f.id for f in firms}
        workers = [a for a in alive if a.role == "worker"]
        load = {f.id: 0 for f in firms}
        for w in workers:
            if w.employer_id in firm_ids:
                load[w.employer_id] += 1
            else:
                w.employer_id = None
        for w in sorted((w for w in workers if w.employer_id is None), key=lambda w: -w.skill):
            open_firms = [f for f in firms if load[f.id] < FIRM_CAPACITY]
            if open_firms:
                f = min(open_firms, key=lambda f: (load[f.id], f.id))
                w.employer_id = f.id
                load[f.id] += 1

        strikers = [w for w in workers if actions.get(w.id) == STRIKE]
        if strikers:
            success = len(strikers) >= max(2, STRIKE_SHARE * len(workers))
            before = village.wage_share
            if success:
                village.wage_share = min(0.85, village.wage_share + 0.05)
                village.bump("strikes")
            events.append(DayEvent(ctx.day, "STRIKE", village.key,
                                   f"STRIKE! {len(strikers)} workers walked out; wage share {before:.0%} -> "
                                   f"{village.wage_share:.0%}" if success
                                   else f"{len(strikers)} striker(s) failed to rally support",
                                   data={"success": success, "strikers": [w.id for w in strikers],
                                         "wage_before": before, "wage_after": village.wage_share}))
        wage_share = max(village.wage_share, 0.4 + 0.4 * village.labor_protection)
        price, sticky_wage = village.price_level, village.price_level ** 0.6  # wages lag prices
        for f in firms:  # a boycotted firm loses a worker a day
            if f.id in village.boycotted:
                quitter = next((w for w in workers if w.employer_id == f.id), None)
                if quitter:
                    quitter.employer_id = None
                    load[f.id] -= 1
        village.new_credit = 0.0
        self.last_sheltered = {}

        incomes = {a.id: 0.0 for a in alive}
        gross = {f.id: 0.0 for f in firms}
        wages = {f.id: 0.0 for f in firms}
        for a in alive:
            out = outputs.get(a.id, 0.0)
            if a.role == "worker" and a.employer_id in gross:
                pay = wage_share * out * sticky_wage
                if out > 0:  # statutory minimum wage for a day's work
                    pay = max(pay, minimum_wage(village, ctx.living_cost))
                incomes[a.id] += pay
                gross[a.employer_id] += out * price * (0.8 if a.employer_id in village.boycotted else 1.0)
                wages[a.employer_id] += pay
            else:
                incomes[a.id] += out * sticky_wage  # owners, landlords and the unemployed work for themselves

        total = sum(gross.values())
        leader = max(firms, key=lambda f: gross[f.id], default=None)
        monopoly = leader.id if leader and total > 0 and gross[leader.id] / total > MONOPOLY_SHARE else None
        if monopoly is not None and monopoly != village.monopoly_id:
            village.bump("monopolies")
            events.append(DayEvent(ctx.day, "MONOPOLY", village.key,
                                   f"{leader.name}'s firm controls {gross[leader.id] / total:.0%} of output: monopoly pricing",
                                   leader.id, leader.name, None, {"share": round(gross[leader.id] / total, 3)}))
        village.monopoly_id = monopoly
        village.market_price = village.price_level * (1.2 if monopoly is not None else 1.0)

        for f in firms:
            markup = MONOPOLY_MARKUP if f.id == monopoly else 1.0
            interest = village.interest_rate * f.debt
            village.bank_capital += interest
            profit = (gross[f.id] - wages[f.id]) * markup - FIRM_FIXED_COST * price - interest
            incomes[f.id] += profit
            if f.id == monopoly and profit > 0:
                hidden = SHELTER_SHARE * profit
                self.last_sheltered[f.id] = hidden
                events.append(DayEvent(ctx.day, "CORRUPTION", village.key,
                                       f"{f.name} shelters ${hidden:.0f} of monopoly profit off-ledger",
                                       f.id, f.name, hidden, {"kind": "tax_shelter"}))
                if ctx.day % 7 == 0 and f.wealth > 20 and village.labor_protection > 0.1:
                    f.wealth -= 20
                    village.labor_protection = max(0.1, village.labor_protection - 0.05)
                    events.append(DayEvent(ctx.day, "CORRUPTION", village.key,
                                           f"{f.name}'s money blocks the wage-floor bill (labour protection "
                                           f"{village.labor_protection:.0%})", f.id, f.name, 20.0,
                                           {"kind": "regulatory_capture"}))
            if load[f.id] or profit:
                events.append(DayEvent(ctx.day, "PROFIT", village.key,
                                       f"{f.name}'s firm: ${gross[f.id]:.0f} output, ${wages[f.id]:.0f} wages, "
                                       f"profit ${profit:.0f}", f.id, f.name, profit,
                                       {"employees": load[f.id], "wages": round(wages[f.id], 2)}))
            projected = f.wealth + incomes[f.id]
            if projected < 0 and f.debt > 0:
                laid_off = [w.id for w in workers if w.employer_id == f.id]
                for w in workers:
                    if w.employer_id == f.id:
                        w.employer_id = None
                written_off = f.debt
                f.debt, f.role, f.employer_id = 0.0, "worker", None
                incomes[f.id] = -f.wealth
                village.bump("bankruptcies")
                events.append(DayEvent(ctx.day, "BANKRUPTCY", village.key,
                                       f"{f.name}'s firm went BANKRUPT (${written_off:.0f} debt written off, "
                                       f"{len(laid_off)} laid off)", f.id, f.name, written_off,
                                       {"laid_off": laid_off}))
                continue
            if projected < 0:
                incomes[f.id] = -f.wealth  # losses wipe out the owner's cash but not more
            if projected < LOAN_TRIGGER and load[f.id] and village.bank_capital >= BANK_LOAN \
                    and f.debt < 3 * BANK_LOAN:
                f.debt += BANK_LOAN
                f.wealth += BANK_LOAN
                village.bank_capital -= BANK_LOAN
                village.new_credit += BANK_LOAN
                village.bump("loans")
                events.append(DayEvent(ctx.day, "LOAN", village.key,
                                       f"The bank lent {f.name} ${BANK_LOAN:.0f} (debt ${f.debt:.0f})",
                                       f.id, f.name, BANK_LOAN, {"kind": "loan", "debt": f.debt}))
            elif (village.interest_rate < EXPANSION_RATE and f.debt == 0 and LOAN_TRIGGER <= projected < 400
                  and village.bank_capital >= BANK_LOAN):
                f.debt += BANK_LOAN
                f.wealth += BANK_LOAN
                village.bank_capital -= BANK_LOAN
                village.new_credit += BANK_LOAN
                village.bump("loans")
                events.append(DayEvent(ctx.day, "LOAN", village.key,
                                       f"Cheap credit: {f.name} borrows ${BANK_LOAN:.0f} to expand "
                                       f"(rate {village.interest_rate:.1%})", f.id, f.name, BANK_LOAN,
                                       {"kind": "expansion", "debt": f.debt}))
            elif f.debt and projected > 2 * f.debt + 80:
                repaid = f.debt
                f.wealth -= repaid
                village.bank_capital += repaid
                f.debt = 0.0
                events.append(DayEvent(ctx.day, "LOAN", village.key, f"{f.name} repaid ${repaid:.0f} to the bank",
                                       f.id, f.name, repaid, {"kind": "repay"}))
        return incomes, events


POLICY_REGISTRY: dict[str, type[EconomicPolicy]] = {
    SocialistPolicy.key: SocialistPolicy,
    CapitalistPolicy.key: CapitalistPolicy,
}


def register_policy(cls: type[EconomicPolicy]) -> type[EconomicPolicy]:
    """Register a policy class under its ``key`` (usable as a decorator)."""
    POLICY_REGISTRY[cls.key] = cls
    return cls


def make_policy(key: str, **kwargs: Any) -> EconomicPolicy:
    """Instantiate a registered policy by key."""
    return POLICY_REGISTRY[key](**kwargs)


# --------------------------------------------------------------------------- #
# Mayor hook (where an LLM "AI Mayor" plugs in)
# --------------------------------------------------------------------------- #
class Mayor(Protocol):
    """Called by the engine before each day with yesterday's metrics.

    Return ``None`` to change nothing, or a dict of policy attributes to set,
    e.g. ``{"tax_rate": 0.55}``. An LLM-backed mayor would build a prompt from
    ``metrics``, ask the model, and return the parsed decision.
    """

    def advise(self, village: Village, metrics: dict[str, Any], day: int) -> dict[str, float] | None:
        ...


class NoOpMayor:
    """Default mayor: never changes the policy."""

    def advise(self, village: Village, metrics: dict[str, Any], day: int) -> dict[str, float] | None:
        return None


class RuleBasedMayor:
    """Example mayor: nudges tax down when the treasury is flush, up when it is nearly empty."""

    def __init__(self, step: float = 0.05, low: float = 50.0, high: float = 800.0) -> None:
        self.step, self.low, self.high = step, low, high

    def advise(self, village: Village, metrics: dict[str, Any], day: int) -> dict[str, float] | None:
        if village.treasury > self.high:
            return {"tax_rate": village.tax_rate - self.step}
        if village.treasury < self.low and village.policy.safety_net:
            return {"tax_rate": village.tax_rate + self.step}
        return None


def apply_mayor_decision(village: Village, decision: dict[str, float] | None) -> list[str]:
    """Apply a mayor's decision to the village's policy, ignoring unknown attributes.

    Returns the attribute names that were changed.
    """
    changed: list[str] = []
    for attr, value in (decision or {}).items():
        if attr.startswith("_") or not hasattr(village.policy, attr):
            continue
        setattr(village.policy, attr, value)
        changed.append(attr)
    return changed


def minimum_wage(village: Village, living_cost: float) -> float:
    """The wage floor labour law guarantees: a share of food plus rent, set by labour protection."""
    return (living_cost * village.price_level + village.rent) * (0.6 + 0.6 * village.labor_protection)


# --------------------------------------------------------------------------- #
# Prices: floating (market) vs repressed (command)
# --------------------------------------------------------------------------- #
def update_inflation(village: Village, new_credit: float, gdp: float, employment: float) -> None:
    """Credit growth and tight labour markets push prices up; rates above neutral pull them down.

    ``inflation`` is a monthly rate; the price level compounds it daily.
    """
    pressure = 0.3 * new_credit / max(gdp, 1.0) + 0.5 * (employment - 0.9) - 2.0 * (village.interest_rate - NEUTRAL_RATE)
    village.inflation = _clamp(0.85 * village.inflation + 0.15 * pressure, -0.03, 0.25)
    village.price_level = max(0.5, village.price_level * (1 + village.inflation / 30))
    village.market_price = village.price_level * (1.2 if village.monopoly_id is not None else 1.0)


def repressed_inflation(village: Village, avg_wealth: float, cost: float) -> None:
    """Fixed official prices: excess money shows up as queues and a black-market premium, not inflation."""
    village.inflation = 0.0
    overhang = min(4.0, max(0.0, avg_wealth / (cost * 10) - 1))  # savings with nothing to buy
    village.queue_hours = round(8 * village.shortage_index + (1.5 * overhang if village.shortage_index > 0 else 0), 2)
    village.bm_rate = round(1 + 2 * village.shortage_index + 0.25 * overhang, 3)


def pad_quota(village: Village, actual_pc: float, day: int) -> DayEvent | None:
    """Goodhart's law: managers who miss quota inflate the books and rush defective goods."""
    plan = village.plan
    if plan is None or actual_pc >= plan.quota:
        village.reported_output_pc, village.quality = actual_pc, 1.0
        return None
    gap = (plan.quota - actual_pc) / plan.quota
    village.reported_output_pc = min(plan.quota, actual_pc * (1.2 + 0.6 * gap))
    village.quality = max(0.5, 1 - 0.5 * gap)
    village.bump("padded_reports")
    return DayEvent(day, "QUOTA", village.key,
                    f"Fake ledger: factories report ${village.reported_output_pc:.0f}/worker vs real ${actual_pc:.0f} "
                    f"(quota ${plan.quota:.0f}); {1 - village.quality:.0%} of goods defective",
                    data={"actual": round(actual_pc, 2), "reported": round(village.reported_output_pc, 2),
                          "quality": round(village.quality, 3)})


# --------------------------------------------------------------------------- #
# Speculation and asset bubbles (market)
# --------------------------------------------------------------------------- #
def update_assets(village: Village, gdp: float, day: int) -> list[DayEvent]:
    """Rich agents buy shares; optimism inflates prices past fundamentals; missed profits burst them."""
    events: list[DayEvent] = []
    growth = (gdp - village.last_gdp) / max(village.last_gdp, 1.0) if village.last_gdp else 0.0
    village.last_gdp = gdp
    village.asset_fundamental = max(0.2, village.asset_fundamental * (1 + 0.5 * growth))
    alive = village.alive_agents()
    firms = [a for a in alive if a.role == "capitalist"]
    for a in alive:
        if a.wealth > INVEST_THRESHOLD:
            spend = 0.1 * (a.wealth - INVEST_THRESHOLD)
            a.wealth -= spend
            a.shares += spend / village.asset_price
            for f in firms:  # the money funds the firms that issued the shares
                f.wealth += spend / len(firms)
        elif a.shares and a.wealth < 20:  # sell to raise cash
            a.wealth += a.shares * village.asset_price
            a.shares = 0.0
    village.asset_price *= 1 + 0.01 + 0.8 * max(0.0, growth)
    ratio = village.asset_price / village.asset_fundamental
    if ratio > BUBBLE_CRASH_RATIO and growth < 0 or ratio > 3.0:
        old = village.asset_price
        village.asset_price = village.asset_fundamental * 0.9
        loss = sum(a.shares for a in alive) * (old - village.asset_price)
        village.bump("crashes")
        events.append(DayEvent(day, "CRASH", village.key,
                               f"CRASH! Share prices fall {1 - village.asset_price / old:.0%}; ${loss:.0f} of paper wealth gone",
                               amount=loss, data={"ratio": round(ratio, 2)}))
    elif ratio > BUBBLE_WARN_RATIO and day % 5 == 0:
        events.append(DayEvent(day, "BUBBLE", village.key,
                               f"Bubble warning: shares trade at {ratio:.1f}x earnings", data={"ratio": round(ratio, 2)}))
    return events


# --------------------------------------------------------------------------- #
# Reputation, boycotts (market)
# --------------------------------------------------------------------------- #
def update_reputation(village: Village, day_events: list[DayEvent], day: int) -> list[DayEvent]:
    """Wages, evictions and bankruptcies move owners' public reputation; bad names get boycotted."""
    events: list[DayEvent] = []
    evictions = sum(1 for e in day_events if e.type == "EVICTION" and e.village == village.key)
    landlords = [a for a in village.alive_agents() if a.role == "landlord"]
    for a in village.alive_agents():
        if a.role not in ("capitalist", "landlord"):
            a.reputation = min(1.0, a.reputation + 0.01)
            continue
        delta = 0.01
        if a.role == "landlord" and landlords:
            delta -= 0.03 * evictions / len(landlords)
        if a.role == "capitalist":
            delta += 0.05 * (village.wage_share - 0.6) - (0.02 if a.id == village.monopoly_id else 0.0)
        a.reputation = _clamp(a.reputation + delta, 0.0, 1.0)
        if a.reputation < 0.3 and a.id not in village.boycotted:
            village.boycotted.add(a.id)
            village.bump("boycotts")
            events.append(DayEvent(day, "BOYCOTT", village.key,
                                   f"Boycott! {a.name}'s reputation hits {a.reputation:.0%}: customers and workers walk",
                                   a.id, a.name, None, {"reputation": round(a.reputation, 2)}))
        elif a.reputation > 0.4:
            village.boycotted.discard(a.id)
    return events
