# LLM brains

The simulation runs fully on deterministic rules. Optionally, open-weight language models can **think for the agents** (persona brains) or **govern a village** (AI mayor). This project deliberately supports only open-weight models behind OpenAI-compatible APIs.

| Provider | Base URL | Key variable | Default model |
|---|---|---|---|
| `deepseek` | `https://api.deepseek.com` | `DEEPSEEK_API_KEY` | `deepseek-v4-pro` |
| `groq` | `https://api.groq.com/openai/v1` | `GROQ_API_KEY` | `openai/gpt-oss-120b` |
| `opencode` | `https://opencode.ai/inference/go/openai/v1` | `OPENCODE_API_KEY` | `deepseek-v4-pro` |

## Setup

```bash
cp .env.example .env     # .env is git-ignored: keep real keys only there
```

```ini
DEEPSEEK_API_KEY=your-key
VILLAGE_BRAINS=on              # off | on | "persona=provider:model; persona=provider:model"
VILLAGE_BRAINS_EVERY=1         # ask every N days; rules decide in between
VILLAGE_MAYOR=none             # none | deepseek | groq | opencode
```

**Key handling:**
- Shell exports take precedence over `.env`.
- If a mapped provider's key is missing, startup fails with a clear error. It never fails silently.

**Overriding personas:** use `VILLAGE_BRAINS`, for example:

```ini
VILLAGE_BRAINS="official=deepseek:deepseek-flash; merchant=deepseek:deepseek-flash"
```

**Rate limits:** Groq's free tier hits HTTP 429 at live speed. Mapping those personas to `deepseek-flash` avoids it.

## How a brain decides

**One call per group:** each day, the agents of each **persona group** in each village share one call (in parallel). For example, all of one village's entrepreneurs go in one call.

**The system prompt describes:**
- the persona;
- the village's tax, safety net, prices, war, militancy, deep state, territory, profit share, plan shortages and freedom;
- what every trait means.

**Each agent gets one line of JSON with:**
- age, health, energy, wealth, skill, role, office, loyalty, housing and debt;
- yesterday's action, income and thought, and the agent's **own goal**;
- recent personal events (memory);
- faith, mindsets and left–right lean;
- critical thinking, resilience, marriage and hunger to rule;
- soldier or secret-mole status;
- the **actions allowed today**.

**The model replies** with, for each id:

```json
{"action": "innovate", "thought": "first-person reason (≤15 words)",
 "goal": "longer-term goal (≤12 words)", "ad_spend": 8}
```

**How replies are checked** (`PersonaBrains.choose`):
- **Validation:** unknown ids, invalid actions or bad JSON fall back to the rule-based scorer for that agent.
- **Exhaustion:** an exhausted agent (energy below 15) rests whatever the model says.
- **Plan overrule:** where the village's freedom is below 0.5, the plan may overrule any choice other than work or rest, with probability `(0.5 − freedom) × 1.2`. The agent works instead, and the feed marks it 📋. A free village never overrules.
- **Goals and ad budgets:** goals are kept on the agent and shown in the inspector. Owners' `ad_spend` is clamped to $0–20 and replaces the rule-of-thumb ad budget.

**Institutions:** institution heads (Reserve Bank, State Planning Committee and so on) are asked separately to advise a tax rate with a reason (`advise_tax`). Their advice is used only if it is a valid number inside the village's tax band; otherwise the institution's rule of thumb is used.

## Cost and safety

- **Cost:** in this project's runs, DeepSeek's flash model cost about **$0.001 per simulated day** with every persona mapped to it.
- **Auto-play:** the page plays as soon as it opens, so pause it when you aren't watching.
- **No network in tests:** `tests/conftest.py` forces `VILLAGE_BRAINS=off` and `VILLAGE_MAYOR=none`, and the LLM tests inject fake models.
- **Never commit keys:** `.gitignore` excludes `.env` and `.env.*` except `.env.example`.
