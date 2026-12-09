"""Whole-book processing: batches over every passage, proposals of claims and rules, acceptance.
The provider is a fake defined here; nothing leaves the machine."""
import json

import pytest

from services import ai_gateway as G

BOOK = ("Invented teaching text for a test. " * 3 + "When Guru is in a kendra from the Moon the fictional author calls "
        "it Gajakesari. " + "Filler sentence about nothing in particular. " * 40 + "The fictional author says that "
        "Surya rules Simha. " + "More filler to make a second passage exist here. " * 40)


class FakeProvider:
    name, currency, model = "fake", "USD", "fake-1"

    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def configure(self, cfg):
        pass

    def has_credentials(self):
        return True

    def estimate_cost(self, prompt):
        return 0.01

    def send(self, prompt):
        self.calls.append(prompt)
        if self.fail:
            raise RuntimeError("fictional outage")
        passage = prompt.split("<<<", 1)[1]
        rules, claims = [], []
        if "Gajakesari" in passage:
            rules.append({"title": "Gajakesari (as stated)", "kind": "yoga",
                          "condition": {"pred": "graha_in_house", "graha": "Guru", "houses": [1, 4, 7, 10], "from": "Chandra"},
                          "quote": "When Guru is in a kendra from the Moon the fictional author calls it Gajakesari"})
            rules.append({"title": "Bad rule", "kind": "yoga", "condition": {"pred": "made_up"}, "quote": "When Guru is in a kendra"})
        if "Surya rules Simha" in passage:
            claims.append({"subject": {"type": "Graha", "name": "Surya"}, "predicate": "RULES", "predicate_label": None,
                           "object": {"type": "Rashi", "name": "Simha"}, "claim_type": "traditional-interpretation",
                           "quote": "Surya rules Simha"})
        return json.dumps({"claims": claims, "rules": rules}), 0.002


@pytest.fixture()
def book(client):
    sid = client.post("/api/v1/sources", files={"file": ("book.txt", BOOK.encode())}, data={"title": "Fictional book"}).json()["id"]
    client.put(f"/api/v1/sources/{sid}/metadata", json={"author": "Nobody", "tradition": "Parashari", "language": "English"})
    return sid


def allow(client, budget=5):
    client.put("/api/v1/ai/policy", json={"allow_automated": True, "allowed_purposes": ["claim_extraction", "book_extraction"],
                                          "monthly_budget": budget, "currency": "USD"})


def test_metadata_is_stored_and_validated(client, book):
    src = next(s for s in client.get("/api/v1/sources").json() if s["id"] == book)
    assert src["metadata"] == {"author": "Nobody", "tradition": "Parashari", "language": "English"}
    assert client.put(f"/api/v1/sources/{book}/metadata", json={"year": "x" * 30}).status_code == 422
    assert client.put(f"/api/v1/sources/{book}/metadata", json={"isbn": "1"}).status_code == 422
    assert client.put("/api/v1/sources/nope/metadata", json={"author": "A"}).status_code == 404


def test_book_prompt_carries_the_rule_language(client, book):
    chunk = client.get(f"/api/v1/ai/passages?source_id={book}").json()[0]["chunk_id"]
    r = client.post("/api/v1/ai/requests", json={"source_id": book, "chunk_id": chunk, "purpose": "book_extraction"}).json()
    p = r["prompt"]
    assert '{"claims": [...], "rules": [...]}' in p and "graha_in_house(" in p and "rule_ref" not in p
    assert "tradition stated by the owner: Parashari" in p and "never approximate" in p


def test_a_batch_processes_every_passage_and_proposes_claims_and_rules(client, book, monkeypatch):
    fake = FakeProvider()
    monkeypatch.setitem(G.PROVIDERS, "fake", fake)
    allow(client)
    total = len(client.get(f"/api/v1/ai/passages?source_id={book}").json())
    assert total >= 2
    est = client.get(f"/api/v1/ai/batches/estimate?source_id={book}&provider=fake").json()
    assert est["passages"] == total and est["upper_bound_cost"] == pytest.approx(0.01 * total)
    b = client.post("/api/v1/ai/batches", json={"source_id": book, "provider": "fake"}).json()
    assert b["status"] == "done" and b["answered"] == total and len(fake.calls) == total
    assert b["cost"] == pytest.approx(0.002 * total) and b["source_title"] == "Fictional book"
    props = client.get(f"/api/v1/ai/batches/{b['id']}/proposals").json()
    assert props["counts"] == {"claims": 1, "rules": 1}                    # the invalid rule is not offered
    rule = next(i for i in props["items"] if i["kind"] == "rule")
    assert rule["condition"]["pred"] == "graha_in_house" and rule["title"] == "Gajakesari (as stated)"

    out = client.post(f"/api/v1/ai/batches/{b['id']}/accept-all", json={}).json()
    assert out["claims_created"] == 1 and out["rules_created"] == 1 and not out["problems"]
    rules = client.get("/api/v1/rules").json()
    assert len(rules) == 1
    r = rules[0]
    v = r["versions"][-1] if "versions" in r else r["latest"]
    assert r["school"] == "parashari" and r["kind"] == "yoga"
    assert v["status"] == "candidate" and "The source says" in v["interpretation"] and v["locator"]
    assert client.get(f"/api/v1/ai/batches/{b['id']}/proposals").json()["items"] == []      # nothing left open
    # running the same source again while one is running is refused; a finished one can be started again
    assert client.post("/api/v1/ai/batches", json={"source_id": book, "provider": "fake"}).status_code == 201


def test_batch_stops_at_the_budget_and_resumes_where_it_stopped(client, book, monkeypatch):
    fake = FakeProvider()
    monkeypatch.setitem(G.PROVIDERS, "fake", fake)
    allow(client, budget=0.011)                            # room for one passage (estimate 0.01), not two
    b = client.post("/api/v1/ai/batches", json={"source_id": book, "provider": "fake"}).json()
    assert b["status"] == "stopped" and "budget" in b["stop_reason"] and b["answered"] == 1
    allow(client, budget=5)
    r = client.post(f"/api/v1/ai/batches/{b['id']}/resume").json()
    assert r["status"] == "done" and r["answered"] == r["total"]
    assert len(fake.calls) == r["total"]                   # the answered passage was not sent twice


def test_batch_stops_after_repeated_failures_and_on_closed_policy(client, book, monkeypatch):
    monkeypatch.setitem(G.PROVIDERS, "fake", FakeProvider(fail=True))
    b = client.post("/api/v1/ai/batches", json={"source_id": book, "provider": "fake"}).json()
    assert b["status"] == "stopped" and "automatic sending is off" in b["stop_reason"] and b["answered"] == 0
    allow(client)
    b2 = client.post(f"/api/v1/ai/batches/{b['id']}/resume").json()
    assert b2["status"] in ("stopped", "done") and b2["failed"] >= 1
    if b2["total"] >= 3:
        assert "in a row" in b2["stop_reason"]


def test_batch_validation_and_recovery(client, book, settings):
    assert client.post("/api/v1/ai/batches", json={"source_id": book, "provider": "manual"}).status_code == 422
    assert client.post("/api/v1/ai/batches", json={"source_id": "nope", "provider": "claude"}).status_code == 404
    from core import db
    from services import ai_batches
    conn = db.connect(settings.db_path)
    owner = db.local_owner_id(conn)
    b = ai_batches.create(conn, owner, book, "claude")
    conn.execute("UPDATE ai_batches SET status='running' WHERE id=?", (b["id"],))
    assert ai_batches.recover(conn) == 1
    assert ai_batches.get(conn, owner, b["id"])["status"] == "paused"
    conn.close()
