"""The Claude provider and the chart-explanation purpose. No request ever reaches Anthropic here:
the provider gets a fake client defined in this file, and the module-level provider is checked to
be untouched (its client is never created)."""
import json
from types import SimpleNamespace as NS

import pytest

from core import db
from services import ai_gateway as G
from services import ai_providers as P

BIRTH = {"birth_date": "2000-01-01", "birth_time": "12:00:00", "timezone": "Asia/Kolkata",
         "latitude": 28.6139, "longitude": 77.2090}


class FakeMessages:
    def __init__(self, response):
        self.response, self.calls = response, []

    def create(self, **kw):
        self.calls.append(kw)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def fake_client(response):
    messages = FakeMessages(response)
    return NS(beta=NS(messages=messages)), messages


def reply(text="ok", stop="end_turn", model="claude-opus-5-5", usage=None, details=None):
    usage = usage or NS(input_tokens=1000, output_tokens=500, iterations=None,
                        cache_read_input_tokens=0, cache_creation_input_tokens=0)
    return NS(content=[NS(type="thinking", thinking=""), NS(type="text", text=text)], stop_reason=stop,
              model=model, usage=usage, stop_details=details)


@pytest.fixture()
def claude(monkeypatch):
    """Swap the module-level provider for one with a fake client, for the length of one test."""
    def install(response):
        client, messages = fake_client(response)
        monkeypatch.setitem(G.PROVIDERS, "claude", P.ClaudeProvider(client=client))
        return messages
    return install


def allow(client, purposes=("claim_extraction", "chart_explanation"), budget=1.0, currency="USD"):
    r = client.put("/api/v1/ai/policy", json={"allow_automated": True, "allowed_purposes": list(purposes),
                                              "monthly_budget": budget, "currency": currency})
    assert r.status_code == 200, r.text


# ---- the provider on its own ------------------------------------------------------------------

def test_request_shape_follows_the_chosen_settings():
    client, messages = fake_client(reply("[]"))
    text, cost = P.ClaudeProvider(client=client).send("PROMPT")
    kw = messages.calls[0]
    assert kw["model"] == "claude-opus-5-5" and kw["max_tokens"] == 8000
    assert kw["output_config"] == {"effort": "medium"}
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["messages"] == [{"role": "user", "content": "PROMPT"}]
    assert "thinking" not in kw and "temperature" not in kw
    assert text == "[]"                                          # thinking blocks are not part of the answer
    assert cost == pytest.approx(1000 * 4e-6 + 500 * 20e-6)


def test_cost_adds_every_attempt_when_a_fallback_ran():
    usage = NS(input_tokens=900, output_tokens=300, cache_read_input_tokens=0, cache_creation_input_tokens=0,
               iterations=[NS(type="message", model="claude-opus-5-5", input_tokens=1000, output_tokens=0,
                              cache_read_input_tokens=0, cache_creation_input_tokens=0),
                           NS(type="fallback_message", model="claude-opus-4-8", input_tokens=900, output_tokens=300,
                              cache_read_input_tokens=0, cache_creation_input_tokens=0)])
    assert P._cost(reply(usage=usage)) == pytest.approx(1000 * 4e-6 + 900 * 5e-6 + 300 * 25e-6)
    unknown = NS(input_tokens=100, output_tokens=100, iterations=None, cache_read_input_tokens=0,
                 cache_creation_input_tokens=0)
    assert P._cost(reply(model="some-future-model", usage=unknown)) == pytest.approx(100 * 8e-6 + 100 * 40e-6)


def test_refusal_and_cut_off_replies_raise_with_their_cost():
    client, _ = fake_client(reply(stop="refusal", details=NS(category="cyber")))
    with pytest.raises(P.ProviderRefused) as e:
        P.ClaudeProvider(client=client).send("x")
    assert "cyber" in str(e.value) and e.value.cost > 0
    client, _ = fake_client(reply(stop="max_tokens"))
    with pytest.raises(P.ProviderIncomplete):
        P.ClaudeProvider(client=client).send("x")


def test_estimate_is_an_upper_bound_and_needs_no_network():
    est = P.ClaudeProvider(client=object()).estimate_cost("a" * 2500)
    assert est == pytest.approx(2500 * 8e-6 + 8000 * 40e-6)
    assert est > 2500 * 4e-6 + 8000 * 20e-6                      # above what the chosen model could charge


def test_the_real_provider_has_not_created_a_client():
    real = G._default_providers()["claude"]
    assert real._client is None


# ---- through the gateway ----------------------------------------------------------------------

def src(client) -> tuple[str, int]:
    r = client.post("/api/v1/sources", files={"file": ("f.txt", b"Invented text. The fictional author says that Surya rules Simha.")},
                    data={"title": "Fictional"})
    sid = r.json()["id"]
    return sid, client.get(f"/api/v1/ai/passages?source_id={sid}").json()[0]["chunk_id"]


def test_default_policy_blocks_claude_before_any_call(client, claude):
    calls = claude(reply("[]"))
    sid, chunk = src(client)
    rid = client.post("/api/v1/ai/requests", json={"source_id": sid, "chunk_id": chunk, "provider": "claude"}).json()["id"]
    r = client.post(f"/api/v1/ai/requests/{rid}/send")
    assert r.status_code == 403 and r.json()["error"]["code"] == "egress_not_allowed" and calls.calls == []
    allow(client, budget=0)
    r = client.post(f"/api/v1/ai/requests/{rid}/send")
    assert r.status_code == 409 and r.json()["error"]["code"] == "budget_exceeded" and calls.calls == []
    allow(client, budget=10, currency="INR")
    r = client.post(f"/api/v1/ai/requests/{rid}/send")
    assert r.status_code == 409 and r.json()["error"]["code"] == "currency_mismatch" and calls.calls == []


def test_a_claim_extraction_round_trip_with_claude(client, claude):
    answer = json.dumps([{"subject": {"type": "Graha", "name": "Surya"}, "predicate": "RULES", "predicate_label": None,
                          "object": {"type": "Rashi", "name": "Simha"}, "claim_type": "traditional-interpretation",
                          "quote": "Surya rules Simha"}])
    calls = claude(reply(answer))
    allow(client)
    sid, chunk = src(client)
    rid = client.post("/api/v1/ai/requests", json={"source_id": sid, "chunk_id": chunk, "provider": "claude"}).json()["id"]
    out = client.post(f"/api/v1/ai/requests/{rid}/send").json()
    assert out["status"] == "answered" and out["cost"] == pytest.approx(0.014) and len(calls.calls) == 1
    assert "Surya rules Simha" in calls.calls[0]["messages"][0]["content"]
    assert out["proposals"]["items"][0]["acceptable"] is True
    assert client.get("/api/v1/ai/status").json()["spent_this_month"] == pytest.approx(0.014)


def test_a_refusal_is_recorded_as_failed_and_its_cost_still_counts(client, claude):
    claude(reply(stop="refusal", details=NS(category="bio")))
    allow(client)
    sid, chunk = src(client)
    rid = client.post("/api/v1/ai/requests", json={"source_id": sid, "chunk_id": chunk, "provider": "claude"}).json()["id"]
    out = client.post(f"/api/v1/ai/requests/{rid}/send").json()
    assert out["status"] == "failed" and "ProviderRefused" in out["failure"] and out["response"] is None
    assert out["cost"] > 0 and client.get("/api/v1/ai/status").json()["spent_this_month"] == pytest.approx(out["cost"])


def test_sdk_errors_are_recorded_not_raised(client, claude):
    claude(RuntimeError("fictional network failure"))
    allow(client)
    sid, chunk = src(client)
    rid = client.post("/api/v1/ai/requests", json={"source_id": sid, "chunk_id": chunk, "provider": "claude"}).json()["id"]
    out = client.post(f"/api/v1/ai/requests/{rid}/send").json()
    assert out["status"] == "failed" and "fictional network failure" in out["failure"] and out["cost"] == 0


# ---- chart explanation ------------------------------------------------------------------------

def test_chart_text_carries_no_birth_details(client):
    r = client.post("/api/v1/ai/requests/chart", json={"birth": BIRTH})
    assert r.status_code == 201, r.text
    out = r.json()
    sent = out["prompt"]
    for leak in ("2000", "12:00", "28.6", "77.2", "Asia/Kolkata", "Kolkata", "Delhi", "°", "UTC", "Julian"):
        assert leak not in sent, leak
    assert "Lagna (ascendant sign): Meena" in sent and "Guru: sign Mesha, house 2" in sent
    assert "Full aspect of Guru: house 6 (Simha); house 8 (Tula) with Chandra" in sent
    assert "Do not predict" in sent and out["purpose"] == "chart_explanation" and out["source_id"] is None
    assert out["proposals"]["not_applicable"]


def test_chart_explanation_by_hand_and_by_claude(client, claude):
    rid = client.post("/api/v1/ai/requests/chart", json={"birth": BIRTH, "language": "en"}).json()["id"]
    assert "Write in English" in client.get(f"/api/v1/ai/requests/{rid}").json()["prompt"]
    done = client.post(f"/api/v1/ai/requests/{rid}/answer", json={"text": "An explanation of terms."}).json()
    assert done["status"] == "answered" and done["proposals"]["items"] == []
    assert client.post(f"/api/v1/ai/requests/{rid}/proposals/0/accept").status_code == 404

    calls = claude(reply("Lagna is the sign rising in the east. This is an explanation of terms, not a reading."))
    allow(client, purposes=["claim_extraction"])                  # chart purpose not allowed yet
    rid2 = client.post("/api/v1/ai/requests/chart", json={"birth": BIRTH, "provider": "claude"}).json()["id"]
    r = client.post(f"/api/v1/ai/requests/{rid2}/send")
    assert r.status_code == 403 and r.json()["error"]["code"] == "purpose_not_allowed" and calls.calls == []
    allow(client)
    out = client.post(f"/api/v1/ai/requests/{rid2}/send").json()
    assert out["status"] == "answered" and "not a reading" in out["response"] and len(calls.calls) == 1


def test_chart_request_validation(client):
    assert client.post("/api/v1/ai/requests/chart", json={"birth": BIRTH, "language": "fr"}).status_code == 422
    assert client.post("/api/v1/ai/requests/chart", json={"birth": BIRTH, "provider": "nobody"}).status_code == 409
    assert client.post("/api/v1/ai/requests/chart", json={"birth": {**BIRTH, "latitude": 95}}).status_code == 422


def test_migration_keeps_existing_requests(tmp_path):
    """A v13 database with one passage request upgrades to v14 with the row and the immutability rule intact."""
    import sqlite3
    path = tmp_path / "old.sqlite3"
    conn = sqlite3.connect(path)
    for f in sorted((db.MIGRATIONS_DIR if hasattr(db, "MIGRATIONS_DIR") else
                     __import__("pathlib").Path(db.__file__).resolve().parents[1] / "migrations").glob("00*.sql")):
        if int(f.name[:4]) > 13:
            break
        conn.executescript("BEGIN;" + f.read_text(encoding="utf-8") +
                           "\nCREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, name TEXT NOT NULL,"
                           " applied_at TEXT NOT NULL);" + f"INSERT INTO schema_migrations VALUES({int(f.name[:4])}, '{f.name}', 'x');COMMIT;")
    conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES('o','o','owner','active','x')")
    conn.execute("INSERT INTO sources(id,owner_id,title,source_type,classification,created_at) VALUES('s','o','t','upload','user note','x')")
    conn.execute("INSERT INTO ai_requests(id,owner_id,purpose,provider,status,source_id,chunk_id,locator,passage_sent,prompt,"
                 "prompt_sha256,created_at) VALUES('r','o','claim_extraction','manual','prepared','s',1,'l','p','q','h','x')")
    conn.commit()
    conn.close()
    assert db.migrate(path) >= 14
    conn = db.connect(path)
    assert conn.execute("SELECT prompt FROM ai_requests WHERE id='r'").fetchone()[0] == "q"
    with pytest.raises(Exception):
        conn.execute("UPDATE ai_requests SET prompt='changed' WHERE id='r'")
    with pytest.raises(Exception):                                # passage requests still need a source
        conn.execute("INSERT INTO ai_requests(id,owner_id,purpose,provider,status,locator,passage_sent,prompt,prompt_sha256,"
                     "created_at) VALUES('r2','o','claim_extraction','manual','prepared','l','p','q','h','x')")
    conn.close()


def test_spend_survives_deleting_the_request_and_the_source(client, claude, settings):
    claude(reply("[]"))
    allow(client)
    sid, chunk = src(client)
    rid = client.post("/api/v1/ai/requests", json={"source_id": sid, "chunk_id": chunk, "provider": "claude"}).json()["id"]
    cost = client.post(f"/api/v1/ai/requests/{rid}/send").json()["cost"]
    assert cost > 0
    client.delete(f"/api/v1/ai/requests/{rid}")
    client.delete(f"/api/v1/sources/{sid}")
    assert client.get("/api/v1/ai/status").json()["spent_this_month"] == pytest.approx(cost)
    conn = db.connect(settings.db_path)
    with pytest.raises(Exception):
        conn.execute("DELETE FROM ai_spend")
    with pytest.raises(Exception):
        conn.execute("UPDATE ai_spend SET cost=0")
    conn.close()
