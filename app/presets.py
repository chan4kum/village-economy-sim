"""Country presets: stylised profiles of real party-state and market economies.

Each preset tunes the knobs the simulation already has (tax, border control,
police reach, market reform, labour law, welfare, rent). The numbers are
*illustrative orderings*, not measured statistics: North Korea polices harder
than Vietnam, Sweden taxes and insures more than the USA, and so on. No real
economy is pure planning or pure laissez-faire; the presets sit along that
spectrum. Society knobs (age, fertility, faith mix, press, outreach, sector) are
orderings too: China is older and more manufacturing-led, India younger, more
plural and more services-led.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CountryPreset:
    """One side of the comparison. ``system`` is ``"command"`` or ``"market"``."""

    key: str
    country: str
    system: str
    village_name: str
    blurb: str
    tax_rate: float
    tax_band: tuple[float, float]
    # command economies
    capture_chance: float = 0.45   # border guards' catch rate
    market_reform: float = 0.0     # 0 = pure plan, 1 = state-guided market (looser police, merit pay)
    # market economies
    labor_protection: float = 0.5  # wage floor, strike law
    welfare: float = 0.0           # share of the poverty gap the treasury tops up daily
    base_rent: float = 4.0
    travel_cost: float = 10.0
    # society (both sides; defaults leave the textbook villages unchanged)
    age_shift: float = 0.0          # years added to starting ages (older or younger society)
    fertility: float = 1.0          # multiplier on the daily birth chance
    faith_deck: tuple[str, ...] = ()  # faiths dealt in rotation; empty = every major faith
    devotion: tuple[float, float] = (0.2, 0.9)  # range of devotion among believers
    folk: float = 0.0               # share of the unaffiliated who keep folk rites (temple visits, ancestors)
    polarisation: float = 0.2       # starting media polarisation (open, contentious press is higher)
    outreach: float = 1.0           # multiplier on aid/investment offered to the Global South
    work_bias: float = 1.0          # manufacturing pull on the work choice
    innovation_bias: float = 1.0    # services/IT pull on the innovate choice
    personal_tax: float = 0.08      # command side: flat personal income tax (USSR capped ~13%; NK abolished it)
    freedom: float | None = None    # legal autonomy; None = side default (command 0.3, market 0.8)

    def to_dict(self) -> dict:
        return {"key": self.key, "country": self.country, "system": self.system, "village_name": self.village_name,
                "blurb": self.blurb, "tax_rate": self.tax_rate, "tax_band": list(self.tax_band)}


_C, _M = "command", "market"
_ALL = [
    # ---- party-state / command side ------------------------------------
    CountryPreset("classic", "Textbook planned economy", _C, "Redwood Commons",
                  "Default: central plan, rations, closed border.", 0.70, (0.50, 0.90)),
    CountryPreset("ussr", "Soviet Union (historical)", _C, "Soviet Union",
                  "Full state ownership, five-year plans, exit visas for the reliable only.",
                  0.80, (0.60, 0.92), capture_chance=0.55, personal_tax=0.13, freedom=0.15),
    CountryPreset("north_korea", "North Korea", _C, "North Korea",
                  "Juche: tight central control, sealed border, pervasive informants.",
                  0.90, (0.70, 0.95), capture_chance=0.75, personal_tax=0.0, freedom=0.05),
    CountryPreset("cuba", "Cuba", _C, "Cuba",
                  "Party-state with heavy control and gradual market adjustments.",
                  0.75, (0.55, 0.90), capture_chance=0.40, market_reform=0.2, freedom=0.2),
    CountryPreset("laos", "Laos", _C, "Laos",
                  "One-party state since 1975 with cautious reforms.",
                  0.65, (0.45, 0.85), capture_chance=0.30, market_reform=0.4, freedom=0.25),
    CountryPreset("vietnam", "Vietnam", _C, "Vietnam",
                  "Doi Moi: party-led, but private business and trade drive growth.",
                  0.55, (0.35, 0.80), capture_chance=0.15, market_reform=0.6, personal_tax=0.12, freedom=0.3),
    CountryPreset("china", "China", _C, "China",
                  "Single-party rule, state-guided markets, export manufacturing, an ageing society, "
                  "censored media and Belt-and-Road lending.",
                  0.50, (0.30, 0.75), capture_chance=0.10, market_reform=0.75, personal_tax=0.15, freedom=0.25,
                  age_shift=6.0, fertility=0.5, faith_deck=("none",) * 36 + ("buddhism", "buddhism", "christianity", "islam"),
                  devotion=(0.2, 0.6), folk=0.25,
                  polarisation=0.1, outreach=1.4, work_bias=1.2),
    # ---- market side ---------------------------------------------------
    CountryPreset("classic", "Textbook free market", _M, "Ironport Exchange",
                  "Default: private firms, landlords, banks, weekly elections.", 0.10, (0.02, 0.35)),
    CountryPreset("usa", "United States", _M, "United States",
                  "Strong property rights, market pricing, thin safety net.",
                  0.10, (0.04, 0.30), labor_protection=0.35, base_rent=5.0, freedom=0.85),
    CountryPreset("singapore", "Singapore", _M, "Singapore",
                  "High-openness market with low taxes and state-built housing.",
                  0.08, (0.03, 0.20), labor_protection=0.3, welfare=0.05, base_rent=3.0, travel_cost=15.0,
                  freedom=0.55),
    CountryPreset("switzerland", "Switzerland", _M, "Switzerland",
                  "Market-leaning, decentralised, social insurance.",
                  0.12, (0.05, 0.30), labor_protection=0.5, welfare=0.15, base_rent=6.0, travel_cost=20.0, freedom=0.9),
    CountryPreset("sweden", "Sweden (Nordic model)", _M, "Sweden",
                  "Social market: competitive firms, high taxes, broad public services.",
                  0.30, (0.20, 0.50), labor_protection=0.8, welfare=0.6, freedom=0.9),
    CountryPreset("denmark", "Denmark (flexicurity)", _M, "Denmark",
                  "Easy hiring and firing paired with generous unemployment insurance.",
                  0.28, (0.18, 0.48), labor_protection=0.55, welfare=0.7, freedom=0.9),
    CountryPreset("india", "India (mixed economy)", _M, "India",
                  "Parliamentary democracy; services and IT, a young growing population, many faiths, "
                  "an open and contentious press, and multi-alignment abroad.",
                  0.15, (0.05, 0.35), labor_protection=0.45, welfare=0.2, base_rent=2.5,
                  age_shift=-4.0, fertility=1.3, freedom=0.7,
                  faith_deck=("hinduism",) * 32 + ("islam",) * 6 + ("christianity", "sikhism"),
                  devotion=(0.55, 1.0),
                  polarisation=0.35, outreach=0.9, innovation_bias=1.3),
]

PRESETS: dict[tuple[str, str], CountryPreset] = {(p.system, p.key): p for p in _ALL}


def presets_for(system: str) -> list[CountryPreset]:
    """All presets for ``"command"`` or ``"market"``, default first."""
    return [p for p in _ALL if p.system == system]


def get_preset(key: str, system: str) -> CountryPreset:
    """Look up a preset; raises ``ValueError`` for unknown keys or the wrong side."""
    try:
        return PRESETS[(system, key)]
    except KeyError:
        valid = ", ".join(p.key for p in presets_for(system))
        raise ValueError(f"unknown {system} preset '{key}'; choose one of: {valid}") from None
