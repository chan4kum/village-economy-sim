"""Real-world personas shared by both villages.

Each persona is a set of behavioural traits that scale the incentive scores in
``actions.score_actions``. Both villages start with the *same* persona mix (and the
same individual profiles), so differences in outcome come from policy and
leadership, not from who lives there. Traits are stylised assumptions, not
empirical estimates.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Iterable, Sequence

if TYPE_CHECKING:
    from .models import Agent


@dataclass(frozen=True)
class Persona:
    """Behavioural profile.

    Attributes:
        work: Multiplier on the appeal of steady work.
        risk: Multiplier on the appeal of innovating.
        leisure: Added appeal of resting (free-riding), larger when a safety net exists.
        mobility: Multiplier on the appeal of migrating.
        skill_mean / skill_sd: Starting skill distribution.
        age_range: Starting age range.
        tax_pref: Tax rate this persona favours (used by voters and leaders).
        influence: Multiplier on political power (connections, institutions, money).
    """

    key: str
    label: str
    icon: str
    description: str
    work: float
    risk: float
    leisure: float
    mobility: float
    skill_mean: float
    skill_sd: float
    age_range: tuple[float, float]
    tax_pref: float
    influence: float = 1.0


PERSONAS: dict[str, Persona] = {p.key: p for p in (
    Persona("entrepreneur", "Entrepreneur", "💼", "Builds businesses, takes big risks, chases profit and leaves for better deals.",
            work=1.2, risk=1.8, leisure=0.0, mobility=1.6, skill_mean=1.45, skill_sd=0.25, age_range=(25, 50), tax_pref=0.10, influence=1.3),
    Persona("scientist", "Scientist / Engineer", "🔬", "Invents and experiments; productive, mobile, wants room to innovate.",
            work=0.9, risk=2.0, leisure=0.0, mobility=1.3, skill_mean=1.5, skill_sd=0.2, age_range=(25, 55), tax_pref=0.30, influence=1.05),
    Persona("factory_worker", "Factory Worker", "🏭", "Steady wage labour; avoids risk, values job security.",
            work=1.1, risk=0.4, leisure=0.1, mobility=0.8, skill_mean=1.0, skill_sd=0.2, age_range=(18, 55), tax_pref=0.45, influence=0.9),
    Persona("farmer", "Farmer", "🌾", "Works the land every day; rooted to home, rarely gambles.",
            work=1.3, risk=0.3, leisure=0.0, mobility=0.4, skill_mean=0.9, skill_sd=0.15, age_range=(20, 60), tax_pref=0.35, influence=0.85),
    Persona("doctor", "Doctor / Teacher", "🩺", "Public-service professional; dependable, moderately paid, stays put.",
            work=1.0, risk=0.6, leisure=0.1, mobility=0.6, skill_mean=1.25, skill_sd=0.2, age_range=(28, 60), tax_pref=0.50, influence=1.0),
    Persona("official", "Official / Bureaucrat", "🏛", "Administers rules and holds influence; works little, likes a big state.",
            work=0.6, risk=0.3, leisure=0.5, mobility=0.3, skill_mean=1.0, skill_sd=0.2, age_range=(30, 60), tax_pref=0.70, influence=1.6),
    Persona("merchant", "Merchant / Trader", "🛒", "Buys and sells; opportunistic, follows the money across borders.",
            work=1.0, risk=1.2, leisure=0.1, mobility=1.4, skill_mean=1.15, skill_sd=0.2, age_range=(22, 55), tax_pref=0.15, influence=1.2),
    Persona("free_rider", "Free Rider", "😴", "Does the minimum and lives off others when the system allows it.",
            work=0.4, risk=0.2, leisure=1.0, mobility=0.9, skill_mean=0.8, skill_sd=0.2, age_range=(18, 45), tax_pref=0.80, influence=0.7),
    Persona("businessman", "Businessman / Tycoon", "🏢", "Owns large firms, funds campaigns and lobbies for low taxes.",
            work=1.0, risk=1.5, leisure=0.1, mobility=1.2, skill_mean=1.5, skill_sd=0.2, age_range=(35, 60), tax_pref=0.05,
            influence=1.7),
    Persona("prime_minister", "Prime Minister / Premier", "🎖", "Runs the government day to day; keeps the cabinet together.",
            work=0.9, risk=0.6, leisure=0.2, mobility=0.2, skill_mean=1.4, skill_sd=0.15, age_range=(45, 64), tax_pref=0.40,
            influence=1.8),
    Persona("home_minister", "Home Minister", "🛡", "Commands police, border guards and internal security.",
            work=0.9, risk=0.5, leisure=0.2, mobility=0.2, skill_mean=1.3, skill_sd=0.15, age_range=(40, 64), tax_pref=0.45,
            influence=1.6),
    Persona("foreign_minister", "Foreign Minister", "🌐", "Handles relations, trade deals and tariffs with the other village.",
            work=0.9, risk=0.7, leisure=0.2, mobility=0.5, skill_mean=1.35, skill_sd=0.15, age_range=(40, 64), tax_pref=0.35,
            influence=1.5),
    Persona("economics_minister", "Economics / Finance Minister", "📊", "Sets the tax rate at each weekly budget review.",
            work=1.0, risk=0.6, leisure=0.1, mobility=0.3, skill_mean=1.45, skill_sd=0.15, age_range=(40, 64), tax_pref=0.30,
            influence=1.6),
    Persona("central_banker", "Central Bank Governor", "🏦", "Sets interest rates to keep inflation in check.",
            work=1.0, risk=0.4, leisure=0.1, mobility=0.3, skill_mean=1.5, skill_sd=0.15, age_range=(45, 64), tax_pref=0.25,
            influence=1.5),
    # Institution personas: taken on by agents appointed to head a financial institution.
    Persona("treasurer", "Treasurer", "💰", "Holds the purse: sets tax, pays public salaries, founds institutions.",
            work=1.0, risk=0.3, leisure=0.1, mobility=0.2, skill_mean=1.4, skill_sd=0.15, age_range=(40, 64), tax_pref=0.40,
            influence=1.4),
    Persona("budget_officer", "Budget Office Director", "🧮", "Fiscal watchdog: guards reserves and warns about deficits.",
            work=1.0, risk=0.3, leisure=0.1, mobility=0.3, skill_mean=1.4, skill_sd=0.15, age_range=(40, 64), tax_pref=0.35,
            influence=1.3),
    Persona("tax_commissioner", "Revenue Commissioner", "🧾", "Runs the tax authority: collections, audits, avoidance.",
            work=1.0, risk=0.3, leisure=0.1, mobility=0.2, skill_mean=1.3, skill_sd=0.15, age_range=(40, 64), tax_pref=0.35,
            influence=1.2),
    Persona("bank_lobbyist", "Bankers' Association Chair", "🏛", "Speaks for the banks: low taxes, cheap credit, light rules.",
            work=0.9, risk=0.7, leisure=0.2, mobility=0.6, skill_mean=1.4, skill_sd=0.15, age_range=(40, 64), tax_pref=0.10,
            influence=1.6),
    Persona("rating_analyst", "Credit Rating Analyst", "📉", "Grades the village's debt; a downgrade raises borrowing costs.",
            work=1.0, risk=0.4, leisure=0.1, mobility=0.7, skill_mean=1.4, skill_sd=0.15, age_range=(35, 60), tax_pref=0.25,
            influence=1.1),
    Persona("state_planner", "State Planning Committee Chair", "🗂", "Drafts the plan: output targets and the investment it needs.",
            work=1.0, risk=0.3, leisure=0.1, mobility=0.1, skill_mean=1.35, skill_sd=0.15, age_range=(45, 64), tax_pref=0.70,
            influence=1.5),
    Persona("price_controller", "State Price Committee Chair", "🏷", "Sets state prices and the turnover tax hidden in them.",
            work=0.9, risk=0.3, leisure=0.1, mobility=0.1, skill_mean=1.25, skill_sd=0.15, age_range=(45, 64), tax_pref=0.65,
            influence=1.2),
    Persona("party_ideologue", "Party Economic Secretary", "📕", "Keeps economic policy on the Party line and the public calm.",
            work=0.8, risk=0.2, leisure=0.2, mobility=0.1, skill_mean=1.2, skill_sd=0.15, age_range=(45, 64), tax_pref=0.70,
            influence=1.6),
    Persona("retiree", "Retiree", "🧓", "Past working age; mostly rests and depends on savings or support.",
            work=0.3, risk=0.1, leisure=0.8, mobility=0.2, skill_mean=0.9, skill_sd=0.2, age_range=(60, 72), tax_pref=0.60, influence=0.8),
)}

#: Persona counts in a 24-person village (scaled for other sizes).
PERSONA_MIX: dict[str, int] = {
    "entrepreneur": 1, "businessman": 1, "scientist": 2, "factory_worker": 4, "farmer": 3, "doctor": 2,
    "official": 1, "merchant": 2, "free_rider": 1, "retiree": 2,
    "prime_minister": 1, "home_minister": 1, "foreign_minister": 1, "economics_minister": 1, "central_banker": 1,
}
#: Personas that a child can grow into (ministers are appointed, not born).
CABINET_PERSONAS = {"prime_minister", "home_minister", "foreign_minister", "economics_minister", "central_banker"}
#: Personas of financial-institution heads (appointed, never born).
INSTITUTION_PERSONAS = {"treasurer", "budget_officer", "tax_commissioner", "bank_lobbyist", "rating_analyst",
                        "state_planner", "price_controller", "party_ideologue"}

RETIREMENT_AGE = 65.0
DEFAULT_PERSONA = "factory_worker"


def get_persona(key: str) -> Persona:
    """Look up a persona, falling back to the default for unknown keys."""
    return PERSONAS.get(key, PERSONAS[DEFAULT_PERSONA])


def persona_deck(n: int, rng: random.Random) -> list[str]:
    """Return ``n`` persona keys in :data:`PERSONA_MIX` proportions (largest remainder), shuffled."""
    total = sum(PERSONA_MIX.values())
    exact = {k: n * c / total for k, c in PERSONA_MIX.items()}
    counts = {k: int(v) for k, v in exact.items()}
    for k in sorted(exact, key=lambda k: exact[k] - counts[k], reverse=True)[: n - sum(counts.values())]:
        counts[k] += 1
    deck = [k for k, c in counts.items() for _ in range(c)]
    rng.shuffle(deck)
    return deck


def child_persona(parent_personas: Sequence[str], rng: random.Random) -> str:
    """Half the time a child follows a working parent's path, otherwise any working persona."""
    working = [p for p in parent_personas if p != "retiree" and p not in CABINET_PERSONAS | INSTITUTION_PERSONAS]
    if working and rng.random() < 0.5:
        return rng.choice(working)
    keys = [k for k in PERSONA_MIX if k != "retiree" and k not in CABINET_PERSONAS]
    return rng.choices(keys, weights=[PERSONA_MIX[k] for k in keys])[0]


def persona_breakdown(agents: Iterable[Agent]) -> dict[str, dict[str, Any]]:
    """Count, average wealth and average health per persona (only personas present)."""
    groups: dict[str, list[Agent]] = {}
    for a in agents:
        groups.setdefault(a.persona, []).append(a)
    out = {}
    for key in PERSONAS:
        members = groups.get(key)
        if members:
            p = PERSONAS[key]
            out[key] = {"label": p.label, "icon": p.icon, "count": len(members),
                        "avg_wealth": round(sum(a.wealth for a in members) / len(members), 1),
                        "avg_health": round(sum(a.health for a in members) / len(members), 1)}
    return out
