"""Cross-border trade: exchange rate, grain-for-goods trade, tariffs, embargo and smuggling.

The Foreign Minister / Secretary of State of each village sets the tone: low
competence raises tension; above ``EMBARGO_TENSION`` official trade stops and
only smugglers cross the bridge.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from .cabinet import competence, holder
from .models import DayEvent, Village

EMBARGO_TENSION = 0.7
TRADE_EVERY = 5
TARIFF = 0.1           # import duty the market side charges on state grain
MAX_TRADE = 150.0      # $ of goods per caravan


def exchange_rate(command: Village, market: Village) -> float:
    """Command-currency units per market dollar: the black-market premium over market inflation."""
    return round(max(0.2, command.bm_rate / max(0.5, market.price_level)), 3)


@dataclass
class TradeDesk:
    """Runs every ``TRADE_EVERY`` days; holds diplomatic tension between the villages."""

    tension: float = 0.3

    def update_tension(self, command: Village, market: Village) -> None:
        diplomats = (competence(holder(command, "foreign_minister")) + competence(holder(market, "foreign_minister"))) / 2
        defections = command.migrants_out + market.migrants_out
        drift = 0.02 * (0.5 - diplomats) + 0.001 * defections - 0.01
        self.tension = min(1.0, max(0.0, self.tension + drift))

    def run(self, day: int, command: Village, market: Village, rng: random.Random) -> list[DayEvent]:
        """Trade grain surplus for market goods, or smuggle if an embargo is on."""
        if day % TRADE_EVERY:
            return []
        if self.tension >= EMBARGO_TENSION:
            return self._smuggle(day, command, market, rng)
        surplus = command.granary
        if surplus < 20 or not market.alive_agents():
            return []
        rate = exchange_rate(command, market)
        value = min(MAX_TRADE, surplus * 0.5) * market.price_level
        duty = value * TARIFF
        command.granary -= value / market.price_level
        command.treasury += value - duty          # hard currency for the state
        market.treasury += duty
        command.shortage_index = max(0.0, command.shortage_index)
        command.bump("trades")
        market.bump("trades")
        return [DayEvent(day, "TRADE", command.key,
                         f"Trade caravan: {command.name} sells ${value:.0f} of grain to {market.name} "
                         f"(tariff ${duty:.0f}, rate {rate:.2f}:1)", amount=value,
                         data={"rate": rate, "tariff": round(duty, 2), "tension": round(self.tension, 2)}),
                DayEvent(day, "TARIFF", market.key, f"{market.name} customs collect ${duty:.0f} on grain imports",
                         amount=duty, data={"rate": TARIFF})]

    def _smuggle(self, day: int, command: Village, market: Village, rng: random.Random) -> list[DayEvent]:
        traders = [a for a in command.alive_agents() if a.loyalty < 0.5]
        if not traders:
            return []
        smuggler = rng.choice(traders)
        gain = rng.uniform(15, 40) * exchange_rate(command, market)
        smuggler.wealth += gain
        command.bump("smuggled")
        return [DayEvent(day, "SMUGGLE", command.key,
                         f"Embargo! {smuggler.name} smuggles jeans and radios across the bridge (+${gain:.0f})",
                         smuggler.id, smuggler.name, gain, {"tension": round(self.tension, 2)})]
