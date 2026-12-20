"""HTTP API via FastAPI's TestClient."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app

EVENT_KEYS = {"day", "type", "village", "message", "agent_id", "agent_name", "amount", "data"}


@pytest.fixture()
def client() -> TestClient:
    c = TestClient(app)
    assert c.post("/reset", json={"seed": 42}).status_code == 200
    return c


def test_index_serves_canvas_ui(client: TestClient) -> None:
    r = client.get("/")
    assert r.status_code == 200 and "<canvas" in r.text and "text/html" in r.headers["content-type"]


def test_state_shape(client: TestClient) -> None:
    s = client.get("/state").json()
    assert s["day"] == 0
    assert set(s["villages"]) == {"socialist", "capitalist"}
    for v in s["villages"].values():
        assert {"agents", "graveyard", "metrics", "treasury", "policy"} <= v.keys()
        assert len(v["agents"]) == 24
        assert {"exchange_rate", "trade_tension", "queue_hours", "inflation", "bubble_ratio"} <= v["metrics"].keys()


def test_step_returns_populated_events(client: TestClient) -> None:
    s = client.post("/step").json()
    assert s["day"] == 1 and s["events"]
    for e in s["events"]:
        assert EVENT_KEYS <= e.keys()
    types = {e["type"] for e in s["events"]}
    assert "WINNER" in types and types & {"WORK", "INNOVATE", "REST"}


def test_step_many_days(client: TestClient) -> None:
    s = client.post("/step/5").json()
    assert s["day"] == 5 and s["days_advanced"] == 5 and len(s["history"]) == 5
    assert all(e["day"] == 5 for e in s["events"] if e["type"] != "SHOCK")


@pytest.mark.parametrize("days", [0, 366])
def test_step_rejects_out_of_range_days(client: TestClient, days: int) -> None:
    assert client.post(f"/step/{days}").status_code == 400


def test_policy_tax_valid(client: TestClient) -> None:
    r = client.post("/policy/tax", json={"village": "socialist", "rate": 0.4})
    assert r.status_code == 200 and r.json()["tax_rate"] == 0.4
    assert client.get("/state").json()["villages"]["socialist"]["policy"]["tax_rate"] == 0.4


@pytest.mark.parametrize("body", [
    {"village": "socialist", "rate": 0.96},
    {"village": "socialist", "rate": -0.1},
    {"village": "socialist"},
])
def test_policy_tax_invalid_rate(client: TestClient, body: dict) -> None:
    assert client.post("/policy/tax", json=body).status_code == 422


def test_policy_tax_unknown_village(client: TestClient) -> None:
    assert client.post("/policy/tax", json={"village": "atlantis", "rate": 0.2}).status_code == 400


def test_shock_then_step(client: TestClient) -> None:
    s = client.post("/shock").json()
    assert s["shock"]["active"] and s["shock"]["days_left"] == 3 and s["shock_event"]["type"] == "SHOCK"
    s = client.post("/step").json()
    assert any(e["type"] == "SHOCK" for e in s["events"]) and s["shock"]["days_left"] == 2


def test_reset(client: TestClient) -> None:
    client.post("/step/3")
    s = client.post("/reset").json()
    assert s["day"] == 0 and s["history"] == [] and s["events"] == []


def test_presets_listed_and_applied(client: TestClient) -> None:
    r = client.get("/presets")
    assert r.status_code == 200
    body = r.json()
    assert any(p["key"] == "china" for p in body["command"]) and any(p["key"] == "usa" for p in body["market"])
    r = client.post("/reset", json={"seed": 1, "socialist_preset": "cuba", "capitalist_preset": "singapore"})
    assert r.status_code == 200
    names = {k: v["name"] for k, v in r.json()["villages"].items()}
    assert "Cuba" in names["socialist"] and "Singapore" in names["capitalist"]
    assert r.json()["presets"] == {"socialist": "cuba", "capitalist": "singapore"}


def test_reset_rejects_unknown_preset(client: TestClient) -> None:
    assert client.post("/reset", json={"socialist_preset": "atlantis"}).status_code == 400
    assert client.post("/reset", json={"capitalist_preset": "china"}).status_code == 400


def test_websocket_streams_live_days(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        first = ws.receive_json()
        assert first["kind"] == "state" and "villages" in first["state"]
        ws.send_json({"cmd": "step", "days": 2})
        msg = ws.receive_json()
        assert msg["kind"] == "state" and msg["state"]["day"] == first["state"]["day"] + 2
        ws.send_json({"cmd": "play", "speed": 20})
        live = ws.receive_json()
        assert live["kind"] == "state" and live["state"]["day"] > msg["state"]["day"]
        ws.send_json({"cmd": "pause"})
        ws.send_json({"cmd": "bogus"})
        while (reply := ws.receive_json())["kind"] == "state":
            pass
        assert reply["kind"] == "error"
