"""Phase 11 groundwork: the gate in front of any AI model. No real provider is used anywhere here;
the "automated provider" in these tests is a fake object defined in this file."""
import json

import pytest

from core import db
from services import ai_gateway as G

TEXT = ("Invented text for a test. The fictional author says that Surya rules Simha. "
        "Write to writer@example.org or call 98765 43210 12 for the invented edition. "
        "The fictional author also says that Chandra rules Karka.")


def src(client) -> str:
    r = client.post("/api/v1/sources", files={"file": ("fictional.txt", TEXT.encode())}, data={"title": "Fictional text"})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def prepared(client):
    sid = src(client)
    chunk = client.get(f"/api/v1/ai/passages?source_id={sid}").json()[0]
    r = client.post("/api/v1/ai/requests", json={"source_id": sid, "chunk_id": chunk["chunk_id"]})
    assert r.status_code == 201, r.text
    return sid, r.json()


def proposal(quote, **over):
    base = {"subject": {"type": "Graha", "name": "Surya"}, "predicate": "RULES", "predicate_label": None,
            "object": {"type": "Rashi", "name": "Simha"}, "claim_type": "traditional-interpretation", "quote": quote}
    return {**base, **over}


def test_provider_is_configured_but_the_policy_starts_closed(client):
    # The owner chose Claude (2026-12-09). Configured is not the same as allowed: the policy starts with
    # automated sending off, no purpose and a budget of 0, so nothing can be sent until the owner changes it.
    s = client.get("/api/v1/ai/status").json()
    assert s["automated_providers"] == ["claude", "deepseek", "openrouter"] and s["provider_details"]["claude"]["model"] == "claude-opus-5-5"
    assert s["policy"] == {"allow_automated": False, "allowed_purposes": [], "monthly_budget": 0.0, "currency": "USD",
                           "updated_at": None}
    assert "nothing is sent until the policy allows it" in s["automated_providers_note"] and s["spent_this_month"] == 0
    assert "never stored or shown" in s["credentials"]
    assert "nothing is sent unless" in client.get("/api/v1/system/status").json()["external_providers"]


def test_prepared_text_is_masked_stored_and_cannot_be_changed(client, settings):
    sid, r = prepared(client)
    assert r["status"] == "prepared" and r["provider"] == "manual" and r["redactions"] == 2
    assert "writer@example.org" not in r["prompt"] and "98765" not in r["prompt"] and r["prompt"].count("[REDACTED]") == 2
    assert "Surya rules Simha" in r["prompt"] and "word for word" in r["prompt"] and r["prompt_intact"] is True
    assert "persona" not in r["prompt"].lower()
    conn = db.connect(settings.db_path)
    with pytest.raises(Exception):
        conn.execute("UPDATE ai_requests SET prompt='changed'")
    # the audit trail records sizes, never the text
    dump = json.dumps([dict(x) for x in conn.execute("SELECT * FROM audit_events WHERE action LIKE 'ai.%'").fetchall()], default=str)
    conn.close()
    assert "Surya" not in dump and "prepare" in dump
    assert client.post("/api/v1/ai/requests", json={"source_id": sid, "chunk_id": 999999}).status_code == 404
    assert client.post("/api/v1/ai/requests", json={"source_id": "nope", "chunk_id": 1}).status_code == 404
    assert client.post("/api/v1/ai/requests", json={"source_id": sid, "chunk_id": 1, "purpose": "anything"}).status_code == 422
    no_provider = client.post("/api/v1/ai/requests", json={"source_id": sid, "chunk_id": 1, "provider": "some-llm"})
    assert no_provider.status_code == 409 and no_provider.json()["error"]["code"] == "no_provider_configured"


def test_redaction_rules():
    out, n = G.redact("a@b.co and +91 98765-43210 and page 1234 and year 2024 and 12 34 56 78 90 12")
    assert n == 3 and "a@b.co" not in out and "98765" not in out and "page 1234" in out and "year 2024" in out


def test_reply_is_checked_against_the_passage(client):
    _, r = prepared(client)
    reply = "Here you go:\n```json\n" + json.dumps([
        proposal("Surya rules Simha"),                                             # 0 good
        proposal("Surya   rules\nSimha"),                                          # 1 good: only spacing differs
        proposal("Surya is exalted in Mesha"),                                     # 2 not in the passage
        proposal("Surya rules Simha", predicate="CAUSES_WEALTH"),                  # 3 relation not in the ontology
        proposal("Surya rules Simha", subject={"type": "Persona", "name": "X"}),    # 4 entity type not allowed
        proposal("Surya rules Simha", claim_type="fact"),                          # 5 claim type not allowed
        proposal("rules"),                                                         # 6 quote too short
        proposal("Write to [REDACTED] or call"),                                   # 7 quotes masked text
        proposal("Surya rules Simha", predicate="ASSOCIATED_WITH"),                # 8 label missing
        "just a string",                                                           # 9 not an object
    ]) + "\n```"
    out = client.post(f"/api/v1/ai/requests/{r['id']}/answer", json={"text": reply}).json()
    assert out["status"] == "answered" and "unreviewed" in out["label"]
    items = out["proposals"]["items"]
    assert [x["acceptable"] for x in items] == [True, True] + [False] * 8
    why = [" ".join(x["problems"]) for x in items]
    assert "not found word for word" in why[2] and "relation" in why[3] and "type" in why[4] and "claim type" in why[5]
    assert "8 characters" in why[6] and "masked" in why[7] and "predicate_label" in why[8] and "not an object" in why[9]
    # a second reply cannot replace the first
    assert client.post(f"/api/v1/ai/requests/{r['id']}/answer", json={"text": "[]"}).status_code == 409


def test_unreadable_and_empty_replies(client):
    _, r = prepared(client)
    out = client.post(f"/api/v1/ai/requests/{r['id']}/answer", json={"text": "I could not find anything."}).json()
    assert out["proposals"]["items"] == [] and "no JSON array" in out["proposals"]["parse_error"]
    _, r2 = prepared_again(client)
    out2 = client.post(f"/api/v1/ai/requests/{r2['id']}/answer", json={"text": "[]"}).json()
    assert out2["proposals"] == {"parse_error": None, "items": [], "dropped_beyond_limit": 0}


def prepared_again(client):
    sid = client.get("/api/v1/sources").json()[0]["id"]
    chunk = client.get(f"/api/v1/ai/passages?source_id={sid}").json()[0]
    return sid, client.post("/api/v1/ai/requests", json={"source_id": sid, "chunk_id": chunk["chunk_id"]}).json()


def test_accepting_a_proposal_makes_a_candidate_claim_only(client):
    sid, r = prepared(client)
    reply = json.dumps([proposal("Surya rules Simha"), proposal("Surya is exalted in Mesha")])
    client.post(f"/api/v1/ai/requests/{r['id']}/answer", json={"text": reply})
    bad = client.post(f"/api/v1/ai/requests/{r['id']}/proposals/1/accept")
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "proposal_not_acceptable"
    assert client.post(f"/api/v1/ai/requests/{r['id']}/proposals/7/accept").status_code == 404
    ok = client.post(f"/api/v1/ai/requests/{r['id']}/proposals/0/accept")
    assert ok.status_code == 201, ok.text
    claim = ok.json()["claim"]
    assert claim["status"] == "candidate" and claim["source_id"] == sid and claim["statement"] == "Surya rules Simha"
    assert client.post(f"/api/v1/ai/requests/{r['id']}/proposals/0/accept").status_code == 409
    again = client.get(f"/api/v1/ai/requests/{r['id']}").json()
    assert again["proposals"]["items"][0]["accepted_claim_id"] == claim["id"]
    # deleting the request keeps the claim; deleting the source removes both
    assert client.delete(f"/api/v1/ai/requests/{r['id']}").status_code == 200
    assert any(c["id"] == claim["id"] for c in client.get("/api/v1/graph/claims").json())


def test_requests_before_an_answer_can_be_cancelled_not_accepted(client):
    _, r = prepared(client)
    assert client.post(f"/api/v1/ai/requests/{r['id']}/proposals/0/accept").status_code == 404
    assert client.post(f"/api/v1/ai/requests/{r['id']}/send").status_code == 409        # manual: nothing to send
    assert client.post(f"/api/v1/ai/requests/{r['id']}/cancel").json()["status"] == "cancelled"
    assert client.post(f"/api/v1/ai/requests/{r['id']}/answer", json={"text": "[]"}).status_code == 409
    assert [x["status"] for x in client.get("/api/v1/ai/requests").json()] == ["cancelled"]


class FakeProvider:
    name = "fake"

    def __init__(self, cost=0.4, fail=False):
        self.cost, self.fail, self.seen = cost, fail, []

    def estimate_cost(self, prompt):
        return self.cost

    def send(self, prompt):
        self.seen.append(prompt)
        if self.fail:
            raise TimeoutError("fictional timeout")
        return json.dumps([proposal("Chandra rules Karka", subject={"type": "Graha", "name": "Chandra"},
                                    object={"type": "Rashi", "name": "Karka"})]), self.cost


def test_automated_sending_needs_policy_purpose_and_budget(client, monkeypatch):
    fake = FakeProvider()
    monkeypatch.setitem(G.PROVIDERS, "fake", fake)
    sid = src(client)
    chunk = client.get(f"/api/v1/ai/passages?source_id={sid}").json()[0]["chunk_id"]
    new = lambda: client.post("/api/v1/ai/requests", json={"source_id": sid, "chunk_id": chunk, "provider": "fake"}).json()["id"]  # noqa: E731
    policy = lambda **b: client.put("/api/v1/ai/policy", json={"allow_automated": True, "allowed_purposes": ["claim_extraction"],  # noqa: E731
                                                              "monthly_budget": 1.0, **b})
    rid = new()
    r = client.post(f"/api/v1/ai/requests/{rid}/send")
    assert r.status_code == 403 and r.json()["error"]["code"] == "egress_not_allowed" and fake.seen == []
    policy(allowed_purposes=[])
    r = client.post(f"/api/v1/ai/requests/{rid}/send")
    assert r.status_code == 403 and r.json()["error"]["code"] == "purpose_not_allowed" and fake.seen == []
    policy(monthly_budget=0.3)
    r = client.post(f"/api/v1/ai/requests/{rid}/send")
    assert r.status_code == 409 and r.json()["error"]["code"] == "budget_exceeded" and fake.seen == []

    policy(monthly_budget=1.0)
    out = client.post(f"/api/v1/ai/requests/{rid}/send").json()
    assert out["status"] == "answered" and out["cost"] == 0.4 and len(fake.seen) == 1
    assert "writer@example.org" not in fake.seen[0]                      # what left the gate was the masked text
    assert out["proposals"]["items"][0]["acceptable"] is True
    assert client.get("/api/v1/ai/status").json()["spent_this_month"] == 0.4
    assert client.post(f"/api/v1/ai/requests/{new()}/send").json()["cost"] == 0.4      # 0.8 spent
    third = client.post(f"/api/v1/ai/requests/{new()}/send")                           # 1.2 would exceed 1.0
    assert third.status_code == 409 and len(fake.seen) == 2
    assert client.post(f"/api/v1/ai/requests/{rid}/send").status_code == 409           # already answered
    assert client.put("/api/v1/ai/policy", json={"allow_automated": True, "allowed_purposes": ["spying"],
                                                 "monthly_budget": 1}).status_code == 422
    assert client.put("/api/v1/ai/policy", json={"allow_automated": True, "monthly_budget": -1}).status_code == 422


def test_provider_failure_is_recorded_and_costs_nothing(client, monkeypatch):
    monkeypatch.setitem(G.PROVIDERS, "fake", FakeProvider(fail=True))
    sid = src(client)
    chunk = client.get(f"/api/v1/ai/passages?source_id={sid}").json()[0]["chunk_id"]
    client.put("/api/v1/ai/policy", json={"allow_automated": True, "allowed_purposes": ["claim_extraction"], "monthly_budget": 5})
    rid = client.post("/api/v1/ai/requests", json={"source_id": sid, "chunk_id": chunk, "provider": "fake"}).json()["id"]
    out = client.post(f"/api/v1/ai/requests/{rid}/send").json()
    assert out["status"] == "failed" and "TimeoutError" in out["failure"] and out["cost"] == 0 and out["response"] is None
    assert out["proposals"]["items"] == []


def test_requests_belong_to_their_owner_and_go_with_the_source(client, settings):
    sid, r = prepared(client)
    conn = db.connect(settings.db_path)
    conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES('other','x','owner','active',?)", (db.now(),))
    conn.commit()
    with pytest.raises(Exception):
        G.get(conn, "other", r["id"])
    assert G.list_requests(conn, "other") == []
    conn.close()
    assert client.delete(f"/api/v1/sources/{sid}").status_code in (200, 204)
    assert client.get("/api/v1/ai/requests").json() == []
