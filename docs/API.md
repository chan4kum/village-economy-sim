# API

The FastAPI app in `app/main.py` serves the UI at `/` and a small JSON API. Every request runs against one shared, lock-protected `Simulation`. Interactive OpenAPI docs are at `/docs` while the server runs.

```bash
.venv/bin/uvicorn app.main:app --port 8000
```

## REST endpoints

### `GET /state`
Returns the full current state. It does not advance the simulation.

Top-level keys:

| Key | Contents |
|---|---|
| `day` | Current day |
| `villages.socialist`, `villages.capitalist` | The village: its name, policy, agents (each with an `independence` block), metrics, institutions, cabinet, freedom, counters, houses of worship |
| `events` | The latest day's `DayEvent`s: `{day, type, village, message, agent_id, agent_name, amount, data}` |
| `history` | Recent daily metric snapshots, for the charts |
| `scorecard` | The balanced verdict, provisional until `verdict_day` |
| `winner` | The latest daily winner |
| `shock`, `war`, `globalisation` | Current shock, war room and offshoring state |
| `world` | Era, Global South, and resources: `world_resources`, `world_resources_initial`, `scarcity`, `resource_price` |
| `config`, `presets`, `brains` | Run settings, chosen presets, and LLM brain statistics (or `null`) |

### `POST /step` and `POST /step/{days}`
Advances 1 day, or `days` days (1–365), and returns the new state plus `days_advanced` and `total_events`.

```bash
curl -X POST localhost:8000/step/10
```

### `POST /policy/tax`
Overrides a village's tax rate until the next weekly budget review.

```bash
curl -X POST localhost:8000/policy/tax -H 'Content-Type: application/json' \
     -d '{"village": "socialist", "rate": 0.4}'
```

`rate` must be between 0 and 0.95 (422 otherwise). An unknown `village` returns 400. The response is `{village, tax_rate, state}`.

### `POST /policy/freedom`
Sets a village's legal autonomy: the rights to move, speak and own.

```bash
curl -X POST localhost:8000/policy/freedom -H 'Content-Type: application/json' \
     -d '{"village": "capitalist", "freedom": 0.6}'
```

`freedom` must be between 0 and 1 (422 otherwise). An unknown `village` returns 400. The response is `{village, freedom, state}`.

### `POST /shock`
Queues an economic shock that starts with the next step.

```json
{"kind": "drought", "days": 3}
```

`kind` is `drought` or `recession` (random if omitted), and `days` is 1–30. The response is the state plus `shock_event`.

### `POST /reset`
Starts a new world. All fields are optional:

```json
{"seed": 7, "population": 24, "socialist_tax": 0.7, "capitalist_tax": 0.1,
 "socialist_preset": "china", "capitalist_preset": "india"}
```

`population` is 2–60, and the tax rates are 0–0.95. An unknown preset returns 400.

### `GET /presets`
Returns the available country presets for each side, with labels and descriptions.

## WebSocket: `/ws`

This is the live stream the UI uses.

**Client to server** (JSON messages):

| Message | Effect |
|---|---|
| `{"cmd": "play", "speed": 1}` | Advance continuously at `speed` days per second |
| `{"cmd": "pause"}` | Stop advancing |
| `{"cmd": "step", "days": 5}` | Advance `days` days now |
| `{"cmd": "state"}` | Send the current state |

**Server to client:**
- `{"kind": "state", "state": {...}}` after every simulated day while playing, and in reply to `step` or `state`.
- `{"kind": "error", "error": "..."}` for bad commands.
