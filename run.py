"""CLI runner: simulate 30 days and print a side-by-side comparison table."""

from __future__ import annotations

import argparse
from collections import Counter

from app.engine import CAPITALIST, SOCIALIST, Simulation

ROWS = [
    ("Population", "population", "{:.0f}"),
    ("Daily earnings", "daily_earnings", "${:,.0f}"),
    ("Earnings / capita", "earnings_per_capita", "${:,.1f}"),
    ("Total wealth", "total_wealth", "${:,.0f}"),
    ("Treasury", "treasury", "${:,.0f}"),
    ("Gini", "gini", "{:.3f}"),
    ("Avg health", "avg_health", "{:.1f}"),
    ("Avg skill", "avg_skill", "{:.2f}"),
    ("Survival rate", "survival_rate", "{:.1%}"),
    ("Free-rider (rest) %", "free_rider_ratio", "{:.1%}"),
    ("Tax rate", "tax_rate", "{:.0%}"),
    ("Births", "births", "{:.0f}"),
    ("Deaths", "deaths", "{:.0f}"),
    ("Migrants in", "migrants_in", "{:.0f}"),
    ("Migrants out", "migrants_out", "{:.0f}"),
    ("Days won", "wins", "{:.0f}"),
    ("GDP today", "gdp", "${:,.0f}"),
    ("Stability", "stability", "{:.1f}"),
    ("Shortage index", "shortage_index", "{:.1%}"),
    ("Queue hours", "queue_hours", "{:.1f}"),
    ("Goods quality", "quality", "{:.0%}"),
    ("Unemployment", "unemployment_rate", "{:.1%}"),
    ("Homeless", "homeless_rate", "{:.1%}"),
    ("Inflation (monthly)", "inflation", "{:.1%}"),
    ("Interest rate", "interest_rate", "{:.1%}"),
    ("Total debt", "total_debt", "${:,.0f}"),
    ("Medical debt", "medical_debt", "${:,.0f}"),
    ("Bubble ratio", "bubble_ratio", "{:.2f}x"),
    ("Deep state", "deep_state", "{:.0%}"),
    ("Land mafia", "land_mafia", "{:.0%}"),
    ("Militancy", "insurgency", "{:.0%}"),
    ("Public trust", "trust", "{:.0%}"),
    ("Polarisation", "polarisation", "{:.0%}"),
    ("Nationalism", "nationalism", "{:.0%}"),
    ("Soldiers", "soldiers", "{}"),
    ("Territory", "territory", "{}"),
    ("Moles inside", "moles", "{}"),
    ("Left-right lean", "political_lean", "{:+.2f}"),
    ("Surplus value", "surplus_value", "{:.0%}"),
    ("Calculation gap", "calculation_gap", "{:.0%}"),
]


def main() -> None:
    """Parse arguments, run the simulation and print the table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--planned", default="classic", help="command-side country preset, e.g. china, cuba, ussr")
    parser.add_argument("--market", default="classic", help="market-side country preset, e.g. usa, sweden, india")
    parser.add_argument("--mayor", choices=["none", "deepseek", "groq", "opencode"], default="none",
                        help="optional open-weight LLM mayor for both villages (needs DEEPSEEK_API_KEY / GROQ_API_KEY / OPENCODE_API_KEY)")
    args = parser.parse_args()

    mayors = {}
    if args.mayor != "none":
        from app.envfile import load_env_file
        load_env_file()
        from app.llm_mayor import LLMMayor
        try:
            mayors = {k: LLMMayor(args.mayor) for k in (SOCIALIST, CAPITALIST)}
        except ValueError as exc:
            parser.error(f"{exc} (export it or add it to .env)")
    from app.engine import SimConfig
    try:
        engine = Simulation(config=SimConfig(seed=args.seed, socialist_preset=args.planned,
                                             capitalist_preset=args.market), mayors=mayors)
    except ValueError as exc:
        parser.error(str(exc))
    event_counts: Counter[str] = Counter()
    for _ in range(args.days):
        event_counts.update(e.type for e in engine.step())

    soc, cap = engine.villages[SOCIALIST], engine.villages[CAPITALIST]
    ms, mc = engine.last_metrics[SOCIALIST], engine.last_metrics[CAPITALIST]
    width = 22
    print(f"\nAfter {engine.day} days (seed {args.seed})\n")
    print(f"{'Metric':<{width}}{soc.name:>20}{cap.name:>20}")
    print("-" * (width + 40))
    for label, key, fmt in ROWS:
        print(f"{label:<{width}}{fmt.format(ms[key]):>20}{fmt.format(mc[key]):>20}")
    print("-" * (width + 40))
    leader = soc if soc.wins > cap.wins else cap
    print(f"Overall leader by days won: {leader.name} ({leader.wins}/{engine.day})")
    for key, v in engine.villages.items():
        lead = v.leader
        print(f"{v.name}: {lead.title + ' ' + lead.name if lead else 'no leader'}; cabinet: "
              + ", ".join(f"{o['title']} {o['name']}" for o in engine.state()['villages'][key]['cabinet']))
    print("Scorecard: " + engine.state()["scorecard"]["summary"])
    print("Events: " + ", ".join(f"{k}={v}" for k, v in sorted(event_counts.items())))
    for key, mayor in mayors.items():
        print(f"{key} mayor ({mayor.provider}/{mayor.model}): last reason={mayor.last_reason!r} error={mayor.last_error!r}")


if __name__ == "__main__":
    main()
