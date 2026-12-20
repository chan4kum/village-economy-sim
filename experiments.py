"""Parameter sweep: socialist tax rate 0.10-0.90 over 100 days.

For each rate, the simulation is repeated over several seeds (the capitalist
village keeps its default 10% tax). The script reports survival and wealth for
both villages and the crossover points where Redwood Commons first matches or
beats Ironport Exchange.
"""

from __future__ import annotations

import argparse
from statistics import mean

from app.engine import CAPITALIST, SOCIALIST, SimConfig, Simulation

RATES = [round(0.1 * i, 2) for i in range(1, 10)]


def run_one(rate: float, days: int, seed: int) -> dict[str, dict[str, float]]:
    """Run one simulation with the socialist tax pinned at ``rate`` (ministers may not move it)."""
    engine = Simulation(seed=seed, config=SimConfig(socialist_tax=rate))
    soc = engine.villages[SOCIALIST]
    soc.tax_band, soc.tax_target = (rate, rate), rate
    engine.run(days)
    return engine.last_metrics


def countries(days: int, seeds: int) -> None:
    """Every planned preset against every market preset: scorecard points (planned : market)."""
    from app.presets import presets_for
    planned, market = presets_for("command"), presets_for("market")
    print(f"\nCountry matchups: {days} days, {seeds} seeds, mean scorecard points planned : market")
    print(f"{'':<14}" + "".join(f"{m.key:>13}" for m in market))
    for p in planned:
        cells = []
        for m in market:
            pts = []
            for seed in range(1, seeds + 1):
                engine = Simulation(config=SimConfig(seed=seed, socialist_preset=p.key, capitalist_preset=m.key))
                engine.run(days)
                pts.append(engine.state()["scorecard"]["points"])
            cells.append(f"{mean(x['socialist'] for x in pts):.1f}:{mean(x['capitalist'] for x in pts):.1f}")
        print(f"{p.key:<14}" + "".join(f"{c:>13}" for c in cells))
    print("Presets are stylised orderings, not calibrated to real data.")


def main() -> None:
    """Run the sweep and print a table plus crossover points."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=100)
    parser.add_argument("--seeds", type=int, default=5, help="repetitions per rate")
    parser.add_argument("--countries", action="store_true", help="also run the country-preset matchup table")
    args = parser.parse_args()

    rows = []
    for rate in RATES:
        runs = [run_one(rate, args.days, seed) for seed in range(1, args.seeds + 1)]

        def avg(village: str, key: str) -> float:
            return mean(r[village][key] for r in runs)

        rows.append({
            "rate": rate,
            "soc_survival": avg(SOCIALIST, "survival_rate"), "cap_survival": avg(CAPITALIST, "survival_rate"),
            "soc_wealth": avg(SOCIALIST, "total_wealth") + avg(SOCIALIST, "treasury"),
            "cap_wealth": avg(CAPITALIST, "total_wealth") + avg(CAPITALIST, "treasury"),
            "soc_pop": avg(SOCIALIST, "population"), "cap_pop": avg(CAPITALIST, "population"),
            "soc_wins": avg(SOCIALIST, "wins"), "cap_wins": avg(CAPITALIST, "wins"),
            "soc_gini": avg(SOCIALIST, "gini"),
        })

    print(f"\nSocialist tax sweep (tax pinned): {args.days} days, {args.seeds} seeds per rate, capitalist tax 10%")
    print("Wealth = private wealth + treasury.\n")
    header = (f"{'tax':>5} | {'surv S':>7} {'surv C':>7} | {'wealth S':>10} {'wealth C':>10} | "
              f"{'pop S':>6} {'pop C':>6} | {'S wins':>6} {'gini S':>6}")
    print(header)
    print("-" * len(header))
    for r in rows:
        print(f"{r['rate']:>5.0%} | {r['soc_survival']:>7.1%} {r['cap_survival']:>7.1%} | "
              f"{r['soc_wealth']:>10,.0f} {r['cap_wealth']:>10,.0f} | {r['soc_pop']:>6.1f} {r['cap_pop']:>6.1f} | "
              f"{r['soc_wins']:>6.1f} {r['soc_gini']:>6.3f}")

    def crossover(key_s: str, key_c: str) -> str:
        """Describe where the socialist-minus-capitalist difference changes sign."""
        diffs = [(r["rate"], r[key_s] - r[key_c]) for r in rows]
        flips = []
        for (r0, d0), (r1, d1) in zip(diffs, diffs[1:]):
            if (d0 >= 0) != (d1 >= 0):
                now = "Redwood" if d1 >= 0 else "Ironport"
                flips.append(f"{r0:.0%}->{r1:.0%} ({now} leads from {r1:.0%})")
        if flips:
            first = "Redwood" if diffs[0][1] >= 0 else "Ironport"
            return f"{first} leads at {diffs[0][0]:.0%}; flips at " + ", ".join(flips)
        best = "Redwood" if diffs[0][1] >= 0 else "Ironport"
        return f"none in range ({best} leads at every rate)"

    print(f"\nSurvival crossover: {crossover('soc_survival', 'cap_survival')}")
    print(f"Wealth crossover:   {crossover('soc_wealth', 'cap_wealth')}")
    print(f"Daily-wins crossover: {crossover('soc_wins', 'cap_wins')}")
    print(f"Population crossover: {crossover('soc_pop', 'cap_pop')}")
    if args.countries:
        countries(args.days, max(1, min(args.seeds, 2)))


if __name__ == "__main__":
    main()
