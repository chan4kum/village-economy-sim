# AGENTS.md — engineering contract for the village simulation

## Skill
Always use the `grounded-lean-coding` skill. Stay grounded in actual files, real test
output and observed behaviour; never guess names, results or APIs.

## Test-first workflow (Red → Green → Refactor)
1. Write a failing `pytest` test for the behaviour first and run it to see it fail.
2. Write the minimal production code that makes it pass.
3. Refactor for clarity while keeping every test green.

## Deterministic design
- No unseeded global `random` in core logic. `Simulation(seed)` owns one
  `random.Random`, which it passes to `actions` (decision + outcome) and uses for
  births, shocks and names. The same seed always gives the same run.
- Policies are deterministic given their inputs.

## Architecture
- `models.py` data only · `personas.py` real-world persona traits · `actions.py` agent
  decisions · `policy.py` economies (command: state wages, quota padding, repressed prices;
  market: firms, wages, credit, bankruptcy, monopoly, inflation, bubbles, reputation) and
  the `Mayor` hook · `governance.py` Central Committee (power, coups, purges, 5-day plans)
  vs elections (every 7 days, lobbying) · `cabinet.py` PM/HM/FM/finance minister/central
  bank (tax moves toward the mandate; Taylor-rule interest) · `living.py` rations, housing,
  rent, evictions, clinics/insurance, borders · `trade.py` exchange rate, trade, embargo,
  smuggling · `presets.py` stylised country profiles · `verdict.py` day-100 scorecard ·
  `metrics.py` analytics · `engine.py` the daily tick · `main.py` HTTP API + `WS /ws`
  live stream · `static/index.html` the canvas UI.
- Pluggable by injection: `Simulation(policies=…, governments=…, living=…, mayors=…,
  decision_model=…)`; none requires edits to `engine.py`.
- Country presets are illustrative orderings, not calibrated statistics; say so wherever
  results are reported.
- Optional LLM mayor (`llm_mayor.py`): open-weight models only, via DeepSeek's API
  (DeepSeek V4 Pro), Groq (GPT-OSS 120B) or OpenCode Go (DeepSeek V4 Pro; Go is meant
  for coding-agent traffic and currently rejects these calls). Off by default; no Ollama; no paid
  Anthropic/OpenAI API calls. Tests use an injected fake `chat` — never the network
  (`tests/conftest.py` pins `VILLAGE_MAYOR=none`).
- Optional persona brains (`llm_agents.py`, `VILLAGE_BRAINS`): one call per persona group per
  village per day. Each agent sees its own recent events, last income and yesterday's thought,
  treats its persona as a temperament rather than a script, and answers with an action plus
  a first-person thought (shown in the feed, inspector and a canvas bubble). Invalid or
  failed replies fall back to the rule-based model.
- Society, power and the wider world, each a small module with its own tests and its own
  seeded stream (`faith_rng`, `mind_rng`) so adding one never shifts the core economy:
  `religion.py` (six major faiths, houses of worship, conversion rackets, land mafia),
  `deep_state.py` (named factions per system), `nation.py` (nationalism, conservatism,
  imperialism, competitiveness; army, war, territory, civic vs ethnic nationhood),
  `upheaval.py` (militancy, revolution/reform, aid with strings, occupation),
  `espionage.py`, `globalisation.py` (offshoring, trade war), `media.py`, and
  `world.py` (technology eras and resources, cyberattacks, left-right politics, the Global
  South, the working class, Marx-vs-Hayek pressures).
- `institutions.py`: each system's financial institutions (market: Reserve Bank, Budget Office,
  Revenue Service, Bankers' Association, rating agency; planned: State Bank, Planning Committee,
  Price Committee, Party Secretariat) are headed by agents with institution personas. Each budget
  they advise a tax rate; the minister blends their weighted advice with the mandate. LLM brains
  can speak for them (`PersonaBrains.advise_tax`); bad advice falls back to the rule.
- Tax systems differ (`policy.py`): market = progressive wage tax, preferential and partly deferred
  capital tax, VAT; planned = enterprise levy, hidden turnover tax, small personal tax (0 in North Korea).
- `independence.py`: four pillars per agent (economic agency from runway and skill, legal autonomy
  from the village's `freedom`, critical thinking, social resilience). Low freedom charges
  independent minds a non-conformity tax; critical thinkers blunt bots and outrage. Freedom is
  set by preset (stylised ordering), then reviewed weekly by the leader and Home Minister
  (`freedom_review`); the top-bar shows it read-only. `POST /policy/freedom` is for scripts.
- `command_economy.py`: planned-village compulsory labour (idle able adults assigned work,
  12% absenteeism) and compulsory state bonds that absorb the cash overhang.
- `health.py`: age health ceiling, illness by age, work strain (both villages).
- `conflict.py`: will to rule (ambition, ruler's hunger, lost land, resource desperation), war goals,
  intel from moles (noisy strength estimates), raids and land grabs, resource trade war. Spies in
  `espionage.py` build suspicion, go quiet, are exfiltrated or turned, and sabotage mines.
- `treasury.py`: each village's Treasurer (cabinet office) sets tax on budget days, pays public
  salaries (flat in the plan, merit in the market) and founds needed institutions (environment
  agency, consumer bureau, Party Control Commission) with an appointed head.
- `economy.py`: output booked to sectors (manufacturing, agriculture, product sales, science & tech,
  health, public, services, informal); growth stats (GDP week on week, population, birth rate,
  fertility rate per 100 adults 18-45); market-village marketing; pollution as an unpriced
  externality cleaned by regulation (market) or only by freedom to complain (planned).
- `family.py`: gender-neutral marriage (same-faith and similar-age preference), spouses share
  wealth, births come from couples; `power_hunger` drives candidacies and coup timing.
- LLM brains write and keep their own goal and (owners) their own ad budget; where freedom is
  below 0.5 the plan may overrule non-work choices, a free society never does.
- `resources.py`: a finite world stock (`SimConfig.world_resources`). Land extracts it into
  village stockpiles; output burns it and a shortfall cuts income. Scarcity escalates from trade
  (scarcity price) to a bidding scramble (past half depletion) to war: a starved side gains a war
  motive and raises tension; a victor plunders part of the loser's stockpile.
- Neutrality: no faith, ideology or nation is coded as inherently violent or corrupt.
  A racket forms around whichever house of worship is richest; a militant cell takes the
  identity its aggrieved recruits feel most strongly (any faith, ultra-nationalist or
  revolutionary). Grievance, not belief, drives militancy. All weights are stylised.
- Secrets: keys come from the shell or a git-ignored `.env` (template: `.env.example`),
  loaded by `app/envfile.py`. Never commit, print or log key values.

## Code quality
- `from __future__ import annotations`, full type hints, concise docstrings.
- Validate inputs and fail fast: tax rate must be within `0.0–0.95`
  (`ValueError` in the engine, HTTP 400/422 from the API).
- Dependencies: stdlib + FastAPI/Uvicorn/Pydantic, `websockets` (Uvicorn's WebSocket
  transport for `/ws`); `pytest` + `httpx` for tests.
  Frontend is vanilla HTML5 Canvas/CSS/JS with no CDN or build step.
- No dead code, speculative abstractions or unrelated refactors.

## Definition of done
Do not claim completion until all three pass with zero errors:

```bash
.venv/bin/pytest -v
.venv/bin/python run.py
.venv/bin/python experiments.py
```
