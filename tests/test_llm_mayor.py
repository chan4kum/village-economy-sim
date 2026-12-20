"""LLM mayor with an injected fake transport: never touches the network."""

from __future__ import annotations

import urllib.error

import pytest

from app.engine import SOCIALIST, Simulation
from app.llm_mayor import PROVIDERS, LLMMayor, mayors_from_env


def test_providers_are_open_weight_endpoints_only() -> None:
    assert set(PROVIDERS) == {"opencode", "groq", "deepseek"}
    assert PROVIDERS["opencode"]["model"] == "deepseek-v4-pro"
    assert PROVIDERS["deepseek"] == {"base_url": "https://api.deepseek.com", "model": "deepseek-v4-pro",
                                     "key_env": "DEEPSEEK_API_KEY",
                                     # Reasoning otherwise eats the whole token budget (finish=length, empty content).
                                     "extra": {"thinking": {"type": "disabled"}}}


def test_http_body_carries_provider_extras(monkeypatch: pytest.MonkeyPatch) -> None:
    import io
    import json as _json

    sent: dict = {}

    def fake_urlopen(req, timeout):
        sent["url"], sent["body"] = req.full_url, _json.loads(req.data)
        sent["auth"] = req.get_header("Authorization")
        return io.BytesIO(b'{"choices": [{"message": {"content": "{\\"tax_rate\\": 0.5}"}}]}')

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    reply = LLMMayor("deepseek", api_key="k")._http_chat([{"role": "user", "content": "hi"}])
    assert reply == '{"tax_rate": 0.5}'
    assert sent["url"] == "https://api.deepseek.com/chat/completions"
    assert sent["body"]["thinking"] == {"type": "disabled"} and sent["body"]["model"] == "deepseek-v4-pro"
    assert sent["auth"] == "Bearer k"
    LLMMayor("groq", api_key="k")._http_chat([])
    assert "thinking" not in sent["body"]


def test_deepseek_mayor_needs_its_own_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY"):
        LLMMayor("deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    assert LLMMayor("deepseek").base_url == "https://api.deepseek.com"


def test_decision_is_clamped_to_max_step_and_logged() -> None:
    calls: list = []

    def fake(messages):
        calls.append(messages)
        return 'thinking... {"tax_rate": 0.1, "reason": "cut taxes"}'

    sim = Simulation(seed=1, mayors={SOCIALIST: LLMMayor("opencode", chat=fake, every=5, max_step=0.1)})
    events = sim.run(6)
    assert len(calls) == 2  # days 1 and 6
    assert sim.villages[SOCIALIST].tax_rate == pytest.approx(0.5)
    assert sum(e.type == "MAYOR" for e in events) == 2
    assert "Redwood Commons" in calls[0][0]["content"]


@pytest.mark.parametrize("reply", ["no json", '{"tax_rate": "high"}', '{"reason": "x"}'])
def test_unparseable_reply_changes_nothing(reply: str) -> None:
    mayor = LLMMayor("groq", chat=lambda _: reply)
    sim = Simulation(seed=2, mayors={SOCIALIST: mayor})
    sim.step()
    assert sim.villages[SOCIALIST].tax_rate == 0.7 and mayor.last_error


def test_network_failure_does_not_stall_simulation() -> None:
    def boom(_):
        raise urllib.error.URLError("offline")

    mayor = LLMMayor("groq", chat=boom)
    sim = Simulation(seed=3, mayors={SOCIALIST: mayor})
    sim.run(2)
    assert sim.day == 2 and "offline" in mayor.last_error


def test_env_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VILLAGE_MAYOR", raising=False)
    assert mayors_from_env() == {}
    monkeypatch.setenv("VILLAGE_MAYOR", "opencode")
    monkeypatch.delenv("OPENCODE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENCODE_API_KEY"):
        mayors_from_env()
    monkeypatch.setenv("OPENCODE_API_KEY", "test-key")
    monkeypatch.setenv("VILLAGE_MAYOR_VILLAGES", "socialist")
    assert list(mayors_from_env()) == ["socialist"]
    with pytest.raises(ValueError):
        LLMMayor("ollama", chat=lambda _: "")
