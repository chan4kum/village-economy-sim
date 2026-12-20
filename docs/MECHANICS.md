# Mechanics

This document covers the rules behind each system and the constants that drive them. Constants are named in the code, so you can tune them in one place.

> Every number here is a **stylised setting** chosen to make trade-offs visible over a 100-day run. None of them is an empirical estimate.

## Defaults (`SimConfig` in `app/engine.py`)

| Setting | Default | Meaning |
|---|---|---|
| `population` | 24 per village | Starting residents |
| `socialist_tax` / `capitalist_tax` | 0.70 / 0.10 | Starting headline tax rates |
| `base_income` | $20 × skill | Base daily pay for hard work |
| `living_cost` | $10 a day | Food, housing and basics |
| `age_per_day` | 0.25 years | Ageing speed |
| `shock_every` / `shock_duration` | 15 / 3 days | Drought or recession cycle |
| `max_population` | 60 | Village cap |
| `birth_chance` / `birth_cost` | 0.3 / $25 | Daily birth chance (scaled by prosperity and fertility) and cost |
| `world_resources` | 1,200 units | Finite world stock of strategic resources |
| `verdict_day` | 100 | When the balanced verdict is final |
| `seed` | 42 | Every random draw is seeded |

## Actions

Each day every agent scores its options and picks one (`app/actions.py`). With LLM brains on, the model picks instead (see `LLM_BRAINS.md`).

**The options:**
- `work_hard`: steady pay.
- `innovate`: risky, but can raise skill.
- `rest`: recover energy and health.
- `black_market`, `strike` and `lobby`: only where they make sense.
- `migrate`: cross the bridge to the other village.

**What raises or lowers each score:**
- **Take-home pay:** the scores use pay after tax. In a progressive system, high-skill agents look at the top marginal rate.
- **Safety net:** an expected stipend makes resting more attractive.
- **Traits:**
  - competitiveness makes an agent work harder when the rival village is ahead;
  - conservatism makes innovation less attractive;
  - nationalism keeps people at home.
- **Village settings:** freedom raises the appeal of risky innovation, and country presets apply work and innovation biases.

## Tax systems

| | Planned village (`SocialistPolicy`) | Market village (`CapitalistPolicy`) |
|---|---|---|
| Main tax | **Enterprise levy**: `tax_rate` × output | **Progressive income tax**: no tax up to the living cost, `tax_rate` up to 4× it, and a top rate of `min(0.95, 2 × tax_rate)` above that |
| Second tax | **Personal tax** on what's left after the levy (8% by default; 13% USSR, 0% North Korea, 12% Vietnam, 15% China) | **Capital tax** on owners' profits and rents at `0.6 × tax_rate`; 30% of capital income is deferred (unrealised gains, borrowing against holdings) and not taxed that day |
| Consumption | **Turnover tax**: 15% of the living cost, built into prices; the Price Committee adjusts it (5–50%) | **VAT**: 5% of the living cost |
| Spending | Equal stipends and survival bailouts | Top-earner innovation bonus; welfare by preset |

**Who sets the rate** (`app/institutions.py`, `app/cabinet.py`):
1. Every 7 days each financial institution proposes a rate, at most 3 points from the current one.
2. Each proposal is weighted by the institution's clout × (0.5 + 0.5 × its head's competence).
3. The Finance or Treasury minister blends that 50/50 with the government's mandate (the Party plan, or the election winner's platform), then moves the tax at most 3 points.

**Market institutions:** Reserve Bank, Budget Office, Revenue Service, Bankers' Association, Credit Rating Agency.

**Planned institutions:** State Bank, State Planning Committee, State Price Committee, Party Secretariat (Economy).

**Who heads them:** the market village appoints by skill. The planned village appoints by cadre status and loyalty.

## Governance

### Planned village
- **Leader:** a General Secretary rules indefinitely.
- **Plans:** a new plan every 5 days.
- **Coups:** a rival strikes when their power exceeds the leader's by the coup margin. The margin is 1.15 at average hunger to rule and smaller for hungrier rivals (`family.coup_margin`).
- **Purges:** a purge follows 3 shortage days in a row, or stability below 25, once the leader has served 10 days.
- **Power formula:** loyalty, cadre rank, persona influence, crises survived, a little wealth, and hunger to rule.

### Market village
- **Elections** are held every 7 days.
- **Candidates:**
  - pro-business: the richest owner, platform tax −6 points;
  - pro-labour: the worker with the best mix of skill and ambition, platform tax +6 points;
  - centrist: added in villages of 6 or more.
- **Lobbying:** every $150 of lobby pressure cuts the tax target by 1 point and labour protection by 0.05.

## Living

### Planned village
- Output becomes food (`FOOD_FACTOR` 1.0).
- Everyone gets state housing.
- When the plan falls short, rations, queues and shortages follow.
- The state may spend up to 30% of its treasury a day importing grain.

### Market village
- People pay rent, and those who can't are evicted and become homeless.
- Above $300 of wealth people can afford private insurance ($1 a day premium).
- Uninsured treatment costs $25. Medical debt above $150 means bankruptcy.

## Markets and the wider economy

- **Finance:** banks, credit, inflation, interest rates (the target is 2% inflation; the neutral rate is 1%), share bubbles and crashes.
- **Cross-border trade:** a grain-for-goods caravan every 5 days, up to $150 and with a 10% tariff. An embargo starts at tension 0.7, after which only smuggling continues.
- **Offshoring:** once the planned side has reformed its market (30% or more), market firms can move factories into special zones.

## Sectors, growth and pollution (`app/economy.py`)

### Output by sector
- Output is booked to manufacturing, agriculture, product sales, science & tech, health, public sector, services or informal, depending on persona and action.
- Innovation always counts as science & tech.

### Growth figures
- GDP growth, week on week.
- Population growth over 30 days.
- **Birth rate:** births per 100 people per 30 days.
- **Fertility rate:** births per 100 adults aged 18–45 per 30 days. The model has no sexes, so this is a stand-in for the usual per-woman measure.

### Marketing
- This happens in the market village only.
- Owners spend up to $6 a day on ads, or their own LLM-chosen budget of $0–20, paid to local ad makers.
- The ads pull 1.2–2 times the spend in sales from shoppers.
- No money is created or destroyed; it moves towards owners.

### Pollution
- Manufacturing and agriculture emit.
- **Clean-up in the market village:** regulation, the average of labour protection and freedom.
- **Clean-up in the planned village:** only freedom to complain counts, at half weight, because the state is both producer and regulator.
- Health falls by 3 × pollution each day, and a smog alert fires at 15%.

## Family and ambition (`app/family.py`)

### Marriage
- Each day there is a 25% chance of one wedding among singles aged 20–55.
- Partners are weighted 3× for the same faith and for closeness in age.
- Marriage is gender-neutral. It ends when a spouse dies or emigrates.

### Couples
- The richer spouse passes 10% of the couple's wealth gap to the poorer one each day.
- Births come from a married couple whenever a qualifying couple exists.

### Hunger to rule
- It starts as a draw from 0.1–0.6, tilted by persona: ministers and ideologues higher, retirees lower.
- It feeds candidacies, power and coup timing.

## Personal independence (`app/independence.py`)

Four pillars, each from 0 to 1, with `overall` as their mean:

| Pillar | Source |
|---|---|
| Economic | 60% runway (savings minus debt, in days of living cost, full at 10 days) + 40% skill (full at skill 2) |
| Legal | The village's `freedom` (by preset, or the top-bar slider) |
| Epistemic | Critical thinking, drawn per agent and tilted by persona |
| Social | Resilience, drawn per agent and tilted by persona |

**Non-conformity tax:** when freedom is below 0.5, agents with critical thinking above 0.6 lose loyalty, and some lose energy to self-censorship. Resilience softens both.

**Media resistance:** a village of critical thinkers resists bots and outrage more; an average one behaves as before.

## Faith, deep state and upheaval

### Faith
- Six major faiths, plus none, with houses of worship, tithes, charity, conversion rackets and a land mafia.
- In the planned village, cadres and office holders are non-religious. Folk practitioners may worship quietly.
- Faith shares come from each preset's faith deck.

### Deep state
- An unelected power index. It acts on policy above 0.6.

### Upheaval
- **Militancy** comes from **grievance** (poverty, repression, humiliation, occupation), never from a faith's identity. Cells form above 0.25.
- **Counter-terrorism** fights militancy.
- **Revolution and reform** follow left–right lean and stability.

## Nation, war and land (`app/nation.py`)

### Mindsets
- Each agent carries nationalism, conservatism, imperialism and competitiveness.
- A village's ambition is 0.6 × average imperialism + 0.4 × average nationalism + 0.05 × parcels it claims back.

### Army
- The target is 4–16% of residents, depending on ambition, never fewer than **5** (`MIN_ARMY`), and 1.5× in wartime.
- Each soldier is paid $4 a day.
- Arms spending is 2–10% of the treasury.

### Land
- Villages start with **5** parcels.
- Each parcel yields $0.5 a day and extracts resources.

### War
- **Declaration needs all of:**
  - tension of 0.4 or more;
  - ambition above 0.38, plus any resource motive;
  - strength more than 1.15× the rival's;
  - at least 20 days since the last peace.
- **Battles** last at most 15 days.
- **The loser:**
  - pays 20% of its treasury as tribute;
  - cedes 1–2 parcels and keeps a claim to them;
  - loses **30% of its resource stockpile** to the victor.
- **Occupation:** a broken army also means 30 days of occupation.

## Espionage and media

### Spies
- Each side starts with **5 moles** inside the other: the rival's least loyal residents, never soldiers.
- **Getting caught:** each mole has a daily chance of `(0.003 + 0.012 × security)` of being caught, halved while tension is below 0.3 and they lie low.
- **What moles do:** once tension is above 0.3 they steal technology (from market to planned) or leak military secrets. The market side feeds flawed designs back as sabotage.

### Media
- **Planned village:** one voice, so trust is high but brittle.
- **Market village:** outrage builds polarisation; fact-checkers push back.
- **Tension:** bot floods hit both sides. Deepfakes appear the day before elections.

## The wider world (`app/world.py`)

### Technology eras
- Combined innovations move the world through four eras: Industrial (coal & iron), Mechanised (oil & steel), Space & computing (uranium & silicon) and Digital (rare earths & chips).
- Each era raises military technology.
- Cyberattacks begin in the digital era.

### Global South
- Every 10 days both sides court it, with investment from the market side and aid from the planned side.
- Alignment brings a small daily benefit.

### Labour
- Urbanisation turns farmers into factory workers.
- Strikes won add up to labour reforms.
- Automation arrives in the digital era.

### Theory gauges
- **Surplus value** (market profit share) pulls market workers left.
- The **calculation gap** (planned shortages without prices) pulls planned agents right.

### Fragility
- The fragility index is the mean of six things: shock, war, eroded trust, deep state, inequality and instability.
- At 0.6 or above, a one-time collapse warning fires and stability drops by 8.

## Finite resources (`app/resources.py`)

| Constant | Value | Role |
|---|---|---|
| `WORLD_RESOURCES` | 1,200 | Units in the ground; never replenished |
| `EXTRACT` | 1.2 a parcel a day | Digging capacity, so land matters |
| `NEED` | 0.01 per $ of GDP | Units the economy burns |
| `SHORT_HIT` | 0.5 | Income lost at a 100% shortfall |
| `BASE_PRICE` | $4 a unit | Rises × (1 + 3 × scarcity) |
| `SCRAMBLE` | 0.5 scarcity | Bidding for deposits starts |
| `CONTESTED` | 30% | Share of the rival's extraction the top bidder takes |
| `MOTIVE` | 0.6 × scarcity | Extra war ambition for a starved side |
| `PLUNDER` | 30% | Share of the loser's stockpile the victor seizes |

**How the contest escalates:**
1. **Trade:** a surplus side sells to a short side at the scarcity price, except during a war.
2. **Scramble:** past half depletion, both treasuries bid every day.
3. **War:** a starved side facing a better-stocked rival gains a war motive, and tension rises by 0.05 × scarcity a day.
4. **Exhaustion:** both sides live off their stockpiles.

**In 12 seeded runs of 150 days:**
- every run had trade and bidding wars;
- 4 had a war declared over resources (days 109–117);
- exhaustion came around day 100.

## Scoring

### Metrics
`metrics.py` computes the Gini coefficient, earnings per head, survival rate, average health and the free-rider (rest) ratio.

### Verdict
`verdict.py` scores both villages on six categories at day 100:
- wealth per person (including the treasury);
- daily earnings per person;
- survival rate;
- population against the start;
- equality;
- average health.
