# Village Economy Sim — Planned vs Market, live

An agent-based simulation of two rival villages, a **planned economy** ("Redwood Commons") and a **market economy** ("Ironport Exchange"), that compete every day on output, wealth, survival and growth. Every action is visible in the browser. Agents walk to work, innovate, rest, pay tax, marry, spy, strike, migrate across the border bridge, go to war and die. Taxes, rations, bailouts, ad campaigns and resource sales show up as coins flying across the canvas.

Agents are optionally driven by **open-weight LLM "brains"** (DeepSeek, Groq or OpenCode). Each agent explains its choice in its own words, keeps its own goal and remembers what happened to it. With the brains off, everything runs on deterministic, seeded rules and costs nothing.

![Overview of the two villages on day 60](docs/images/overview.png)

> **A model, not a verdict.** Country presets, faith shares, personas and trait biases are *stylised* orderings meant to make trade-offs visible, not measured statistics. No faith, ideology or nation is coded as inherently violent or corrupt: militancy, corruption and repression come from the same rules (grievance, power, freedom) on both sides.

---

## Contents

- [What you can watch](#what-you-can-watch)
- [Quick start](#quick-start)
- [The UI](#the-ui)
- [How a day works](#how-a-day-works)
- [What is modelled](#what-is-modelled)
- [Country presets](#country-presets)
- [LLM brains (optional)](#llm-brains-optional)
- [API](#api)
- [Command-line tools](#command-line-tools)
- [Project layout](#project-layout)
- [Testing and engineering rules](#testing-and-engineering-rules)
- [Further documentation](#further-documentation)
- [Licence](#licence)

---

## What you can watch

| Area | In the planned village | In the market village |
|---|---|---|
| **Work and pay** | Quotas, rations, state housing, guaranteed jobs | Wages, profits, rent, unemployment, homelessness |
| **Tax** | Enterprise levy, hidden turnover tax, small personal tax | Progressive income tax, lighter capital tax (partly deferred), VAT |
| **Who decides tax** | The State Bank, Planning Committee, Price Committee and Party Secretariat advise; the Finance Minister blends that with the Party plan | The Reserve Bank, Budget Office, Revenue Service, Bankers' Association and Rating Agency advise; the Treasury blends that with the election mandate |
| **Power** | A General Secretary, purges and coups | Elections, lobbying and a Mayor |
| **Typical failure** | Shortages, queues, black markets, rigidity | Booms and crashes, inequality, debt, lobbying |
| **Freedom** | Low by default: independent thinkers pay a "non-conformity tax", and the plan can overrule people's choices | High by default: nobody overrules people's choices, but losing your income does |

And between the two villages:
- a **border bridge** for migration;
- **trade and trade wars**;
- **spies** (5 planted on each side at the start);
- **propaganda and bot floods**;
- **armies and wars over land**;
- a **finite world stock of resources** that triggers a scramble and then a fight once half is gone;
- a **Global South** both sides court;
- **technology eras**.

---

## Quick start

Requirements: Python 3 (developed and tested on Python 3.15) and the packages in `requirements.txt`. No Node, no build step, and the UI works offline.

```bash
git clone https://github.com/chan4kum/village-economy-sim.git
cd village-economy-sim
python -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Run the visual simulation:

```bash
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Then open <http://127.0.0.1:8000>. It starts playing immediately. Use **Space** to pause or play and **→** to step one day.

Optional: copy `.env.example` to `.env` to turn on the LLM brains or an AI Mayor (see [LLM brains](#llm-brains-optional)). Without it, everything runs on rules.

---

## The UI

### The world canvas
The left half is the planned village, the right half is the market village, and the **border bridge** runs between them.

**Zones in each village:**
- **Planned:** State Factory, Party Hall, Ration Queue, State Housing, Black Market Alley.
- **Market:** City Hall, Private Firms, Innovation Lab, Bank & Exchange, Rental Housing, Homeless.
- **Both:** Faith, Nation & Shadows, and a Graveyard.

**Agents:**
- Each agent is a moving dot with a name, a health bar and a wealth badge.
- Glyphs mark roles: 👑 leader, 🎖 minister, ★ cadre, 💼 capitalist, 🔑 landlord and 🏛 institution head.

**Panels between the villages:**
- **Exchange & Trade**: exchange rate, tension, tariffs, offshored factories.
- **The Wider World**: technology era, the Global South slider, and the world's remaining resources with their price.

### Dashboard: scoreboard, verdict, cabinets, tax council and trends

![Scoreboard, verdict, cabinets, tax council and charts](docs/images/dashboard.png)

**Scoreboard sections:**
- output and wealth;
- people;
- system stress;
- faith, nation and shadows;
- ideas and class;
- growth and family;
- resources and conflict;
- tax system;
- output by sector (manufacturing, agriculture, product sales, science & tech, health, public sector, services, informal).

**Other panels:**
- A **Day-100 verdict** scores both systems across six balanced categories.
- The **cabinet and tax-council** panel shows every institution's advice, with 🧠 when an LLM wrote it.
- Trend charts compare GDP and private wealth over time.

### Agent inspector
Click any agent to see:
- their persona, faith and traits;
- their goal and family;
- their four independence pillars (economic, legal, critical thinking, social);
- their politics, health, energy and loyalty;
- their last five events.

<img src="docs/images/agent-inspector.png" alt="Agent inspector card" width="420">

### Controls (top bar)
- **Playback:** Play/Pause; speed 0.5×, 1×, 2× or 5×; Step 1 Day; +10 Days.
- **Events and setup:** Trigger Shock, Reset, and a country preset for each side.
- **Per-village sliders:** tax and freedom.
- **Live Action Feed:** colour-coded badges for 70+ event types, with filters.

### Country presets: China vs India

![China vs India on day 60](docs/images/china-vs-india.png)

---

## How a day works

```mermaid
flowchart TD
    A[1 · Governance<br/>leaders, cabinets, institutions, elections or purges, AI mayor] --> B[2 · Actions<br/>every agent: work, innovate, rest, black market, strike, lobby, migrate<br/>rules or LLM brain]
    B --> C[3 · Economy<br/>wages, profits, quotas, then taxes, stipends, bailouts, bonuses]
    C --> D[4 · Living<br/>food, housing, health, ageing, death; faith, rackets, deep state; freedom and family]
    D --> E[5 · Births<br/>mostly to married couples]
    E --> F[6 · World<br/>trade and tension, eras, labour, cyber, Global South,<br/>army, land, resources, war, spies, media, migration]
    F --> G[7 · Close<br/>marketing, sectors, pollution, prices and markets, metrics, daily winner]
    G -->|next day| A
```

Every step returns a list of structured `DayEvent`s, each with a day, type, village, message, agent, amount and data. The UI turns these into animations, and the feed shows them as text.

---

## What is modelled

Each topic lives in its own small module, and the engine only wires them together. See [docs/MECHANICS.md](docs/MECHANICS.md) for the rules and numbers.

| Topic | Module | Highlights |
|---|---|---|
| Decisions | `actions.py`, `llm_agents.py` | Incentive-scored actions; optional LLM brains with memory, thoughts, own goals and owners' ad budgets |
| Tax systems | `policy.py`, `institutions.py`, `cabinet.py` | Progressive, capital and VAT taxes against levy, turnover and personal tax; institution personas advise and ministers decide weekly |
| Governance | `governance.py`, `cabinet.py`, `deep_state.py` | Party rule with coups and purges against elections and lobbying; ministers' competence; the deep state |
| Living | `living.py` | Rations and state housing against rent, homelessness and medical debt |
| Markets | `engine.py`, `trade.py`, `globalisation.py` | Banks, credit, inflation, share bubbles and crashes; trade, tariffs, embargoes and smuggling; offshoring |
| Sectors and growth | `economy.py` | Output by sector; GDP and population growth; birth and fertility rates; marketing; pollution |
| Family and ambition | `family.py` | Marriage, spouses supporting each other, births to couples; hunger to rule drives candidacies and coups |
| Independence | `independence.py` | Economic, legal, critical-thinking and social pillars; non-conformity tax; Freedom sliders |
| Faith | `religion.py` | Six major faiths, houses of worship, charity, conversion rackets, land mafia |
| Nation and war | `nation.py`, `upheaval.py` | Nationalism, conservatism, imperialism; armies (at least 5 soldiers); wars, land, occupation; militancy from grievance; revolution and reform |
| Cold war | `espionage.py`, `media.py` | 5 spies planted on each side; technology theft, leaks, sabotage; propaganda, bots, deepfakes; critical thinkers resist |
| World | `world.py`, `resources.py` | Technology eras, cyberattacks, left–right politics, Global South, labour and automation, Marx vs Hayek gaps, fragility and collapse warnings; **finite resources → trade → bidding scramble → resource wars** |
| Scoring | `metrics.py`, `verdict.py` | Gini, survival, free-riding; a balanced six-category verdict |

---

## Country presets

**Planned side:**
- Textbook planned economy
- Soviet Union (historical)
- North Korea
- Cuba
- Laos
- Vietnam
- China

**Market side:**
- Textbook free market
- United States
- Singapore
- Switzerland
- Sweden (Nordic model)
- Denmark (flexicurity)
- India (mixed economy)

**What a preset sets:**
- tax band and personal tax;
- freedom;
- welfare and labour protection;
- market reform;
- age profile and fertility;
- faith mix and devotion;
- polarisation;
- work and innovation biases.

These are stylised orderings, for example "who taxes more" or "who is freer". They are not index scores.

---

## LLM brains (optional)

With brains on, the agents of each persona group in each village share one call per day to their mapped model. Each agent's reply includes:
- an **action**;
- a **private thought** (shown in the feed);
- a **goal** carried from day to day;
- for business owners, an **ad budget**.

**Plan overrule:** where freedom is below 50%, the plan may overrule a non-work choice (📋 in the feed). A free village never does.

**Institutions:** institution heads, such as the Reserve Bank and the State Planning Committee, also use their brain to advise on tax.

**Fallback:** if a call fails or a reply is invalid, that agent falls back to the rules for that decision.

Configure it in `.env` (git-ignored; start from `.env.example`). Only open-weight providers are supported, through OpenAI-compatible APIs:

```ini
DEEPSEEK_API_KEY=...
VILLAGE_BRAINS=on            # or a persona=provider:model map
VILLAGE_BRAINS_EVERY=1       # ask every N days, rules in between
VILLAGE_MAYOR=none           # optional AI mayor: none | deepseek | groq | opencode
```

**Cost:** in this project's runs, DeepSeek's flash model cost about **$0.001 per simulated day** for all personas. The page plays automatically, so pause it when you are not watching. See [docs/LLM_BRAINS.md](docs/LLM_BRAINS.md).

---

## API

FastAPI serves the UI and a small JSON API. All requests take JSON bodies; invalid values return HTTP 400 or 422.

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | The visual UI |
| GET | `/state` | Full state: villages, agents, metrics, history, latest events, world |
| POST | `/step`, `/step/{days}` | Advance 1 to 365 days; returns state and events |
| POST | `/policy/tax` | `{"village": "socialist", "rate": 0.4}` (0 to 0.95) |
| POST | `/policy/freedom` | `{"village": "capitalist", "freedom": 0.6}` (0 to 1) |
| POST | `/shock` | `{"kind": "drought" or "recession", "days": 3}` |
| POST | `/reset` | `{"seed": 7, "socialist_preset": "china", "capitalist_preset": "india"}` |
| GET | `/presets` | Available country presets |
| WS | `/ws` | Live stream: send `play` (with a speed), `pause`, `step`, `state`; receive a state after every day |

Details and examples are in [docs/API.md](docs/API.md).

---

## Command-line tools

```bash
.venv/bin/python run.py          # 30-day comparison table (seed 42)
.venv/bin/python experiments.py  # planned-side tax sweep, 10%–90%, 100 days x 5 seeds
```

Sample from `run.py`:

```text
After 30 days (seed 42)

Metric                     Redwood Commons   Ironport Exchange
--------------------------------------------------------------
Population                              27                  33
Daily earnings                        $105                $157
Gini                                 0.338               0.761
Survival rate                        87.9%               97.1%
Free-rider (rest) %                  55.6%               24.2%
Shortage index                       43.6%                0.0%
Homeless                              0.0%                9.1%
```

Sample from `experiments.py` (survival and wealth crossovers as the planned tax rises):

```text
  tax |  surv S  surv C |   wealth S   wealth C |  pop S  pop C
  10% |   87.9%   88.6% |     33,986     22,296 |   45.8   51.8
  50% |   89.4%   82.9% |     29,605     21,223 |   45.8   48.6
  90% |   78.6%   89.0% |      6,589     26,794 |   31.6   54.6
Wealth crossover: Redwood leads at 10%; flips at 60%->70% (Ironport leads from 70%)
```

---

## Project layout

```text
app/
  main.py          FastAPI app, REST endpoints and the /ws live stream
  engine.py        Simulation: the daily tick that wires every module together
  models.py        Agent, Village, DayEvent dataclasses
  actions.py       Incentive-driven action scores (rules)
  llm_agents.py    Per-persona LLM brains (optional)
  llm_mayor.py     Optional AI Mayor
  policy.py        Tax systems and transfers (pluggable)
  institutions.py  Financial institutions and the tax council
  cabinet.py       Ministers and budget reviews
  governance.py    Party rule against elections
  …                one module per topic (see the table above)
  static/index.html  Self-contained Canvas UI, no build step
tests/             pytest suite, written test-first
run.py             30-day CLI comparison
experiments.py     Tax-rate sweep
docs/              Architecture, mechanics, API and LLM guides, plus screenshots
```

---

## Testing and engineering rules

```bash
.venv/bin/pytest -v
```

**Test suite:** 254 tests across 31 test files cover:
- the models, metrics and policies;
- the engine;
- the API, including the WebSocket;
- each topic module.

**Engineering rules** (from [AGENTS.md](AGENTS.md)):
- **Test first:** a failing test, then the smallest code that passes, then a refactor.
- **Determinism:** every random draw comes from a seeded `random.Random`. A separate seeded stream keeps faith and mind draws from disturbing the main sequence. Tests never call the network: `tests/conftest.py` forces the brains off, and the LLM tests use fake models.
- **Lean:** the standard library, plus FastAPI, Uvicorn and Pydantic, and vanilla HTML, CSS and JS.
- **Done means** `pytest -v`, `run.py` and `experiments.py` all pass.

---

## Further documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): modules, data flow and how to plug in new rules.
- [docs/MECHANICS.md](docs/MECHANICS.md): the rules and numbers behind each system.
- [docs/API.md](docs/API.md): endpoints, request and response shapes, WebSocket protocol.
- [docs/LLM_BRAINS.md](docs/LLM_BRAINS.md): configuring models, the prompt contract, costs and fallbacks.
- [AGENTS.md](AGENTS.md): the engineering contract the code follows.

---

## Licence

[MIT](LICENSE) © 2026 Chandan Kumar
