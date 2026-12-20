# Architecture

## Design goals

- **Deterministic:** every random draw comes from a seeded `random.Random`.
  - The engine keeps three seeded streams: the main stream, plus separate `faith_rng` and `mind_rng`.
  - Adding faith or mindset features therefore doesn't change the main economy's sequence.
  - With the same seed and the same code you always get the same run.
- **One topic per module:** the engine calls small, mostly pure step functions. Each takes villages and a seeded RNG and returns `DayEvent`s.
- **Pluggable decisions:**
  - `Simulation(decision_model=...)` accepts any object with `choose(agent, ctx, rng)`.
  - The rule-based scorer and the LLM `PersonaBrains` both fit. An LLM mayor plugs into `policy.py` without touching the engine.
- **Every action is an event:** the UI is driven entirely by the structured event list, so anything the engine does can be animated or filtered.
- **Few dependencies:** the standard library plus FastAPI, Uvicorn and Pydantic on the server. The frontend is a single HTML file using Canvas, CSS and JS.

## Module map

```mermaid
flowchart LR
    subgraph Web
      UI[static/index.html<br/>Canvas UI]
      API[main.py<br/>REST + /ws]
    end
    subgraph Core
      ENG[engine.py<br/>Simulation.step]
      MOD[models.py<br/>Agent · Village · DayEvent]
    end
    subgraph Decisions
      ACT[actions.py rules]
      LLM[llm_agents.py brains]
      MAY[llm_mayor.py]
    end
    subgraph Economy
      POL[policy.py taxes]
      INS[institutions.py]
      CAB[cabinet.py]
      TRS[treasury.py]
      LIV[living.py]
      CMD[command_economy.py]
      ECO[economy.py sectors]
      TRD[trade.py · globalisation.py]
      RES[resources.py]
    end
    subgraph Society
      GOV[governance.py]
      FAM[family.py]
      HLT[health.py]
      IND[independence.py]
      REL[religion.py · deep_state.py]
      UPH[upheaval.py]
    end
    subgraph Geopolitics
      NAT[nation.py war]
      ESP[espionage.py]
      CON[conflict.py]
      MED[media.py]
      WLD[world.py]
    end
    UI <--> API --> ENG
    ENG --> MOD
    ENG --> ACT & LLM & MAY
    ENG --> POL & INS & CAB & TRS & LIV & CMD & ECO & TRD & RES
    ENG --> GOV & FAM & HLT & IND & REL & UPH
    ENG --> NAT & CON & ESP & MED & WLD
    ENG --> MET[metrics.py · verdict.py]
```

## Data model (`app/models.py`)

- **`Agent`:**
  - **Basics:** id, name, village, age, health, energy, wealth, skill, alive.
  - **Economy:** role (worker, capitalist, landlord, cadre…), persona, office or institution, debt and shares.
  - **Beliefs:** faith and devotion; nationalism, conservatism, imperialism and competitiveness; left–right lean.
  - **Mind:** critical thinking and resilience.
  - **Family:** spouse, hunger to rule.
  - **Loyalties:** soldier, mole (spy) for the rival.
  - **Thinking:** last thought, own goal, ad budget.
  - **Memory:** a short personal history.
- **`Village`:**
  - **Economy:** policy, treasury, prices and banking.
  - **Power:** plan or election state, stability, trust, polarisation, deep state.
  - **Territory and army:** land parcels, military fund.
  - **Society and resources:** freedom, pollution, resource stockpile.
  - **Counters** for every kind of event.
- **`DayEvent`:** day, type (one of 74 `EVENT_TYPES`), village, message, agent id and name, amount, and a free-form `data` dict.

## The daily tick (`Simulation.step`)

1. **Governance:**
   - leaders, plans, elections, coups;
   - cabinets and financial institutions; on budget days, the tax council and budget review;
   - the optional AI mayor.
2. **Actions:** each agent chooses and performs an action. LLM brains are planned once per persona group, then `choose` validates each pick.
3. **Economy:**
   - output is settled (wages, profits, quotas);
   - then taxes by kind, stipends, bailouts and bonuses.
4. **Living:**
   - food, housing, health, medicine, ageing, deaths;
   - faith, rackets, the deep state;
   - the non-conformity tax; family.
5. **Births.**
6. **World:**
   - trade tension and incidents, eras, labour, theory gauges;
   - cyber, the Global South;
   - armies, land;
   - **resources** (extract, consume, trade, war motive), war, upheaval;
   - spies, media, collapse watch, migration.
7. **Close:**
   - marketing, metrics;
   - sectors, pollution, growth accounts;
   - prices, inflation, asset markets;
   - realism metrics, daily winner, history.

`state()` packs this into one JSON document. It holds the villages and their agents, each agent with its independence pillars; metrics; institutions; the world, including eras and resources; the scorecard; and the latest events.

## Adding a new mechanic

1. **Write a failing test** in `tests/test_<topic>.py`. Use small hand-built `Village` and `Agent` fixtures, plus one engine-level test.
2. **Add a module** `app/<topic>.py` with a step function, `step(day, village(s), ..., rng) -> list[DayEvent]`, and a metrics or `describe` helper. Name the constants at the top.
3. **Add fields:** any new state goes on `Agent` or `Village` with a default, and into `to_dict` if the UI needs it. Add new event types to `EVENT_TYPES`.
4. **Wire it in `engine.py`:** call the step in the right phase and expose its metrics through `_realism_metrics`.
5. **UI:**
   - add a scoreboard row;
   - add the event type with its colour to a feed group in `TYPE_GROUPS`;
   - add a choreography line (`for (const e of G("TYPE")) at(...)`).
6. **Check balance** over 100 days on several seeds, then run the gate: `pytest -v`, `run.py`, `experiments.py`.

## Front end (`app/static/index.html`)

- **Data:** a single page with no build step. A WebSocket (`/ws`) streams a fresh state every simulated day while playing, and REST calls handle controls.
- **Animation:**
  - each day's events are grouped by type and scheduled on a short timeline: actions, then money, then life, then world;
  - sprites interpolate between zones;
  - particles show coins, bullets, ads and resource shipments.
- **Panels:** the scoreboard, verdict, cabinet and tax-council panels, inspector and feed are rebuilt from state on every update.
