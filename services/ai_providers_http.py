"""DeepSeek and OpenRouter adapters (owner's choice, 2026-12-09), over plain HTTPS with httpx.

Facts below come from the providers' own documentation, read on 2026-12-09:
- DeepSeek: https://api-docs.deepseek.com — POST https://api.deepseek.com/chat/completions, Bearer key,
  models `deepseek-flash` and `deepseek-v4-pro`, thinking on by default, usage fields
  prompt_cache_hit_tokens / prompt_cache_miss_tokens / completion_tokens, finish_reason values
  stop / length / content_filter / insufficient_system_resource / aborted, 402 = insufficient balance,
  GET /user/balance for the account balance. Prices per 1M tokens (shown as "$"), peak hours
  01:00-04:00 and 06:00-10:00 UTC on weekdays, off-peak half price.
- OpenRouter: https://openrouter.ai/docs — POST https://openrouter.ai/api/v1/chat/completions, Bearer key
  (sk-or-v1-…), usage.cost returned by default (credits = USD), provider routing
  `data_collection: "deny"` and `zdr: true`, GET /api/v1/models (pricing in USD per token),
  GET /api/v1/key, errors may also arrive inside a 200 body.

Nothing here decides whether to send: ai_gateway.send checks policy and budget first.
"""
from __future__ import annotations

from datetime import datetime, timezone

import httpx

from services.ai_providers import ProviderError, ProviderIncomplete, ProviderRefused

TIMEOUT = httpx.Timeout(600.0, connect=20.0)


def _key(name: str) -> str | None:
    from services import keystore
    return keystore.CURRENT.get(name)


def _error_text(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        err = body.get("error") if isinstance(body, dict) else None
        msg = err.get("message") if isinstance(err, dict) else err
        return str(msg or body)[:300]
    except ValueError:
        return resp.text[:300]


class _HttpProvider:
    key_name = ""
    currency = "USD"
    max_tokens = 16000

    def __init__(self, http: httpx.Client | None = None) -> None:
        self._http = http
        self.config: dict = {}

    def configure(self, config: dict) -> None:
        self.config = dict(config or {})

    def has_credentials(self) -> bool:
        return bool(_key(self.key_name))

    def _client(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(timeout=TIMEOUT)
        return self._http

    def _headers(self) -> dict:
        key = _key(self.key_name)
        if not key:
            raise ProviderError(f"No API key is set for {self.name}; add it in the Setup tab", 0.0)
        return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    def _post(self, url: str, body: dict) -> dict:
        try:
            resp = self._client().post(url, json=body, headers=self._headers())
        except httpx.HTTPError as exc:
            raise ProviderError(f"could not reach {self.name}: {type(exc).__name__}", 0.0) from exc
        if resp.status_code == 402:
            raise ProviderError(f"{self.name}: insufficient balance or credits ({_error_text(resp)})", 0.0)
        if resp.status_code == 401:
            raise ProviderError(f"{self.name} rejected the API key", 0.0)
        if resp.status_code == 403:
            raise ProviderRefused(f"{self.name} refused the request ({_error_text(resp)})", 0.0)
        if resp.status_code >= 400:
            raise ProviderError(f"{self.name} answered HTTP {resp.status_code}: {_error_text(resp)}", 0.0)
        try:
            return resp.json()
        except ValueError as exc:
            raise ProviderError(f"{self.name} returned something that is not JSON", 0.0) from exc

    def _get(self, url: str) -> httpx.Response:
        return self._client().get(url, headers=self._headers())

    def _finish(self, data: dict, cost: float) -> str:
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError(f"{self.name} returned no answer", cost)
        choice = choices[0]
        if choice.get("error"):
            raise ProviderError(f"{self.name}: {str(choice['error'])[:300]}", cost)
        reason = choice.get("finish_reason")
        if reason == "content_filter":
            raise ProviderRefused(f"{self.name} withheld the answer (content filter)", cost)
        if reason == "length":
            raise ProviderIncomplete(f"the reply was cut off at {self.max_tokens} tokens", cost)
        if reason not in (None, "stop"):
            raise ProviderError(f"{self.name} stopped early ({reason})", cost)
        text = (choice.get("message") or {}).get("content") or ""
        if not text.strip():
            raise ProviderError(f"{self.name} returned an empty answer", cost)
        return text


# ---- DeepSeek ------------------------------------------------------------------------------------

DEEPSEEK_URL = "https://api.deepseek.com"
# USD per token at PEAK rates (hit, miss, output); off-peak is half. Source: api-docs.deepseek.com pricing page.
DEEPSEEK_MODELS = {
    "deepseek-flash": {"label": "DeepSeek Flash (V4.1, cheaper)", "peak": (0.006e-6, 0.3e-6, 1.2e-6)},
    "deepseek-v4-pro": {"label": "DeepSeek V4 Pro (stronger)", "peak": (0.044e-6, 1.32e-6, 3.96e-6)},
}


def deepseek_is_peak(at: datetime) -> bool:
    """Weekdays 01:00-04:00 and 06:00-10:00 UTC. Chinese public holidays are off-peak, but are not
    known here, so they are charged at peak: the ledger errs towards spending too much."""
    at = at.astimezone(timezone.utc)
    return at.weekday() < 5 and (1 <= at.hour < 4 or 6 <= at.hour < 10)


class DeepSeekProvider(_HttpProvider):
    name = "deepseek"
    key_name = "deepseek"
    max_tokens = 32000            # thinking is on by default and counts towards this

    @property
    def model(self) -> str:
        m = self.config.get("model")
        return m if m in DEEPSEEK_MODELS else "deepseek-flash"

    def _prices(self, at: datetime) -> tuple[float, float, float]:
        hit, miss, out = DEEPSEEK_MODELS[self.model]["peak"]
        return (hit, miss, out) if deepseek_is_peak(at) else (hit / 2, miss / 2, out / 2)

    def estimate_cost(self, prompt: str) -> float:
        _, miss, out = DEEPSEEK_MODELS[self.model]["peak"]        # peak prices: an upper bound
        return round(len(prompt) * miss + self.max_tokens * out, 8)

    def send(self, prompt: str) -> tuple[str, float]:
        at = datetime.now(timezone.utc)
        data = self._post(DEEPSEEK_URL + "/chat/completions",
                          {"model": self.model, "messages": [{"role": "user", "content": prompt}],
                           "max_tokens": self.max_tokens, "stream": False})
        usage = data.get("usage") or {}
        hit_p, miss_p, out_p = self._prices(at)
        if "completion_tokens" in usage:
            hit = usage.get("prompt_cache_hit_tokens", 0) or 0
            miss = usage.get("prompt_cache_miss_tokens", (usage.get("prompt_tokens", 0) or 0) - hit) or 0
            cost = round(hit * hit_p + miss * miss_p + (usage.get("completion_tokens") or 0) * out_p, 8)
        else:
            cost = self.estimate_cost(prompt)
        return self._finish(data, cost), cost

    def check(self) -> dict:
        try:
            resp = self._get(DEEPSEEK_URL + "/user/balance")
        except (httpx.HTTPError, ProviderError) as exc:
            return {"ok": False, "message": str(exc) if isinstance(exc, ProviderError) else "Could not reach DeepSeek."}
        if resp.status_code == 401:
            return {"ok": False, "message": "DeepSeek rejected this key."}
        if resp.status_code != 200:
            return {"ok": False, "message": f"DeepSeek answered HTTP {resp.status_code}."}
        body = resp.json()
        bal = ", ".join(f"{b.get('total_balance')} {b.get('currency')}" for b in body.get("balance_infos", []))
        return {"ok": bool(body.get("is_available")),
                "message": ("Key accepted. Balance: " + (bal or "unknown")) if body.get("is_available") else
                           "Key accepted, but the balance is not enough for API calls (" + (bal or "0") + ")."}


# ---- OpenRouter ----------------------------------------------------------------------------------

OPENROUTER_URL = "https://openrouter.ai/api/v1"
OPENROUTER_PRIVACY = {
    "no_data_collection": {"label": "Only providers that do not store or train on your data (recommended)",
                           "provider": {"data_collection": "deny"}},
    "zdr": {"label": "Only zero-data-retention providers (strictest; fewer models work)",
            "provider": {"data_collection": "deny", "zdr": True}},
    "any": {"label": "Any provider OpenRouter chooses", "provider": {}},
}


def _price(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f >= 0 else None


class OpenRouterProvider(_HttpProvider):
    name = "openrouter"
    key_name = "openrouter"
    max_tokens = 16000

    @property
    def model(self) -> str | None:
        return self.config.get("model") or None

    def _ready(self) -> tuple[float, float]:
        p, c = _price(self.config.get("prompt_price")), _price(self.config.get("completion_price"))
        if not self.model or p is None or c is None:
            raise ProviderError("Choose an OpenRouter model in the Setup tab first", 0.0)
        return p, c

    def estimate_cost(self, prompt: str) -> float:
        try:
            p, c = self._ready()
        except ProviderError:
            return float("inf")                                   # no known price: the budget check refuses
        return round(len(prompt) * p + self.max_tokens * c, 8)

    def send(self, prompt: str) -> tuple[str, float]:
        p, c = self._ready()
        privacy = OPENROUTER_PRIVACY.get(self.config.get("privacy") or "no_data_collection",
                                         OPENROUTER_PRIVACY["no_data_collection"])
        body = {"model": self.model, "messages": [{"role": "user", "content": prompt}],
                "max_completion_tokens": self.max_tokens, "stream": False}
        if privacy["provider"]:
            body["provider"] = privacy["provider"]
        data = self._post(OPENROUTER_URL + "/chat/completions", body)
        usage = data.get("usage") or {}
        reported = _price(usage.get("cost"))
        if reported is not None:
            cost = round(reported, 8)
        elif "completion_tokens" in usage:
            cost = round((usage.get("prompt_tokens") or 0) * p + (usage.get("completion_tokens") or 0) * c, 8)
        else:
            cost = self.estimate_cost(prompt)
        if data.get("error"):
            raise ProviderError(f"openrouter: {str(data['error'])[:300]}", cost)
        return self._finish(data, cost), cost

    def check(self) -> dict:
        try:
            resp = self._get(OPENROUTER_URL + "/key")
        except (httpx.HTTPError, ProviderError) as exc:
            return {"ok": False, "message": str(exc) if isinstance(exc, ProviderError) else "Could not reach OpenRouter."}
        if resp.status_code == 401:
            return {"ok": False, "message": "OpenRouter rejected this key."}
        if resp.status_code != 200:
            return {"ok": False, "message": f"OpenRouter answered HTTP {resp.status_code}."}
        d = resp.json().get("data", {})
        left = d.get("limit_remaining")
        return {"ok": True, "message": "Key accepted. Used so far: " + str(d.get("usage")) + " USD" +
                ("" if left is None else f"; left on this key: {left} USD") +
                (" (free tier)" if d.get("is_free_tier") else "")}

    def list_models(self, query: str = "") -> list[dict]:
        resp = self._get(OPENROUTER_URL + "/models")
        if resp.status_code != 200:
            raise ProviderError(f"OpenRouter answered HTTP {resp.status_code} for the model list", 0.0)
        out = []
        for m in resp.json().get("data", []):
            pricing = m.get("pricing") or {}
            p, c = _price(pricing.get("prompt")), _price(pricing.get("completion"))
            if p is None or c is None:
                continue                                          # variable-price routers cannot be budgeted
            text = (m.get("id", "") + " " + m.get("name", "")).lower()
            if query and query.lower() not in text:
                continue
            out.append({"id": m.get("id"), "name": m.get("name"), "context_length": m.get("context_length"),
                        "prompt_price": p, "completion_price": c,
                        "usd_per_million": {"input": round(p * 1e6, 4), "output": round(c * 1e6, 4)}})
        return sorted(out, key=lambda m: m["id"] or "")
