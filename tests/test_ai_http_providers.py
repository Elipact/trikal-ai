"""DeepSeek and OpenRouter adapters, provider choice and Setup switches. Every HTTP call goes to an
httpx MockTransport defined here; nothing reaches DeepSeek or OpenRouter. Keys are invented strings."""
import json
from datetime import datetime, timezone

import httpx
import pytest

from services import ai_gateway as G
from services import ai_providers_http as H
from services.ai_providers import ProviderError, ProviderIncomplete, ProviderRefused

DS_KEY = "sk-" + "d" * 32
OR_KEY = "sk-or-v1-" + "a" * 64
PASSAGE = b"Invented text. The fictional author says that Surya rules Simha."
ANSWER = json.dumps([{"subject": {"type": "Graha", "name": "Surya"}, "predicate": "RULES", "predicate_label": None,
                      "object": {"type": "Rashi", "name": "Simha"}, "claim_type": "traditional-interpretation",
                      "quote": "Surya rules Simha"}])


@pytest.fixture(autouse=True)
def no_env(monkeypatch):
    for v in ("ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(v, raising=False)


def mock(handler):
    seen = []

    def wrapped(request: httpx.Request):
        seen.append(request)
        return handler(request)
    return httpx.Client(transport=httpx.MockTransport(wrapped)), seen


def completion(content=ANSWER, finish="stop", usage=None, **extra):
    return {"choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": content}}],
            "usage": usage if usage is not None else {"prompt_tokens": 1000, "completion_tokens": 500,
                                                      "prompt_cache_hit_tokens": 200, "prompt_cache_miss_tokens": 800},
            **extra}


# ---- DeepSeek ------------------------------------------------------------------------------------

def test_deepseek_peak_hours():
    assert H.deepseek_is_peak(datetime(2026, 12, 9, 2, 0, tzinfo=timezone.utc))      # Wednesday 02:00 UTC
    assert H.deepseek_is_peak(datetime(2026, 12, 9, 9, 59, tzinfo=timezone.utc))
    assert not H.deepseek_is_peak(datetime(2026, 12, 9, 4, 0, tzinfo=timezone.utc))
    assert not H.deepseek_is_peak(datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc))
    assert not H.deepseek_is_peak(datetime(2026, 12, 12, 2, 0, tzinfo=timezone.utc))  # Saturday


def test_deepseek_request_and_cost(client, monkeypatch):
    client.put("/api/v1/setup/ai-key/deepseek", json={"key": DS_KEY})
    http, seen = mock(lambda r: httpx.Response(200, json=completion()))
    p = H.DeepSeekProvider(http=http)
    p.configure({"model": "deepseek-v4-pro"})
    monkeypatch.setattr(H, "deepseek_is_peak", lambda at: True)
    text, cost = p.send("PROMPT")
    req = seen[0]
    assert str(req.url) == "https://api.deepseek.com/chat/completions" and req.headers["authorization"] == "Bearer " + DS_KEY
    body = json.loads(req.content)
    assert body["model"] == "deepseek-v4-pro" and body["max_tokens"] == 32000 and body["messages"][0]["content"] == "PROMPT"
    assert text == ANSWER
    assert cost == pytest.approx(200 * 0.044e-6 + 800 * 1.32e-6 + 500 * 3.96e-6)
    monkeypatch.setattr(H, "deepseek_is_peak", lambda at: False)
    assert p.send("PROMPT")[1] == pytest.approx(cost / 2)                            # off-peak is half
    assert p.estimate_cost("x" * 1000) == pytest.approx(1000 * 1.32e-6 + 32000 * 3.96e-6)


@pytest.mark.parametrize("response,error", [
    (httpx.Response(402, json={"error": {"message": "Insufficient Balance"}}), ProviderError),
    (httpx.Response(401, json={"error": {"message": "bad key"}}), ProviderError),
    (httpx.Response(503, json={"error": {"message": "overloaded"}}), ProviderError),
    (httpx.Response(200, json=completion(finish="content_filter")), ProviderRefused),
    (httpx.Response(200, json=completion(finish="length")), ProviderIncomplete),
    (httpx.Response(200, json=completion(finish="insufficient_system_resource")), ProviderError),
    (httpx.Response(200, json=completion(content="   ")), ProviderError),             # JSON mode can blank the text
])
def test_deepseek_failures(client, response, error):
    client.put("/api/v1/setup/ai-key/deepseek", json={"key": DS_KEY})
    http, _ = mock(lambda r: response)
    with pytest.raises(error):
        H.DeepSeekProvider(http=http).send("x")


def test_deepseek_without_key_sends_nothing(monkeypatch):
    from services import keystore
    monkeypatch.setattr(keystore, "CURRENT", keystore.KeyStore(None))
    http, seen = mock(lambda r: httpx.Response(200, json=completion()))
    with pytest.raises(ProviderError):
        H.DeepSeekProvider(http=http).send("x")
    assert seen == []


def test_deepseek_balance_check(client):
    client.put("/api/v1/setup/ai-key/deepseek", json={"key": DS_KEY})
    http, seen = mock(lambda r: httpx.Response(200, json={"is_available": True, "balance_infos": [
        {"currency": "USD", "total_balance": "9.50", "granted_balance": "0", "topped_up_balance": "9.50"}]}))
    out = H.DeepSeekProvider(http=http).check()
    assert out["ok"] and "9.50 USD" in out["message"] and str(seen[0].url).endswith("/user/balance")


# ---- OpenRouter ----------------------------------------------------------------------------------

MODELS = {"data": [
    {"id": "vendor/good-model", "name": "Good Model", "context_length": 200000,
     "pricing": {"prompt": "0.000003", "completion": "0.000015"}},
    {"id": "openrouter/auto", "name": "Auto Router", "context_length": 200000, "pricing": {"prompt": "-1", "completion": "-1"}},
    {"id": "vendor/free-model", "name": "Free Model", "context_length": 32000, "pricing": {"prompt": "0", "completion": "0"}},
]}


def test_openrouter_model_list_skips_unpriced_routers(client):
    client.put("/api/v1/setup/ai-key/openrouter", json={"key": OR_KEY})
    http, seen = mock(lambda r: httpx.Response(200, json=MODELS))
    models = H.OpenRouterProvider(http=http).list_models()
    assert [m["id"] for m in models] == ["vendor/free-model", "vendor/good-model"]
    assert models[1]["usd_per_million"] == {"input": 3.0, "output": 15.0}
    assert str(seen[0].url) == "https://openrouter.ai/api/v1/models"
    assert H.OpenRouterProvider(http=http).list_models("good")[0]["id"] == "vendor/good-model"


def test_openrouter_request_uses_privacy_routing_and_reported_cost(client):
    client.put("/api/v1/setup/ai-key/openrouter", json={"key": OR_KEY})
    http, seen = mock(lambda r: httpx.Response(200, json=completion(usage={"prompt_tokens": 900, "completion_tokens": 300,
                                                                            "cost": 0.0072})))
    p = H.OpenRouterProvider(http=http)
    p.configure({"model": "vendor/good-model", "prompt_price": 3e-6, "completion_price": 15e-6})
    text, cost = p.send("PROMPT")
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == "https://openrouter.ai/api/v1/chat/completions"
    assert body["model"] == "vendor/good-model" and body["provider"] == {"data_collection": "deny"}
    assert body["max_completion_tokens"] == 16000 and cost == pytest.approx(0.0072) and text == ANSWER
    p.configure({"model": "vendor/good-model", "prompt_price": 3e-6, "completion_price": 15e-6, "privacy": "zdr"})
    p.send("PROMPT")
    assert json.loads(seen[1].content)["provider"] == {"data_collection": "deny", "zdr": True}
    p.configure({"model": "vendor/good-model", "prompt_price": 3e-6, "completion_price": 15e-6, "privacy": "any"})
    p.send("PROMPT")
    assert "provider" not in json.loads(seen[2].content)


def test_openrouter_errors_and_missing_model(client):
    client.put("/api/v1/setup/ai-key/openrouter", json={"key": OR_KEY})
    p = H.OpenRouterProvider(http=mock(lambda r: httpx.Response(200, json=completion()))[0])
    assert p.estimate_cost("x") == float("inf")                                       # no model -> refuse in the gate
    with pytest.raises(ProviderError):
        p.send("x")
    cfg = {"model": "vendor/good-model", "prompt_price": 3e-6, "completion_price": 15e-6}
    for resp, err in ((httpx.Response(200, json={"error": {"code": 502, "message": "down"}, "choices": []}), ProviderError),
                      (httpx.Response(403, json={"error": {"code": 403, "message": "moderation"}}), ProviderRefused),
                      (httpx.Response(503, json={"error": {"code": 503, "message": "no provider meets your routing"}}), ProviderError)):
        q = H.OpenRouterProvider(http=mock(lambda r, resp=resp: resp)[0])
        q.configure(cfg)
        with pytest.raises(err):
            q.send("x")


# ---- through the API -----------------------------------------------------------------------------

def test_key_formats_per_provider(client):
    assert client.put("/api/v1/setup/ai-key/openrouter", json={"key": "sk-" + "a" * 60}).status_code == 422
    assert client.put("/api/v1/setup/ai-key/openrouter", json={"key": OR_KEY}).status_code == 200
    assert client.put("/api/v1/setup/ai-key/deepseek", json={"key": DS_KEY}).status_code == 200
    assert client.put("/api/v1/setup/ai-key/deepseek", json={"key": "has space " + "x" * 30}).status_code == 422
    names = {p["name"]: p for p in client.get("/api/v1/setup/providers").json()["providers"]}
    assert names["deepseek"]["ready"] and not names["openrouter"]["ready"]
    assert names["openrouter"]["not_ready_because"] == "no model chosen" and "China" in names["deepseek"]["privacy"]


def test_choose_provider_models_and_send_with_deepseek(client, monkeypatch):
    client.put("/api/v1/setup/ai-key/deepseek", json={"key": DS_KEY})
    assert client.put("/api/v1/setup/active-provider", json={"provider": "nobody"}).status_code == 422
    assert client.put("/api/v1/setup/active-provider", json={"provider": "deepseek"}).json()["active"] == "deepseek"
    assert client.put("/api/v1/setup/providers/deepseek/config", json={"model": "gpt-x"}).status_code == 422
    client.put("/api/v1/setup/providers/deepseek/config", json={"model": "deepseek-v4-pro"})
    http, seen = mock(lambda r: httpx.Response(200, json=completion()))
    monkeypatch.setitem(G.PROVIDERS, "deepseek", H.DeepSeekProvider(http=http))
    r = client.post("/api/v1/setup/ai-test")
    assert r.status_code == 403 and seen == []                                         # closed policy still applies
    client.put("/api/v1/ai/policy", json={"allow_automated": True, "allowed_purposes": ["claim_extraction"],
                                          "monthly_budget": 5, "currency": "USD"})
    out = client.post("/api/v1/setup/ai-test").json()
    assert out["status"] == "answered" and out["provider"] == "deepseek" and out["cost"] > 0
    assert json.loads(seen[0].content)["model"] == "deepseek-v4-pro"
    status = client.get("/api/v1/setup/status").json()
    assert next(i for i in status["items"] if i["key"] == "ai_test")["state"] == "done"


def test_openrouter_model_choice_is_checked_against_the_list(client, monkeypatch):
    client.put("/api/v1/setup/ai-key/openrouter", json={"key": OR_KEY})
    http, _ = mock(lambda r: httpx.Response(200, json=MODELS))
    monkeypatch.setitem(G.PROVIDERS, "openrouter", H.OpenRouterProvider(http=http))
    assert len(client.get("/api/v1/setup/openrouter/models").json()) == 2
    assert client.put("/api/v1/setup/providers/openrouter/config", json={"model": "openrouter/auto"}).status_code == 422
    r = client.put("/api/v1/setup/providers/openrouter/config", json={"model": "vendor/good-model", "privacy": "zdr"}).json()
    entry = next(p for p in r["providers"] if p["name"] == "openrouter")
    assert entry["ready"] and entry["config"]["prompt_price"] == 3e-6 and entry["config"]["privacy"] == "zdr"
    assert client.put("/api/v1/setup/providers/openrouter/config", json={"privacy": "loose"}).status_code == 422


def test_sending_without_a_key_is_refused_before_any_call(client):
    client.put("/api/v1/ai/policy", json={"allow_automated": True, "allowed_purposes": ["claim_extraction"],
                                          "monthly_budget": 5, "currency": "USD"})
    sid = client.post("/api/v1/sources", files={"file": ("f.txt", PASSAGE)}, data={"title": "Fictional"}).json()["id"]
    chunk = client.get(f"/api/v1/ai/passages?source_id={sid}").json()[0]["chunk_id"]
    rid = client.post("/api/v1/ai/requests", json={"source_id": sid, "chunk_id": chunk, "provider": "deepseek"}).json()["id"]
    r = client.post(f"/api/v1/ai/requests/{rid}/send")
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_api_key"


def test_switches_change_behaviour_without_restart(client):
    big = b"x" * 1_500_000
    s = client.put("/api/v1/setup/switches", json={"max_upload_mb": 1}).json()
    assert s["switches"]["max_upload_mb"] == 1
    assert client.post("/api/v1/sources", files={"file": ("big.txt", big)}, data={"title": "Big"}).status_code in (413, 422)
    client.put("/api/v1/setup/switches", json={"max_upload_mb": 5})
    assert client.post("/api/v1/sources", files={"file": ("big.txt", big)}, data={"title": "Big"}).status_code == 201
    assert client.put("/api/v1/setup/switches", json={"max_upload_mb": 500}).status_code == 422
    assert client.put("/api/v1/setup/switches", json={"enable_url_ingestion": True}).json()["switches"]["enable_url_ingestion"]
    assert client.get("/api/v1/system/status").json()["url_ingestion"] == "enabled"
    out = client.put("/api/v1/setup/switches", json={"backup": True, "outcome_reminders": True}).json()
    assert out["switches"]["backup"] and out["switches"]["outcome_reminders"]
    assert next(i for i in out["items"] if i["key"] == "backups")["state"] == "done"
    assert client.put("/api/v1/setup/switches", json={"backup": "maybe"}).status_code == 422
