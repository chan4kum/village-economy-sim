"""Optional "AI Mayor" backed by open-weight LLMs on OpenAI-compatible APIs.

Disabled unless you opt in, so the simulation itself makes no network calls and
costs nothing. Supported providers (no Anthropic/OpenAI API billing):

* ``deepseek`` - DeepSeek V4 Pro on DeepSeek's own API (``DEEPSEEK_API_KEY``).
* ``opencode`` - DeepSeek V4 Pro via OpenCode Go (``OPENCODE_API_KEY``). Go is meant for
  coding-agent traffic and needs an ``x-opencode-session`` header this client does
  not send, so it currently answers HTTP 400; prefer ``deepseek`` or ``groq``.
* ``groq``     - GPT-OSS 120B (open weights) on GroqCloud (``GROQ_API_KEY``).

Keys can be exported in the shell or put in a git-ignored ``.env`` file in the
project root (see ``.env.example``); ``app.envfile`` loads it at start-up.

Enable for the web app with environment variables::

    VILLAGE_MAYOR=opencode OPENCODE_API_KEY=... uvicorn app.main:app --port 8000
    VILLAGE_MAYOR=groq GROQ_API_KEY=... VILLAGE_MAYOR_VILLAGES=socialist uvicorn app.main:app

or for the CLI: ``python run.py --mayor opencode``.

Only the standard library is used (``urllib``). The mayor is consulted every
``every`` days, may move the tax rate by at most ``max_step``, and falls back to
"no change" on any network or parsing error so the simulation never stalls.
"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from typing import Any, Callable

from .models import Village

log = logging.getLogger(__name__)

#: Provider presets. ``extra`` is merged into every request body.
PROVIDERS: dict[str, dict[str, Any]] = {
    # Thinking off: V4 Pro otherwise spends the whole token budget reasoning and returns
    # empty content (finish_reason=length) for this simple decision.
    "deepseek": {"base_url": "https://api.deepseek.com", "model": "deepseek-v4-pro",
                 "key_env": "DEEPSEEK_API_KEY", "extra": {"thinking": {"type": "disabled"}}},
    "opencode": {"base_url": "https://opencode.ai/inference/go/openai/v1", "model": "deepseek-v4-pro",
                 "key_env": "OPENCODE_API_KEY"},
    "groq": {"base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b",
             "key_env": "GROQ_API_KEY"},
}

#: ``(messages) -> assistant text``; injectable so tests run without the network.
ChatFn = Callable[[list[dict[str, str]]], str]

SYSTEM_PROMPT = (
    "You are the elected mayor of {name}, a {ideology} village in an economic simulation. "
    "Each day agents work, innovate, rest or migrate; income is taxed into the treasury, which funds "
    "{policy}. Your goals: keep residents alive, grow the population and maximise earnings. "
    "You may change only the tax rate, by at most {max_step:.2f} from the current value. "
    'Reply with JSON only, no prose: {{"tax_rate": <number between 0 and 1>, "reason": "<one short sentence>"}}'
)


class LLMMayor:
    """A :class:`~app.policy.Mayor` that asks an open-weight LLM to set the tax rate."""

    def __init__(self, provider: str = "opencode", model: str | None = None, api_key: str | None = None,
                 base_url: str | None = None, every: int = 5, max_step: float = 0.1,
                 timeout: float = 45.0, chat: ChatFn | None = None) -> None:
        """Configure the mayor.

        Args:
            provider: Key of :data:`PROVIDERS` (``"deepseek"``, ``"groq"`` or ``"opencode"``).
            model: Override the provider's default model id.
            api_key: Override the key read from the provider's environment variable.
            base_url: Override the provider's OpenAI-compatible base URL.
            every: Consult the model once every this many days.
            max_step: Largest tax change allowed per decision.
            timeout: HTTP timeout in seconds.
            chat: Custom transport, mainly for tests.
        """
        if provider not in PROVIDERS:
            raise ValueError(f"unknown provider {provider!r}; choose from {sorted(PROVIDERS)}")
        preset = PROVIDERS[provider]
        self.provider = provider
        self.model = model or os.environ.get("VILLAGE_MAYOR_MODEL") or preset["model"]
        self.base_url = (base_url or preset["base_url"]).rstrip("/")
        self.api_key = api_key or os.environ.get(preset["key_env"], "")
        self.key_env = preset["key_env"]
        self.extra: dict[str, Any] = dict(preset.get("extra", {}))
        self.every = max(1, every)
        self.max_step = max_step
        self.timeout = timeout
        self._chat = chat or self._http_chat
        self.last_reason: str | None = None
        self.last_error: str | None = None
        if chat is None and not self.api_key:
            raise ValueError(f"set {self.key_env} to use the {provider} mayor")

    # ----------------------------------------------------------- transport
    def _http_chat(self, messages: list[dict[str, str]]) -> str:
        body = json.dumps({"model": self.model, "messages": messages, "temperature": 0.3,
                           "max_tokens": 2000, **self.extra}).encode()
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions", data=body, method="POST",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                     "User-Agent": "village-sim/1.0"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.load(resp)
        return data["choices"][0]["message"].get("content") or ""

    # -------------------------------------------------------------- mayor
    def build_messages(self, village: Village, metrics: dict[str, Any], day: int) -> list[dict[str, str]]:
        """Prompt describing the village's current situation."""
        policy = ("equal stipends and survival bailouts" if village.policy.safety_net
                  else "a bonus for the top daily earners")
        system = SYSTEM_PROMPT.format(name=village.name, ideology=village.ideology.lower(),
                                      policy=policy, max_step=self.max_step)
        keys = ("population", "daily_earnings", "earnings_per_capita", "total_wealth", "treasury", "gini",
                "avg_health", "survival_rate", "free_rider_ratio", "births", "deaths",
                "migrants_in", "migrants_out", "wins")
        facts = {k: metrics.get(k) for k in keys}
        user = (f"Day {day}. Current tax rate: {village.tax_rate:.2f}.\n"
                f"Yesterday's metrics: {json.dumps(facts)}\nDecide today's tax rate.")
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def parse(self, text: str, current: float) -> tuple[float, str] | None:
        """Extract ``(tax_rate, reason)`` from the model reply, clamped to the allowed step."""
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return None
        try:
            obj = json.loads(match.group(0))
            rate = float(obj["tax_rate"])
        except (ValueError, KeyError, TypeError):
            return None
        rate = min(current + self.max_step, max(current - self.max_step, rate))
        return min(1.0, max(0.0, rate)), str(obj.get("reason", ""))[:200]

    def advise(self, village: Village, metrics: dict[str, Any], day: int) -> dict[str, float] | None:
        """Ask the model every ``every`` days; return ``{"tax_rate": x}`` or ``None``."""
        if day % self.every != 1 and self.every > 1:
            return None
        try:
            reply = self._chat(self.build_messages(village, metrics, day))
        except (urllib.error.URLError, TimeoutError, OSError, KeyError, ValueError) as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            log.warning("LLM mayor (%s) failed: %s", self.provider, self.last_error)
            return None
        parsed = self.parse(reply, village.tax_rate)
        if parsed is None:
            self.last_error = f"unparseable reply: {reply[:120]!r}"
            log.warning("LLM mayor (%s): %s", self.provider, self.last_error)
            return None
        rate, self.last_reason = parsed
        self.last_error = None
        if abs(rate - village.tax_rate) < 1e-6:
            return None
        return {"tax_rate": round(rate, 3)}


def mayors_from_env() -> dict[str, LLMMayor]:
    """Build mayors from ``VILLAGE_MAYOR`` / ``VILLAGE_MAYOR_VILLAGES``; empty dict when disabled."""
    provider = os.environ.get("VILLAGE_MAYOR", "").strip().lower()
    if not provider or provider == "none":
        return {}
    villages = os.environ.get("VILLAGE_MAYOR_VILLAGES", "socialist,capitalist")
    every = int(os.environ.get("VILLAGE_MAYOR_EVERY", "5"))
    return {v.strip(): LLMMayor(provider, every=every) for v in villages.split(",") if v.strip()}
