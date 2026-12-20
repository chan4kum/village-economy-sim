"""Living control: how people are fed, housed and allowed to move.

* :class:`StateLiving` (socialist): assigned state housing; food comes as rations at
  a fixed low price from the planned output. When the plan under-produces, ration
  queues form (``SHORTAGE``) and only black-market traders make up the gap. The
  border is closed: defectors risk capture by guards.
* :class:`MarketLiving` (capitalist): landlords own the housing and charge a rent
  that climbs as housing gets scarce; tenants who cannot pay are evicted and decay
  while homeless. The border is open to anyone who can buy a ticket.
"""

from __future__ import annotations

import random

from .metrics import shortage_index
from .models import Agent, CentralPlan, DayEvent, Village

FOOD_FACTOR = 1.0    # planned output that ends up as food ($ of food per $ of output)
HOMELESS_DECAY = 5.0
IMPORT_BUDGET = 0.3  # share of the treasury the state may spend on grain imports per day
SICK_HEALTH = 60.0
CLINIC_HEAL = 12.0
TREATMENT_COST = 25.0
INSURED_WEALTH = 300.0  # private insurance is affordable above this
PREMIUM = 1.0
MEDICAL_BANKRUPTCY = 150.0


class StateLiving:
    """Rations, assigned housing and a guarded border."""

    system = "state"
    border_closed = True

    def __init__(self, capture_chance: float = 0.45) -> None:
        self.capture_chance = capture_chance

    def setup(self, village: Village) -> None:
        for a in village.alive_agents():
            a.housed = True

    def upkeep(self, village: Village, day: int, cost: float, total_output: float,
               fed_ids: set[int]) -> tuple[dict[int, float], list[DayEvent]]:
        """Hand out rations. Returns (unmet food need in $ per agent, events)."""
        residents = village.alive_agents()
        if not residents:
            return {}, []
        plan = village.plan or CentralPlan(quota=1e9, food_price=0.5, ration=1.0, issued_day=day, expires_day=day)
        n = len(residents)
        produced = min(total_output, plan.quota * n) * FOOD_FACTOR * village.quality  # defective goods feed nobody
        demand = n * cost * plan.ration
        supply = produced + village.granary
        imports = min(max(0.0, demand - supply), village.treasury * IMPORT_BUDGET)
        village.treasury -= imports
        supply += imports
        village.granary = min(3 * demand, max(0.0, supply - demand))
        village.shortage_index = shortage_index(min(supply, demand), demand)
        village.shortage_streak = village.shortage_streak + 1 if village.shortage_index > 0.05 else 0
        ration_value = cost * plan.ration * (1 - village.shortage_index)
        unmet: dict[int, float] = {}
        subsidy = 0.0
        bm_rate = max(village.bm_rate, 1.0 + 2.0 * village.shortage_index)  # black-market price vs official cost
        bm_bought = 0.0
        content = village.shortage_index < 0.05
        for a in residents:
            a.housed = True
            a.loyalty = min(1.0, max(0.0, a.loyalty + (0.01 if content else -0.01 * village.shortage_index)))
            due = plan.food_price * cost * ration_value / cost if cost else 0.0
            paid = min(a.wealth, due)
            a.wealth -= paid
            shortfall_cash = due - paid
            covered = min(shortfall_cash, village.treasury)  # soft budget constraint
            village.treasury -= covered
            subsidy += covered
            gap = max(0.0, cost - ration_value + (shortfall_cash - covered) / max(plan.food_price, 1e-9))
            if a.id in fed_ids:
                gap = 0.0
            elif gap > 0 and a.wealth > 0:  # buy the rest under the counter at the black-market rate
                bought = min(gap, a.wealth / bm_rate)
                a.wealth -= bought * bm_rate
                bm_bought += bought * bm_rate
                gap -= bought
            unmet[a.id] = gap
        events = [DayEvent(day, "RATION", village.key,
                           f"Ration queue: {n} served {1 - village.shortage_index:.0%} of the plan ration"
                           + (f" (state covered ${subsidy:.0f})" if subsidy else ""),
                           amount=ration_value * n,
                           data={"served": [a.id for a in residents], "shortage_index": round(village.shortage_index, 3),
                                 "ration_value": round(ration_value, 2), "subsidy": round(subsidy, 2),
                                 "imports": round(imports, 2), "granary": round(village.granary, 2),
                                 "black_market_rate": round(bm_rate, 2), "black_market_food": round(bm_bought, 2)})]
        if village.shortage_index > 0.05:
            village.bump("shortage_days")
            events.append(DayEvent(day, "SHORTAGE", village.key,
                                   f"SHORTAGE: shelves {village.shortage_index:.0%} empty, day {village.shortage_streak} "
                                   f"of queues (plan quota ${plan.quota:.0f}/worker)",
                                   data={"shortage_index": round(village.shortage_index, 3),
                                         "streak": village.shortage_streak}))
        return unmet, events

    def care(self, village: Village, day: int, rng: random.Random) -> list[DayEvent]:
        """Universal free clinics; shortages of medicine and staff stretch the waitlist."""
        sick = [a for a in village.alive_agents() if a.health < SICK_HEALTH]
        if not sick:
            return []
        heal = CLINIC_HEAL * (1 - 0.6 * village.shortage_index)
        for a in sick:
            a.health = min(100.0, a.health + heal)
        waitlist = round(len(sick) * village.shortage_index)
        return [DayEvent(day, "MEDICAL", village.key,
                         f"State clinic treated {len(sick)} patients free (+{heal:.0f} health"
                         + (f"; waitlist {waitlist}" if waitlist else "") + ")",
                         amount=heal, data={"kind": "clinic", "patients": len(sick), "waitlist": waitlist})]

    def cross_border(self, agent: Agent, origin: Village, dest: Village, day: int,
                     rng: random.Random) -> tuple[bool, DayEvent]:
        """Illegal crossing: guards catch ``capture_chance`` of defectors."""
        if rng.random() < self.capture_chance:
            fine = agent.wealth * 0.5
            agent.wealth -= fine
            origin.treasury += fine
            agent.loyalty = max(0.0, agent.loyalty - 0.25)
            agent.health = max(1.0, agent.health - 15)
            origin.bump("captures")
            return False, DayEvent(day, "CAPTURE", origin.key,
                                   f"Border guards caught {agent.name} defecting (fined ${fine:.0f}, -15 health)",
                                   agent.id, agent.name, fine, {"phase": "captured"})
        origin.bump("defections")
        return True, DayEvent(day, "MIGRATE", dest.key,
                              f"{agent.name} slipped past the guards from {origin.name} to {dest.name}",
                              agent.id, agent.name, None,
                              {"phase": "arrive", "from": origin.key, "to": dest.key, "reason": "defection"})


class MarketLiving:
    """Private landlords, floating rent, evictions and an open border."""

    system = "market"
    border_closed = False

    def __init__(self, base_rent: float = 4.0, travel_cost: float = 10.0, build_cost: float = 80.0) -> None:
        self.base_rent = base_rent
        self.travel_cost = travel_cost
        self.build_cost = build_cost

    def setup(self, village: Village) -> None:
        village.housing_units = len(village.alive_agents())
        for a in village.alive_agents():
            a.housed = True
        self.update_rent(village)

    def update_rent(self, village: Village) -> None:
        """Rent climbs with the square of tenants per housing unit."""
        tenants = sum(1 for a in village.alive_agents() if a.role != "landlord")
        village.rent = self.base_rent * max(0.7, tenants / max(1, village.housing_units)) ** 2

    def build(self, village: Village, day: int) -> DayEvent | None:
        """High rent pays for construction: the richest landlord builds one unit."""
        landlords = [a for a in village.alive_agents() if a.role == "landlord" and a.wealth >= self.build_cost]
        if village.rent < 1.25 * self.base_rent or not landlords:
            return None
        owner = max(landlords, key=lambda a: a.wealth)
        owner.wealth -= self.build_cost
        village.housing_units += 1
        self.update_rent(village)
        return DayEvent(day, "RENT", village.key, f"{owner.name} built new housing (${self.build_cost:.0f}); "
                        f"{village.housing_units} units", owner.id, owner.name, None,
                        {"kind": "build", "units": village.housing_units})

    def upkeep(self, village: Village, day: int, cost: float, total_output: float,
               fed_ids: set[int]) -> tuple[dict[int, float], list[DayEvent]]:
        """Collect rent, evict non-payers, rehouse those who can pay. Food is bought on the market."""
        self.update_rent(village)
        built = self.build(village, day)
        residents = village.alive_agents()
        landlords = sorted((a for a in residents if a.role == "landlord"), key=lambda a: a.id)
        events: list[DayEvent] = [built] if built else []
        collected = {l.id: 0.0 for l in landlords}
        tenants = sorted((a for a in residents if a.role != "landlord"), key=lambda a: -a.wealth)
        housed_count = 0
        for i, a in enumerate(tenants):
            if not landlords:
                a.housed = True
                continue
            if not a.housed and a.wealth >= 2 * village.rent and housed_count < village.housing_units:
                a.housed = True
            if not a.housed:
                continue
            if a.wealth >= village.rent and housed_count < village.housing_units:
                a.wealth -= village.rent
                owner = landlords[i % len(landlords)]
                owner.wealth += village.rent
                collected[owner.id] += village.rent
                housed_count += 1
            else:
                a.housed = False
                village.bump("evictions")
                events.append(DayEvent(day, "EVICTION", village.key,
                                       f"{a.name} was evicted (rent ${village.rent:.0f}, had ${a.wealth:.0f})",
                                       a.id, a.name, village.rent))
        for l in landlords:
            l.housed = True
            if collected[l.id]:
                events.append(DayEvent(day, "RENT", village.key, f"{l.name} collected ${collected[l.id]:.0f} rent",
                                       l.id, l.name, collected[l.id], {"rent": round(village.rent, 2)}))
        for a in residents:
            if not a.housed:
                a.health = max(0.0, a.health - HOMELESS_DECAY)
        # Food at floating market prices.
        unmet: dict[int, float] = {}
        price = cost * village.market_price
        for a in residents:
            paid = min(a.wealth, price)
            a.wealth -= paid
            unmet[a.id] = (price - paid) / max(village.market_price, 1e-9)
        return unmet, events

    def care(self, village: Village, day: int, rng: random.Random) -> list[DayEvent]:
        """Tiered healthcare: the insured are treated free; the uninsured pay or run up medical debt."""
        events: list[DayEvent] = []
        for a in village.alive_agents():
            a.insured = a.wealth >= INSURED_WEALTH
            if a.insured:
                a.wealth -= PREMIUM
                village.bank_capital += PREMIUM
            if a.medical_debt > MEDICAL_BANKRUPTCY:
                events.append(DayEvent(day, "MEDICAL", village.key,
                                       f"{a.name} declared medical bankruptcy (${a.medical_debt:.0f} written off; "
                                       f"credit ruined)", a.id, a.name, a.medical_debt, {"kind": "bankruptcy"}))
                village.bump("medical_bankruptcies")
                village.bank_capital -= a.medical_debt * 0.5
                a.medical_debt, a.reputation = 0.0, max(0.0, a.reputation - 0.3)
            spare = a.wealth - 2 * (village.rent + 10)
            if a.medical_debt and spare > 0:  # repayments come out of what is left after rent and food
                pay = min(a.medical_debt, 0.3 * spare)
                a.wealth -= pay
                a.medical_debt -= pay
                village.bank_capital += pay
            if a.health >= SICK_HEALTH:
                continue
            a.health = min(100.0, a.health + CLINIC_HEAL)
            if a.insured:
                continue
            paid = min(a.wealth, TREATMENT_COST)
            a.wealth -= paid
            village.bank_capital += paid
            owed = TREATMENT_COST - paid
            if owed > 0:
                a.medical_debt += owed
                village.bump("medical_debt")
                events.append(DayEvent(day, "MEDICAL", village.key,
                                       f"{a.name} was treated uninsured: ${owed:.0f} of medical debt "
                                       f"(total ${a.medical_debt:.0f})", a.id, a.name, owed,
                                       {"kind": "debt", "medical_debt": round(a.medical_debt, 2)}))
        return events

    def cross_border(self, agent: Agent, origin: Village, dest: Village, day: int,
                     rng: random.Random) -> tuple[bool, DayEvent]:
        """Free movement for anyone who can afford the ticket."""
        if agent.wealth < self.travel_cost:
            return False, DayEvent(day, "MIGRATE", origin.key,
                                   f"{agent.name} could not afford the ${self.travel_cost:.0f} ticket",
                                   agent.id, agent.name, None, {"phase": "cant_afford"})
        agent.wealth -= self.travel_cost
        return True, DayEvent(day, "MIGRATE", dest.key,
                              f"{agent.name} bought a ticket from {origin.name} to {dest.name}",
                              agent.id, agent.name, self.travel_cost,
                              {"phase": "arrive", "from": origin.key, "to": dest.key, "reason": "free_movement"})
