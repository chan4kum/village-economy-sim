"""FastAPI backend: serves the visual UI and a small control API for the simulation."""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .engine import MAX_TAX_RATE, SimConfig, Simulation
from .envfile import load_env_file
from .llm_agents import brains_from_env
from .llm_mayor import mayors_from_env
from .presets import presets_for

STATIC_DIR = Path(__file__).parent / "static"
MAX_DAYS_PER_REQUEST = 365
MIN_SPEED, MAX_SPEED = 0.1, 50.0  # live-play days per second

app = FastAPI(title="Village Economy Simulation", version="1.0.0",
              description="Redwood Commons (socialist) vs Ironport Exchange (capitalist).")

load_env_file()  # optional project-root .env (keys, VILLAGE_MAYOR); shell variables win
_engine = Simulation(mayors=mayors_from_env(), decision_model=brains_from_env())
_lock = threading.Lock()


class TaxUpdate(BaseModel):
    """Body for ``POST /policy/tax``."""

    village: str = Field(..., description="'socialist' or 'capitalist'")
    rate: float = Field(..., ge=0.0, le=MAX_TAX_RATE, description="New tax rate between 0 and 0.95")


class FreedomUpdate(BaseModel):
    """Body for ``POST /policy/freedom``."""

    village: str = Field(..., description="'socialist' or 'capitalist'")
    freedom: float = Field(..., ge=0.0, le=1.0, description="Legal autonomy between 0 (closed) and 1 (open)")


class ShockRequest(BaseModel):
    """Body for ``POST /shock`` (all optional)."""

    kind: str | None = Field(None, description="'drought' or 'recession'; random if omitted")
    days: int = Field(3, ge=1, le=30)


class ResetRequest(BaseModel):
    """Body for ``POST /reset`` (all optional)."""

    seed: int | None = None
    population: int | None = Field(None, ge=2, le=60)
    socialist_tax: float | None = Field(None, ge=0.0, le=MAX_TAX_RATE)
    capitalist_tax: float | None = Field(None, ge=0.0, le=MAX_TAX_RATE)
    socialist_preset: str | None = Field(None, description="command-side country preset, e.g. 'china'")
    capitalist_preset: str | None = Field(None, description="market-side country preset, e.g. 'sweden'")


def _state() -> dict[str, Any]:
    return _engine.state()


def _snapshot() -> dict[str, Any]:
    with _lock:
        return _state()


def _advance(days: int) -> dict[str, Any]:
    """Step the shared engine under the lock and return the new state."""
    with _lock:
        total = sum(len(_engine.step()) for _ in range(days))
        state = _state()
        state["days_advanced"] = days
        state["total_events"] = total
        return state


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    """Serve the self-contained visual UI."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/state")
def get_state() -> dict[str, Any]:
    """Full simulation state, agents, metrics, recent history and the latest day's events."""
    with _lock:
        return _state()


@app.post("/step")
def step_one() -> dict[str, Any]:
    """Advance one day."""
    return step_days(1)


@app.post("/step/{days}")
def step_days(days: int) -> dict[str, Any]:
    """Advance ``days`` days; ``events`` holds the final day's events for animation."""
    if not 1 <= days <= MAX_DAYS_PER_REQUEST:
        raise HTTPException(400, f"days must be between 1 and {MAX_DAYS_PER_REQUEST}")
    return _advance(days)


@app.post("/policy/tax")
def set_tax(update: TaxUpdate) -> dict[str, Any]:
    """Change one village's tax rate immediately."""
    with _lock:
        if update.village not in _engine.villages:
            raise HTTPException(400, f"unknown village '{update.village}'")
        applied = _engine.set_tax(update.village, update.rate)
        return {"village": update.village, "tax_rate": applied, "state": _state()}


@app.post("/policy/freedom")
def set_freedom(update: FreedomUpdate) -> dict[str, Any]:
    """Change one village's freedom (rights to move, speak and own) immediately."""
    with _lock:
        if update.village not in _engine.villages:
            raise HTTPException(400, f"unknown village '{update.village}'")
        applied = _engine.set_freedom(update.village, update.freedom)
        return {"village": update.village, "freedom": applied, "state": _state()}


@app.post("/shock")
def shock(req: ShockRequest | None = None) -> dict[str, Any]:
    """Trigger an economic shock (default three days) starting with the next step."""
    req = req or ShockRequest()
    with _lock:
        event = _engine.trigger_shock(req.kind, req.days)
        state = _state()
        state["shock_event"] = event.to_dict()
        return state


@app.post("/reset")
def reset(req: ResetRequest | None = None) -> dict[str, Any]:
    """Reset the simulation, optionally with a new seed, population or tax rates."""
    global _engine
    req = req or ResetRequest()
    with _lock:
        cfg = SimConfig()
        for name in ("seed", "population", "socialist_tax", "capitalist_tax", "socialist_preset", "capitalist_preset"):
            value = getattr(req, name)
            if value is not None:
                setattr(cfg, name, value)
        try:
            _engine = Simulation(config=cfg, mayors=_engine.mayors, decision_model=_engine.decision_model)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return _state()


@app.get("/presets")
def presets() -> dict[str, list[dict[str, Any]]]:
    """Country presets for each side (stylised, not measured statistics)."""
    return {system: [p.to_dict() for p in presets_for(system)] for system in ("command", "market")}


@app.websocket("/ws")
async def live(ws: WebSocket) -> None:
    """Live stream. Client sends ``{"cmd": "play", "speed": d/s}``, ``pause``, ``step`` (``days``) or ``state``;
    the server pushes ``{"kind": "state", "state": ...}`` after every day while playing."""
    await ws.accept()
    inbox: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    async def reader() -> None:
        try:
            while True:
                await inbox.put(await ws.receive_json())
        except (WebSocketDisconnect, RuntimeError, ValueError):
            await inbox.put(None)

    task = asyncio.create_task(reader())
    playing, speed = False, 1.0
    try:
        await ws.send_json({"kind": "state", "state": _snapshot()})
        while True:
            try:
                msg = await asyncio.wait_for(inbox.get(), 1 / speed if playing else None)
            except asyncio.TimeoutError:
                await ws.send_json({"kind": "state", "state": await asyncio.to_thread(_advance, 1)})
                continue
            if msg is None:
                return
            cmd = msg.get("cmd") if isinstance(msg, dict) else None
            if cmd == "play":
                playing = True
                speed = min(MAX_SPEED, max(MIN_SPEED, float(msg.get("speed", speed))))
            elif cmd == "pause":
                playing = False
            elif cmd == "step":
                days = int(msg.get("days", 1))
                if not 1 <= days <= MAX_DAYS_PER_REQUEST:
                    await ws.send_json({"kind": "error", "error": f"days must be 1..{MAX_DAYS_PER_REQUEST}"})
                    continue
                await ws.send_json({"kind": "state", "state": await asyncio.to_thread(_advance, days)})
            elif cmd == "state":
                await ws.send_json({"kind": "state", "state": _snapshot()})
            else:
                await ws.send_json({"kind": "error", "error": f"unknown command {cmd!r}"})
    except WebSocketDisconnect:
        return
    finally:
        task.cancel()
