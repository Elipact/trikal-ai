"""Setup tab: key store, key handling through the API, status checklist, licence decision, AI test.
All keys here are invented strings; nothing reaches Anthropic."""
import json
import sys
from types import SimpleNamespace as NS

import pytest

from core import db
from services import ai_gateway as G
from services import ai_providers as P
from services import keystore, setup

FAKE = "sk-ant-test-" + "x" * 30 + "ABCD"


@pytest.fixture(autouse=True)
def no_env_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def test_memory_store_and_validation(tmp_path):
    ks = keystore.KeyStore(tmp_path)
    assert ks.describe("anthropic")["set"] is False and ks.get("anthropic") is None
    d = ks.set("anthropic", "  " + FAKE + "  ", remember=False)
    assert d["set"] and d["ends_with"] == "ABCD" and "until the server stops" in d["source"]
    assert ks.get("anthropic") == FAKE and not (tmp_path / keystore.FILE_NAME).exists()
    for bad in ("", "abc", "sk-ant-short", "sk-ant-" + "x" * 20 + " y", "sk-ant-" + "é" * 30, "sk-openai-" + "x" * 30):
        with pytest.raises(keystore.KeyError_):
            ks.set("anthropic", bad, remember=False)
    with pytest.raises(keystore.KeyError_):
        ks.set("nobody", FAKE, remember=False)
    assert ks.clear("anthropic")["set"] is False


def test_environment_variable_is_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE)
    d = keystore.KeyStore(tmp_path).describe("anthropic")
    assert d["set"] and "environment variable" in d["source"]


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows only")
def test_remembered_key_is_encrypted_and_survives_a_restart(tmp_path):
    ks = keystore.KeyStore(tmp_path)
    ks.set("anthropic", FAKE, remember=True)
    raw = (tmp_path / keystore.FILE_NAME).read_bytes()
    assert FAKE.encode() not in raw and b"ABCD" not in raw          # not stored in the clear
    again = keystore.KeyStore(tmp_path)                             # a new server process
    assert again.get("anthropic") == FAKE and "saved on this computer" in again.describe("anthropic")["source"]
    again.set("anthropic", FAKE, remember=False)                    # un-remember removes the file entry
    assert not (tmp_path / keystore.FILE_NAME).exists()
    assert keystore.KeyStore(tmp_path).get("anthropic") is None


def test_remember_is_refused_where_dpapi_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(keystore, "dpapi_available", lambda: False)
    with pytest.raises(keystore.KeyError_):
        keystore.KeyStore(tmp_path).set("anthropic", FAKE, remember=True)


def test_key_through_the_api_is_never_echoed_or_logged(client, settings):
    r = client.put("/api/v1/setup/ai-key/anthropic", json={"key": FAKE, "remember": False})
    assert r.status_code == 200 and FAKE not in r.text and r.json()["ends_with"] == "ABCD"
    s = client.get("/api/v1/setup/status")
    assert FAKE not in s.text and s.json()["items"][0]["state"] == "done"
    bad = client.put("/api/v1/setup/ai-key/anthropic", json={"key": "sk-ant-oops my key " + "y" * 20})
    assert bad.status_code == 422 and "y" * 20 not in bad.text
    conn = db.connect(settings.db_path)
    dump = json.dumps([dict(x) for x in conn.execute("SELECT * FROM audit_events").fetchall()], default=str)
    conn.close()
    assert FAKE not in dump and "ABCD" not in dump and "setup.ai_key.set" in dump
    assert client.delete("/api/v1/setup/ai-key/anthropic").json()["set"] is False
    assert client.delete("/api/v1/setup/ai-key/nobody").status_code == 404


def test_provider_uses_the_key_from_setup(client):
    client.put("/api/v1/setup/ai-key/anthropic", json={"key": FAKE})
    prov = P.ClaudeProvider()
    c1 = prov._get_client()
    assert c1.api_key == FAKE                                       # built with the Setup key; no request made
    assert prov._get_client() is c1                                 # reused while the key is unchanged
    other = FAKE[:-4] + "WXYZ"
    client.put("/api/v1/setup/ai-key/anthropic", json={"key": other})
    assert prov._get_client().api_key == other                      # a new key takes effect at once


def test_check_key(client, monkeypatch):
    assert setup.check_key() == {"ok": False, "message": "No key is set."}
    client.put("/api/v1/setup/ai-key/anthropic", json={"key": FAKE})
    import anthropic
    seen = {}

    class Fake:
        def __init__(self, api_key, **kw):
            seen["key"] = api_key
            self.models = NS(list=lambda: [])
    monkeypatch.setattr(anthropic, "Anthropic", Fake)
    out = client.post("/api/v1/setup/ai-key/anthropic/check").json()
    assert out["ok"] is True and seen["key"] == FAKE and FAKE not in json.dumps(out)


def test_status_checklist_and_licence(client):
    s = client.get("/api/v1/setup/status").json()
    keys = [i["key"] for i in s["items"]]
    assert keys[:4] == ["ai_key", "ai_policy", "ai_test", "source_text"] and "licence" in keys
    assert s["remaining"] == sum(i["state"] == "todo" and not i["optional"] for i in s["items"]) and s["licence"] == "undecided"
    assert {i["key"] for i in s["items"] if i["optional"]} == {"media", "ocr", "url", "reminders", "outcomes"}
    r = client.put("/api/v1/setup/licence", json={"choice": "private_only"})
    assert r.status_code == 200 and "does not itself" in r.json()["note"]
    s2 = client.get("/api/v1/setup/status").json()
    assert s2["licence"] == "private_only" and next(i for i in s2["items"] if i["key"] == "licence")["state"] == "done"
    assert client.put("/api/v1/setup/licence", json={"choice": "whatever"}).status_code == 422


def test_ai_test_uses_the_gateway_and_its_rules(client, monkeypatch):
    calls = []

    class Msgs:
        def create(self, **kw):
            calls.append(kw)
            text = json.dumps([{"subject": {"type": "Graha", "name": "Surya"}, "predicate": "RULES", "predicate_label": None,
                                "object": {"type": "Rashi", "name": "Simha"}, "claim_type": "traditional-interpretation",
                                "quote": "Surya rules Simha"}])
            return NS(content=[NS(type="text", text=text)], stop_reason="end_turn", model="claude-opus-5-5", stop_details=None,
                      usage=NS(input_tokens=800, output_tokens=400, iterations=None, cache_read_input_tokens=0,
                               cache_creation_input_tokens=0))
    monkeypatch.setitem(G.PROVIDERS, "claude", P.ClaudeProvider(client=NS(beta=NS(messages=Msgs()))))
    r = client.post("/api/v1/setup/ai-test")
    assert r.status_code == 403 and calls == []                     # the closed default policy still applies
    client.put("/api/v1/ai/policy", json={"allow_automated": True, "allowed_purposes": ["claim_extraction"],
                                          "monthly_budget": 20, "currency": "USD"})
    out = client.post("/api/v1/setup/ai-test").json()
    assert out["status"] == "answered" and out["proposals"]["items"][0]["acceptable"] and len(calls) == 1
    s = client.get("/api/v1/setup/status").json()
    by = {i["key"]: i for i in s["items"]}
    assert by["ai_test"]["state"] == "done" and by["source_text"]["state"] == "todo"   # the test text is not "your source"
    client.post("/api/v1/setup/ai-test")                            # running again reuses the same test source
    assert sum(src["title"] == setup.TEST_TITLE for src in client.get("/api/v1/sources").json()) == 1


def test_server_remember_uses_the_secret_and_fails_closed_without_it(tmp_path, monkeypatch):
    monkeypatch.setattr(keystore, "dpapi_available", lambda: False)
    monkeypatch.setenv("TRIKAL_SECRET_KEY", "s" * 40)
    ks = keystore.KeyStore(tmp_path)
    assert ks.set("anthropic", FAKE, remember=True)["source"].startswith("saved on the server")
    raw = (tmp_path / keystore.FILE_NAME).read_bytes()
    assert FAKE.encode() not in raw
    assert keystore.KeyStore(tmp_path).get("anthropic") == FAKE          # survives a restart
    monkeypatch.setenv("TRIKAL_SECRET_KEY", "t" * 40)                    # a different secret cannot read it
    assert keystore.KeyStore(tmp_path).get("anthropic") is None
    monkeypatch.delenv("TRIKAL_SECRET_KEY")
    with pytest.raises(keystore.KeyError_):
        keystore.KeyStore(tmp_path).set("anthropic", FAKE, remember=True)


def test_railway_domain_is_allowed(monkeypatch):
    from core.config import Settings
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "trikal-example.up.railway.app")
    monkeypatch.setenv("APP_ENV", "test")
    assert "trikal-example.up.railway.app" in Settings.from_env().allowed_hosts
