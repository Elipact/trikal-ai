"""Phase 04: vectors, hybrid retrieval, index consistency, and the measured evaluation."""
import json

import pytest

from core import db
from scripts import eval_retrieval
from services import embedding, knowledge, retrieval

E = embedding.DEFAULT


def upload(client, name, text, title=None):
    r = client.post("/api/v1/sources", files={"file": (name, text.encode("utf-8"))},
                    data={"title": title or name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def search(client, q, **params):
    return client.get("/api/v1/knowledge/search", params={"q": q, **params}).json()


# ---- metrics --------------------------------------------------------------

def test_metric_known_values():
    assert retrieval.recall_at_k([False, True, True], 2, 1) == 0.0
    assert retrieval.recall_at_k([False, True, True], 2, 3) == 1.0
    assert retrieval.recall_at_k([True], 4, 5) == 0.25
    assert retrieval.reciprocal_rank([False, False, True]) == pytest.approx(1 / 3)
    assert retrieval.reciprocal_rank([False, False]) == 0.0
    assert retrieval.ndcg_at_k([True, False], 1, 5) == 1.0
    assert retrieval.ndcg_at_k([False, True], 1, 5) == pytest.approx(1 / 1.5849625007)
    assert retrieval.ndcg_at_k([], 0, 5) == 0.0


# ---- embedder -------------------------------------------------------------

def test_words_keep_indic_vowel_signs_together():
    assert embedding.words("तिथि क्या है? Nakshatra-Pada, 27!") == ["तिथि", "क्या", "है", "nakshatra", "pada", "27"]


def test_embedding_is_deterministic_normalised_and_round_trips():
    a, b = E.embed("Lahiri ayanamsha on 1956-03-21"), E.embed("Lahiri ayanamsha on 1956-03-21")
    assert a == b and sum(v * v for v in a.values()) == pytest.approx(1.0)
    assert all(0 <= i < E.dimension for i in a)
    back = embedding.unpack(*embedding.pack(a))
    assert back.keys() == a.keys() and all(back[i] == pytest.approx(a[i], rel=1e-6) for i in a)
    assert E.embed("") == {} and E.embed("!!! ...") == {}


def test_spelling_variants_are_close_and_unrelated_words_are_not():
    sim = lambda x, y: embedding.cosine(E.embed(x), E.embed(y))  # noqa: E731
    assert sim("nakshatra", "nakshatras") > 0.6
    assert sim("ayanamsha", "ayanamsa") > 0.4
    assert sim("nakshatra", "naksatra") > 0.3
    assert sim("nakshatra", "chocolate") < 0.05
    assert sim("tithi", "तिथि") == 0.0          # no shared characters across scripts: stated limitation
    assert sim("तिथि", "तिथियाँ") > 0.3


# ---- index consistency ----------------------------------------------------

def test_every_stored_passage_gets_a_vector_and_loses_it_on_delete(client, settings):
    sid = upload(client, "a.txt", "x" * 2500)                 # three chunks
    upload(client, "b.txt", "nakshatra pada notes")
    st = client.get("/api/v1/knowledge/index").json()
    assert (st["chunks"], st["vectors"], st["keyword_index_rows"], st["consistent"]) == (4, 4, 4, True)
    assert st["model"] == "char-ngram-hash-v1" and "not a neural" in st["kind"]
    client.post(f"/api/v1/sources/{sid}/versions", files={"file": ("a2.txt", b"second version text")})
    assert client.get("/api/v1/knowledge/index").json()["vectors"] == 5
    client.delete(f"/api/v1/sources/{sid}")
    st = client.get("/api/v1/knowledge/index").json()
    assert (st["chunks"], st["vectors"], st["consistent"]) == (1, 1, True)
    assert client.get("/api/v1/system/status").json()["search_index"]["consistent"] is True


def test_rebuild_is_reproducible_and_repairs_missing_vectors(client, settings):
    upload(client, "a.txt", "tithi karana yoga")
    upload(client, "b.txt", "nakshatra pada")
    conn = db.connect(settings.db_path)
    before = conn.execute("SELECT chunk_id, indices, weights FROM embeddings ORDER BY chunk_id").fetchall()
    conn.execute("DELETE FROM embeddings WHERE chunk_id=(SELECT MIN(chunk_id) FROM embeddings)")
    conn.commit()
    assert retrieval.index_status(conn)["consistent"] is False
    assert retrieval.ensure_index(conn) == 1                   # startup repair fills the gap
    conn.commit()
    conn.close()
    out = client.post("/api/v1/knowledge/reindex").json()
    assert out["vectors_created"] == 2 and out["consistent"] is True
    conn = db.connect(settings.db_path)
    after = conn.execute("SELECT chunk_id, indices, weights FROM embeddings ORDER BY chunk_id").fetchall()
    conn.close()
    assert [tuple(r) for r in after] == [tuple(r) for r in before]


def test_vectors_from_another_model_are_never_compared(client, settings):
    upload(client, "a.txt", "nakshatra pada notes")
    conn = db.connect(settings.db_path)
    conn.execute("UPDATE embeddings SET model='some-other-model'")
    conn.commit()
    assert retrieval.search(conn, db.local_owner_id(conn), "nakshatra", "vector") == []
    assert retrieval.index_status(conn)["vectors_from_other_models"] == 1
    conn.close()


# ---- search behaviour -----------------------------------------------------

def test_strategies_and_citations(client):
    sid = upload(client, "nak.txt", "The zodiac has twenty-seven nakshatras, each with four padas.", "Nakshatra note")
    upload(client, "other.txt", "Sunrise is when the upper limb of the Sun appears on the horizon.")
    assert search(client, "naksatra", strategy="keyword")["results"] == []       # exact words only
    for strategy in ("vector", "hybrid"):
        r = search(client, "naksatra", strategy=strategy)
        hit = r["results"][0]
        assert hit["source_id"] == sid and hit["matched_by"] == ["vector"] and hit["similarity"] > 0.2
        assert (hit["title"], hit["version_no"], hit["locator"]) == ("Nakshatra note", 1, "text; chars 1-61")
        assert "not semantic" in r["method"] and r["strategy"] == strategy
    both = search(client, "nakshatras padas")["results"][0]
    assert both["matched_by"] == ["keyword", "vector"] and both["keyword_rank"] == 1
    bad = client.get("/api/v1/knowledge/search", params={"q": "x", "strategy": "magic"})
    assert bad.status_code == 422 and bad.json()["error"]["field"] == "strategy"


def test_hybrid_abstains_instead_of_returning_a_stopword_match(client):
    upload(client, "a.txt", "A note on the method used for the navamsa chart and for the rashi chart.")
    assert len(search(client, "recipe for chocolate cake", strategy="keyword")["results"]) == 1
    r = search(client, "recipe for chocolate cake")
    assert r["results"] == [] and "not a statement" in r["note"]


def test_vector_search_respects_owner_and_latest_version(client, settings):
    sid = upload(client, "a.txt", "first edition about ashwini nakshatra")
    client.post(f"/api/v1/sources/{sid}/versions", files={"file": ("b.txt", b"second edition about bharani nakshatra")})
    assert search(client, "ashwini", strategy="vector")["results"] == []
    assert search(client, "bharani", strategy="vector")["results"][0]["version_no"] == 2
    conn = db.connect(settings.db_path)
    conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES('other','x','owner','active',?)",
                 (db.now(),))
    for strategy in retrieval.STRATEGIES:
        assert retrieval.search(conn, "other", "bharani nakshatra", strategy) == []
    knowledge.ingest(conn, "other", "mine.txt", b"my own bharani note", "Mine", "unreviewed", 10_000)
    mine = retrieval.search(conn, "other", "bharani", "hybrid")
    assert len(mine) == 1 and mine[0]["title"] == "Mine"
    conn.close()


# ---- measured evaluation --------------------------------------------------

@pytest.fixture(scope="module")
def measured():
    spec, results, report = eval_retrieval.run()
    return spec, report["summary"]


def test_evaluation_set_is_well_formed(measured):
    spec, _ = measured
    names = {d["name"] for d in spec["documents"]}
    texts = {d["name"]: d["text"] for d in spec["documents"]}
    assert len({q["id"] for q in spec["questions"]}) == len(spec["questions"])
    for q in spec["questions"]:
        assert (q["type"] == "negative") == (q["gold"] == [])
        for g in q["gold"]:
            assert g["doc"] in names and g.get("contains", "") in texts[g["doc"]]


def test_retrieval_does_not_fall_below_the_recorded_baseline(measured):
    # Floors sit a little under the values measured on 2026-12-08 (docs/research/retrieval_eval.md):
    # keyword recall@5 0.833, MRR 0.801; vector 0.917 / 0.856; hybrid 0.917 / 0.861; negatives 100%.
    _, s = measured
    assert s["keyword"]["recall@5"] >= 0.80 and s["keyword"]["mrr"] >= 0.78
    assert s["vector"]["recall@5"] >= 0.90 and s["vector"]["negatives_correctly_empty"] == 1.0
    assert s["hybrid"]["recall@5"] >= 0.90 and s["hybrid"]["mrr"] >= 0.84
    assert s["hybrid"]["negatives_correctly_empty"] == 1.0
    assert s["hybrid"]["recall@5"] >= s["keyword"]["recall@5"]
    # Apart from the cross-lingual questions, hybrid finds every answerable question in the top 5.
    assert all(q.startswith("x") for q in s["hybrid"]["missed"])


def test_known_limitation_cross_lingual_is_measured_not_hidden(measured):
    _, s = measured
    for strategy in retrieval.STRATEGIES:
        assert s[strategy]["by_type"]["cross-lingual"]["recall@5"] == 0.0


def test_published_report_matches_what_the_code_measures_now(measured):
    _, s = measured
    saved = json.loads(eval_retrieval.REPORT.with_suffix(".json").read_text(encoding="utf-8"))["summary"]
    for strategy in retrieval.STRATEGIES:
        for key in ("recall@1", "recall@5", "mrr", "ndcg@5", "negatives_correctly_empty", "missed"):
            assert saved[strategy][key] == pytest.approx(s[strategy][key]) if key != "missed" \
                else saved[strategy][key] == s[strategy][key], (strategy, key)
