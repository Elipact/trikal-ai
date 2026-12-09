"""Ask the library: search-term expansion, answers only from numbered passages, citation and quote checks.
The provider is a fake defined here."""
import json

import pytest

from services import ai_gateway as G
from services import library_qa as Q

BOOK1 = "Invented text one. The fictional author writes that Gajakesari arises when Guru is in a kendra from the Moon."
BOOK2 = "Invented text two. The fictional teacher writes that Shani in the seventh house delays marriage, in this tradition."


class Fake:
    name, currency, model = "fake", "USD", "fake-1"

    def __init__(self, answer):
        self.answer, self.prompts = answer, []

    def configure(self, cfg):
        pass

    def has_credentials(self):
        return True

    def estimate_cost(self, prompt):
        return 0.001

    def send(self, prompt):
        self.prompts.append(prompt)
        if "search queries" in prompt:
            return json.dumps({"queries": ["Gajakesari", "Guru kendra Moon"]}), 0.0001
        return self.answer, 0.0005


@pytest.fixture()
def lib(client):
    ids = []
    for name, text in (("one.txt", BOOK1), ("two.txt", BOOK2)):
        ids.append(client.post("/api/v1/sources", files={"file": (name, text.encode())}, data={"title": name}).json()["id"])
    client.put("/api/v1/ai/policy", json={"allow_automated": True, "allowed_purposes": ["library_qa"], "monthly_budget": 5,
                                          "currency": "USD"})
    return ids


def test_answer_with_valid_citations_and_quotes(client, lib, monkeypatch):
    fake = Fake('The book says "Gajakesari arises when Guru is in a kendra from the Moon" [1].')
    monkeypatch.setitem(G.PROVIDERS, "fake", fake)
    r = client.post("/api/v1/ask", json={"question": "Gajakesari yoga kab banta hai?", "provider": "fake"}).json()
    assert r["search_queries"][0] == "Gajakesari yoga kab banta hai?" and "Gajakesari" in r["search_queries"]
    assert r["passages"][0]["title"] == "one.txt" and r["passages"][0]["n"] == 1
    c = r["checks"]
    assert c["cited"] == [1] and not c["invalid_citations"] and len(c["quotes_verified"]) == 1 and not c["quotes_not_found"]
    assert r["cost"] == pytest.approx(0.0006) and len(r["request_ids"]) == 2
    answer_prompt = fake.prompts[1]
    assert "Use ONLY the numbered PASSAGES" in answer_prompt and "[1] one.txt" in answer_prompt and "Write in Hinglish" in answer_prompt
    assert client.get("/api/v1/ask/history").json()[0]["question"] == "Gajakesari yoga kab banta hai?"


def test_bad_citations_and_invented_quotes_are_flagged(client, lib, monkeypatch):
    monkeypatch.setitem(G.PROVIDERS, "fake", Fake('It says "Guru gives great wealth in every chart" [1] and more [7].'))
    c = client.post("/api/v1/ask", json={"question": "What about Gajakesari?", "provider": "fake"}).json()["checks"]
    assert c["invalid_citations"] == [7] and c["quotes_not_found"] == ["Guru gives great wealth in every chart"]
    monkeypatch.setitem(G.PROVIDERS, "fake", Fake("Gajakesari is a famous yoga."))
    assert client.post("/api/v1/ask", json={"question": "What about Gajakesari?", "provider": "fake"}).json()["checks"]["has_citations"] is False


def test_no_matching_passage_means_no_answer_call(client, lib, monkeypatch):
    fake = Fake("should not be used")
    monkeypatch.setitem(G.PROVIDERS, "fake", fake)
    r = client.post("/api/v1/ask", json={"question": "zzqx unrelated words", "provider": "fake", "expand": False}).json()
    assert r["answer"] is None and "No passage" in r["message"] and fake.prompts == []


def test_source_filter_and_validation(client, lib, monkeypatch):
    monkeypatch.setitem(G.PROVIDERS, "fake", Fake("From the book [1]."))
    r = client.post("/api/v1/ask", json={"question": "Shani seventh house", "provider": "fake", "source_ids": [lib[0]],
                                         "expand": False}).json()
    assert all(p["source_id"] == lib[0] for p in r["passages"])
    assert client.post("/api/v1/ask", json={"question": "x", "provider": "fake"}).status_code == 422
    assert client.post("/api/v1/ask", json={"question": "Shani seventh", "provider": "fake", "language": "fr"}).status_code == 422


def test_the_policy_must_allow_questions(client, lib, monkeypatch):
    monkeypatch.setitem(G.PROVIDERS, "fake", Fake("x [1]"))
    client.put("/api/v1/ai/policy", json={"allow_automated": True, "allowed_purposes": ["claim_extraction"],
                                          "monthly_budget": 5, "currency": "USD"})
    r = client.post("/api/v1/ask", json={"question": "Gajakesari", "provider": "fake"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "purpose_not_allowed"


def test_subject_changes_the_book_prompt(client, lib):
    client.put(f"/api/v1/sources/{lib[0]}/metadata", json={"subject": "numerology"})
    chunk = client.get(f"/api/v1/ai/passages?source_id={lib[0]}").json()[0]["chunk_id"]
    p = client.post("/api/v1/ai/requests", json={"source_id": lib[0], "chunk_id": chunk, "purpose": "book_extraction"}).json()["prompt"]
    assert "a book on Numerology" in p and "rules list must be empty" in p and "graha_in_house(" not in p
    client.put(f"/api/v1/sources/{lib[1]}/metadata", json={"subject": "lal_kitab"})
    chunk = client.get(f"/api/v1/ai/passages?source_id={lib[1]}").json()[0]["chunk_id"]
    p = client.post("/api/v1/ai/requests", json={"source_id": lib[1], "chunk_id": chunk, "purpose": "book_extraction"}).json()["prompt"]
    assert "graha_in_house(" in p and "fixed Mesha first house" in p
    assert client.put(f"/api/v1/sources/{lib[0]}/metadata", json={"subject": "astrology-ish"}).status_code == 422


def test_check_answer_unit():
    ps = [{"body": "Alpha beta gamma delta epsilon zeta."}]
    c = Q.check_answer('As written, “beta gamma delta epsilon” [1][2].', ps)
    assert c["cited"] == [1] and c["invalid_citations"] == [2] and c["quotes_verified"] == ["beta gamma delta epsilon"]
