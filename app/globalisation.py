"""Globalisation: offshoring into a reforming planned economy, the shock, trade wars and truces.

Once the planned village opens up (market_reform >= 0.3) it offers special
economic zones: market capitalists move factories there for cheap labour. The
planned village gains wages, tax and transferred technology; capitalists gain
margins; market workers lose jobs and turn nationalist. Enough offshoring plus
nationalism and tension sparks tit-for-tat tariffs that raise market prices and
push supply chains elsewhere, until a truce halves them.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from statistics import mean
from typing import Any

from .models import DayEvent, Village

SEZ_REFORM, MOVE_EVERY, SEZ_WAGE, SEZ_TAX, MARGIN, LAYOFF = 0.3, 5, 3.0, 2.0, 4.0, 8.0


@dataclass
class GlobalDesk:
    """Factories offshored to the planned village and the state of any tariff war."""

    offshored: int = 0
    peak_offshored: int = 0
    tariff: float = 0.0          # market village's tariff on planned-village goods
    counter_tariff: float = 0.0  # the planned village's retaliation

    @property
    def trade_war(self) -> bool:
        return self.tariff >= 0.1

    def run(self, day: int, command: Village, market: Village, tension: float, rng: random.Random) -> list[DayEvent]:
        events: list[DayEvent] = []
        workers = [a for a in market.alive_agents() if a.role == "worker"]
        capitalists = [a for a in market.alive_agents() if a.role == "capitalist"]
        locals_ = command.alive_agents()
        if (day % MOVE_EVERY == 0 and command.market_reform >= SEZ_REFORM and capitalists and workers
                and self.offshored < len(workers) // 3 and rng.random() > self.tariff):
            self.offshored += 1
            self.peak_offshored = max(self.peak_offshored, self.offshored)
            hit = rng.choice(workers)
            hit.wealth = max(0.0, hit.wealth - LAYOFF)
            hit.nationalism = min(1.0, hit.nationalism + 0.05)
            events += [DayEvent(day, "OFFSHORE", command.key,
                                f"A {market.name} firm moved a factory into {command.name}'s special economic zone",
                                data={"kind": "move", "offshored": self.offshored}),
                       DayEvent(day, "OFFSHORE", market.key, f"{hit.name}'s factory closed and moved abroad",
                                hit.id, hit.name, LAYOFF, {"kind": "closure"})]
            if locals_:
                learner = rng.choice(locals_)
                learner.skill += 0.02  # technology transferred for market access
        if self.offshored and locals_ and capitalists:
            margin = MARGIN * (1 - self.tariff)
            for _ in range(self.offshored):
                rng.choice(locals_).wealth += SEZ_WAGE
                rng.choice(capitalists).wealth += margin
            command.treasury += SEZ_TAX * self.offshored
        events += self._trade_war(day, command, market, tension, rng)
        return events

    def _trade_war(self, day: int, command: Village, market: Village, tension: float, rng: random.Random) -> list[DayEvent]:
        alive = market.alive_agents()
        mood = mean(a.nationalism for a in alive) if alive else 0.0
        if self.offshored >= 2 and mood > 0.45 and tension > 0.4 and self.tariff < 1.0 and rng.random() < 0.05:
            self.tariff = round(min(1.0, self.tariff + 0.25), 2)
            self.counter_tariff = round(min(1.0, self.counter_tariff + 0.2), 2)
            return [DayEvent(day, "TRADE_WAR", market.key,
                             f"{market.name} slapped {self.tariff:.0%} tariffs on {command.name}'s goods",
                             data={"kind": "tariffs", "tariff": self.tariff}),
                    DayEvent(day, "TRADE_WAR", command.key,
                             f"{command.name} retaliated with {self.counter_tariff:.0%} tariffs on {market.name}'s farm goods",
                             data={"kind": "retaliation", "tariff": self.counter_tariff})]
        if not self.trade_war:
            return []
        market.price_level *= 1 + 0.002 * self.tariff  # consumers pay the tariff
        command.treasury -= min(max(0.0, command.treasury), self.counter_tariff * self.offshored * 0.5)
        if day % MOVE_EVERY == 0 and self.offshored:
            self.offshored -= 1  # supply chains shift to third countries
        if rng.random() < 0.03:
            self.tariff, self.counter_tariff = round(self.tariff / 2, 2), round(self.counter_tariff / 2, 2)
            return [DayEvent(day, "TRADE_WAR", market.key, f"Truce: tariffs halved to {self.tariff:.0%}",
                             data={"kind": "truce", "tariff": self.tariff})]
        return []

    def describe(self) -> dict[str, Any]:
        return {"offshored": self.offshored, "peak_offshored": self.peak_offshored, "tariff": self.tariff,
                "counter_tariff": self.counter_tariff, "trade_war": self.trade_war}
