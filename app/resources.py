"""A finite world stock of strategic resources and the fight over it.

The ground holds a fixed amount (``Commons``). Each village extracts in proportion
to its land and keeps a stockpile (``Village.reserves``); its economy burns
resources in proportion to output, and running short cuts tomorrow's income.

As the stock runs down the contest escalates:

1. Trade - a side with a surplus sells to a short side at a price that rises with scarcity.
2. Economic scramble - past half depletion both treasuries bid for the remaining deposits;
   the higher bidder takes a share of the rival's extraction, and both pay.
3. Military - a starved side facing a better-stocked rival gains a war motive (added to its
   ambition); a victor plunders part of the loser's stockpile and, as before, annexes land.

All quantities and thresholds are stylised.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .models import DayEvent, Village

WORLD_RESOURCES = 1200.0  # units in the ground at the start
EXTRACT = 1.2             # units per land parcel per day
NEED = 0.01               # units burnt per $ of GDP
SHORT_HIT = 0.5           # income lost at a 100% shortfall
BASE_PRICE = 4.0          # $ per unit with the ground full
SCRAMBLE = 0.5            # scarcity at which bidding for deposits starts
CONTESTED = 0.3           # share of the loser's extraction the top bidder takes
BID_SHARE, MAX_BID = 0.04, 30.0
BUFFER_DAYS = 5           # a seller keeps this many days of its own need
MOTIVE = 0.6              # extra war ambition for a starved side at full scarcity
PLUNDER = 0.3             # share of the loser's stockpile the victor seizes


@dataclass
class Commons:
    """The resources still in the ground."""

    initial: float = WORLD_RESOURCES
    stock: float = WORLD_RESOURCES
    export_ban: bool = False  # a resource trade war stops sales across the bridge

    def scarcity(self) -> float:
        return 1.0 - self.stock / self.initial if self.initial > 0 else 1.0

    def price(self) -> float:
        return BASE_PRICE * (1 + 3 * self.scarcity())

    def describe(self) -> dict[str, Any]:
        return {"world_resources": round(self.stock, 1), "world_resources_initial": self.initial,
                "scarcity": round(self.scarcity(), 3), "resource_price": round(self.price(), 2)}


def extract(day: int, commons: Commons, villages: dict[str, Village]) -> list[DayEvent]:
    """Dig today's share of the remaining stock; past half depletion, bid for the deposits."""
    if commons.stock <= 0:
        return []
    events: list[DayEvent] = []
    want = {k: EXTRACT * max(0, v.territory) for k, v in villages.items()}
    scarcity = commons.scarcity()
    if scarcity >= SCRAMBLE:
        bids = {k: min(MAX_BID, BID_SHARE * max(0.0, v.treasury)) * scarcity for k, v in villages.items()}
        for k, v in villages.items():
            v.treasury -= bids[k]  # survey crews, concessions, bribes to deposit owners
        top = max(bids, key=bids.get)
        other = next(k for k in villages if k != top)
        if bids[top] > bids[other]:
            grab = CONTESTED * want[other]
            want[other] -= grab
            want[top] += grab
            if day % 5 == 0:
                events.append(DayEvent(day, "RESOURCE", top,
                                       f"Scramble for deposits: {villages[top].name} outbid {villages[other].name} "
                                       f"(${bids[top]:.0f} vs ${bids[other]:.0f})",
                                       amount=bids[top], data={"kind": "scramble", "loser": other,
                                                               "bids": {k: round(b, 1) for k, b in bids.items()}}))
    total = sum(want.values())
    take = min(total, commons.stock)
    for k, v in villages.items():
        v.reserves += take * want[k] / total if total else 0.0
    commons.stock = max(0.0, commons.stock - take)
    if commons.stock == 0.0:
        events.append(DayEvent(day, "RESOURCE", "all", "The last deposits are gone: every unit left is in someone's stockpile",
                               data={"kind": "exhausted"}))
    return events


def consume(v: Village, gdp: float) -> float:
    """Burn what the economy needs; returns (and stores) the shortfall share, 0-1."""
    need = NEED * max(0.0, gdp)
    used = min(need, v.reserves)
    v.reserves -= used
    v.resource_need = need
    v.resource_shortfall = 1.0 - used / need if need else 0.0
    return v.resource_shortfall


def trade_resources(day: int, villages: dict[str, Village], commons: Commons, at_war: bool) -> list[DayEvent]:
    """A side with spare stock sells to a short side at the scarcity price (never across a front line)."""
    if at_war or commons.export_ban:
        return []
    (k1, v1), (k2, v2) = villages.items()
    seller, buyer = (v1, v2) if v1.reserves - BUFFER_DAYS * v1.resource_need >= v2.reserves - BUFFER_DAYS * v2.resource_need \
        else (v2, v1)
    spare = seller.reserves - BUFFER_DAYS * seller.resource_need
    gap = BUFFER_DAYS * buyer.resource_need - buyer.reserves
    price = commons.price()
    qty = min(spare, gap, max(0.0, buyer.treasury) / price)
    if qty <= 0.01:
        return []
    seller.reserves -= qty
    buyer.reserves += qty
    buyer.treasury -= qty * price
    seller.treasury += qty * price
    if day % 5:
        return []
    return [DayEvent(day, "RESOURCE", seller.key, f"{seller.name} sold {qty:.0f} units to {buyer.name} at ${price:.1f}",
                     amount=qty * price, data={"kind": "sale", "buyer": buyer.key, "qty": round(qty, 1),
                                               "price": price})]


def war_motive(v: Village, rival: Village, commons: Commons) -> float:
    """Extra ambition for a side that is starved while its rival sits on more stock."""
    scarcity = commons.scarcity()
    starving = v.resource_shortfall > 0 or v.reserves < BUFFER_DAYS * v.resource_need
    if scarcity < SCRAMBLE or not starving or rival.reserves <= v.reserves:
        return 0.0
    return MOTIVE * scarcity


def plunder(winner: Village, loser: Village) -> float:
    """The victor carries off part of the loser's stockpile."""
    seized = PLUNDER * loser.reserves
    loser.reserves -= seized
    winner.reserves += seized
    return seized
