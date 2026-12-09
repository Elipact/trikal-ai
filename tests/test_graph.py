"""Phase 05: ontology, entities and aliases, source-linked claims, review, time axes, conflicts,
traversal, export, legacy-edge migration, owner isolation. All content is fictional."""
import time

import pytest

from core import db
from core.errors import ApiError
from services import graph, ontology

A = b"Fictional source A: it says the dasha year has 365.25 days and that Mangala rules Mesha."
B = b"Fictional source B: it says the dasha year has 360 days and that Shukra rules Mesha."


def upload(client, data, title):
    r = client.post("/api/v1/sources", files={"file": (title + ".txt", data)}, data={"title": title})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def claim(client, source_id, subject, predicate, obj, **extra):
    body = {"subject": subject, "predicate": predicate, "object": obj, "source_id": source_id,
            "claim_type": "calculation-definition", "locator": "text; chars 1-80", **extra}
    return client.post("/api/v1/graph/claims", json=body)


@pytest.fixture()
def src(client):
    return upload(client, A, "Source A"), upload(client, B, "Source B")


YEAR = {"type": "Concept", "name": "Vimshottari dasha year"}
D365 = {"type": "Value", "name": "365.25 days"}
D360 = {"type": "Value", "name": "360 days"}


# ---- ontology -------------------------------------------------------------

def test_ontology_is_versioned_and_keeps_private_types_out(client):
    o = client.get("/api/v1/graph/ontology").json()
    assert o["version"] == 1 and "Graha" in o["entity_types"] and "RULES" in o["relations"]
    assert "Persona" in o["reserved_entity_types"] and "Persona" not in o["entity_types"]
    assert not any("cause" in r.lower() for r in o["relations"])
    r = client.post("/api/v1/graph/entities", json={"type": "Persona", "name": "Someone"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "namespace_not_supported"
    r = client.post("/api/v1/graph/entities", json={"type": "Wizard", "name": "X"})
    assert r.json()["error"]["code"] == "unknown_entity_type"
    assert set(ontology.RESERVED_RELATIONS).isdisjoint(ontology.RELATIONS)


# ---- entities, aliases, resolution, merge ---------------------------------

def test_entity_creation_is_idempotent_by_normalised_name_and_alias(client):
    a = client.post("/api/v1/graph/entities", json={"type": "Graha", "name": "Shani", "aliases": ["Saturn", "शनि"]}).json()
    assert a["created"] is True and {x["alias"] for x in a["aliases"]} == {"Saturn", "शनि"}
    for name in ("shani", "  SHANI ", "Saturn", "शनि"):
        again = client.post("/api/v1/graph/entities", json={"type": "Graha", "name": name}).json()
        assert again["id"] == a["id"] and again["created"] is False
    other_type = client.post("/api/v1/graph/entities", json={"type": "Concept", "name": "Shani"}).json()
    assert other_type["created"] is True and other_type["id"] != a["id"]   # same word, different kind of thing
    assert len(client.get("/api/v1/graph/entities", params={"type": "Graha"}).json()) == 1
    assert client.get("/api/v1/graph/entities", params={"q": "satur"}).json()[0]["id"] == a["id"]


def test_diacritic_variants_are_not_silently_merged_but_are_suggested(client):
    plain = client.post("/api/v1/graph/entities", json={"type": "Graha", "name": "Sani"}).json()
    marked = client.post("/api/v1/graph/entities", json={"type": "Graha", "name": "Śani"}).json()
    assert plain["id"] != marked["id"]
    r = client.get("/api/v1/graph/resolve", params={"name": "Sani"}).json()
    assert [e["id"] for e in r["exact"]] == [plain["id"]] and r["ambiguous"] is False
    assert marked["id"] in [e["id"] for e in r["possible_matches"]]
    assert "need a person" in r["note"]
    assert graph.folded_key("Śani") == "sani" and graph.folded_key("Kṛṣṇa") == "krsna"
    assert graph.folded_key("तिथि") == graph.canonical_key("तिथि")       # Indic vowel signs untouched


def test_resolve_reports_ambiguity_across_types(client):
    client.post("/api/v1/graph/entities", json={"type": "Yoga", "name": "Shukla"})
    client.post("/api/v1/graph/entities", json={"type": "Concept", "name": "Shukla"})
    r = client.get("/api/v1/graph/resolve", params={"name": "shukla"}).json()
    assert r["ambiguous"] is True and {e["type"] for e in r["exact"]} == {"Yoga", "Concept"}


def test_alias_clash_requires_an_explicit_merge(client, src):
    guru = client.post("/api/v1/graph/entities", json={"type": "Graha", "name": "Guru"}).json()["id"]
    jup = client.post("/api/v1/graph/entities", json={"type": "Graha", "name": "Jupiter"}).json()["id"]
    r = client.post(f"/api/v1/graph/entities/{guru}/aliases", json={"alias": "Jupiter"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "alias_in_use"
    c = claim(client, src[0], {"id": jup}, "ASSOCIATED_WITH", {"type": "Concept", "name": "Vidya"},
              predicate_label="is linked with", claim_type="traditional-interpretation").json()
    m = client.post(f"/api/v1/graph/entities/{jup}/merge", json={"into_id": guru})
    assert m.status_code == 200 and m.json()["claim_ends_moved"] == 1
    assert "Jupiter" in [a["alias"] for a in m.json()["into"]["aliases"]]
    assert client.get(f"/api/v1/graph/claims/{c['id']}").json()["subject"] == "Guru"
    assert client.post("/api/v1/graph/entities", json={"type": "Graha", "name": "Jupiter"}).json()["id"] == guru
    assert len(client.get("/api/v1/graph/entities", params={"type": "Graha"}).json()) == 1
    assert client.post(f"/api/v1/graph/entities/{jup}/merge", json={"into_id": guru}).status_code == 409
    concept = client.post("/api/v1/graph/entities", json={"type": "Concept", "name": "Guru"}).json()["id"]
    assert client.post(f"/api/v1/graph/entities/{concept}/merge", json={"into_id": guru}).json()["error"]["code"] == "type_mismatch"
    assert client.get("/api/v1/graph/consistency").json()["consistent"] is True


# ---- claims ---------------------------------------------------------------

def test_claim_needs_real_source_locator_and_known_vocabulary(client, src):
    ok = claim(client, src[0], YEAR, "DEFINED_AS", D365, school="project convention")
    assert ok.status_code == 201
    c = ok.json()
    assert (c["status"], c["extractor"], c["source_title"], c["source_version_no"], c["source_stale"]) == \
        ("candidate", "user", "Source A", 1, False)
    assert c["ontology_version"] == 1 and c["subject_type"] == "Concept" and c["object_type"] == "Value"

    def code(**kw):
        body = {"subject": YEAR, "predicate": "DEFINED_AS", "object": D360, "source_id": src[0],
                "claim_type": "calculation-definition", "locator": "x", **kw}
        r = client.post("/api/v1/graph/claims", json=body)
        return r.status_code, r.json()["error"]["code"]
    assert code(source_id="missing") == (404, "not_found")
    assert code(predicate="CAUSES") == (422, "unknown_relation")
    assert code(predicate="EXPERIENCED") == (422, "namespace_not_supported")
    assert code(claim_type="proven fact")[0] == 422
    assert code(locator="   ")[0] == 422
    assert code(predicate="ASSOCIATED_WITH")[0] == 422           # needs the source's own wording
    assert code(subject={"type": "Concept"})[0] == 422
    assert code(object=YEAR)[0] == 422                           # subject and object identical
    assert code(valid_from="2020-01-01", valid_to="2019-01-01")[0] == 422
    assert code(valid_from="next year")[0] == 422
    assert len(client.get("/api/v1/graph/claims").json()) == 1    # failed attempts stored nothing


def test_review_workflow_and_no_automatic_activation(client, src):
    cid = claim(client, src[0], YEAR, "DEFINED_AS", D365).json()["id"]
    assert client.get("/api/v1/graph/claims", params={"status": "reviewed"}).json() == []
    r = client.post(f"/api/v1/graph/claims/{cid}/review", json={"decision": "reviewed", "note": "checked against the text"})
    assert r.status_code == 200 and r.json()["status"] == "reviewed" and r.json()["reviewed_at"]
    assert client.post(f"/api/v1/graph/claims/{cid}/review", json={"decision": "approved"}).status_code == 422
    assert client.post(f"/api/v1/graph/claims/{cid}/review", json={"decision": "rejected"}).json()["status"] == "rejected"
    assert client.post(f"/api/v1/graph/claims/{cid}/review", json={"decision": "candidate"}).json()["reviewed_at"] is None


def test_new_source_version_marks_claims_stale_and_blocks_approval(client, src):
    cid = claim(client, src[0], YEAR, "DEFINED_AS", D365).json()["id"]
    client.post(f"/api/v1/sources/{src[0]}/versions", files={"file": ("a2.txt", b"Revised fictional source A text.")})
    c = client.get(f"/api/v1/graph/claims/{cid}").json()
    assert c["source_stale"] is True and c["source_version_no"] == 1
    r = client.post(f"/api/v1/graph/claims/{cid}/review", json={"decision": "reviewed"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "source_stale"
    assert client.get("/api/v1/graph/consistency").json()["live_claims_citing_an_older_source_version"] == 1
    fresh = client.post(f"/api/v1/graph/claims/{cid}/supersede", json={
        "subject": YEAR, "predicate": "DEFINED_AS", "object": D365, "source_id": src[0],
        "claim_type": "calculation-definition", "locator": "text; chars 1-32"}).json()
    assert fresh["source_stale"] is False and fresh["source_version_no"] == 2


def test_supersede_keeps_history_and_as_of_queries_use_both_clocks(client, src):
    first = claim(client, src[0], YEAR, "DEFINED_AS", D360, valid_from="1900-01-01", valid_to="1999-12-31").json()
    time.sleep(0.02)
    between = db.now()
    time.sleep(0.02)
    second = client.post(f"/api/v1/graph/claims/{first['id']}/supersede", json={
        "subject": YEAR, "predicate": "DEFINED_AS", "object": D365, "source_id": src[0],
        "claim_type": "calculation-definition", "locator": "text; chars 1-80", "valid_from": "2000-01-01"})
    assert second.status_code == 201 and second.json()["supersedes"] == first["id"]
    old = client.get(f"/api/v1/graph/claims/{first['id']}").json()
    assert old["status"] == "superseded" and old["superseded_by"] == second.json()["id"]
    assert old["superseded_at"] == second.json()["recorded_at"] and old["object"] == "360 days"

    def objects(**params):
        return [c["object"] for c in client.get("/api/v1/graph/claims", params=params).json()]
    assert objects() == ["365.25 days"]                                           # current view
    assert set(objects(include_superseded="true")) == {"365.25 days", "360 days"}
    assert objects(as_of_recorded=between) == ["360 days"]                        # what was known then
    assert objects(as_of_recorded="1999-01-01T00:00:00+00:00") == []              # nothing known yet
    assert objects(as_of_valid="2010-06-01") == ["365.25 days"]                   # what holds on that date
    assert objects(as_of_valid="1950-06-01") == []                                # live claim starts in 2000
    assert objects(as_of_valid="1950-06-01", as_of_recorded=between) == ["360 days"]
    for path in (f"/api/v1/graph/claims/{first['id']}/supersede", ):
        r = client.post(path, json={"subject": YEAR, "predicate": "DEFINED_AS", "object": D365,
                                    "source_id": src[0], "claim_type": "hypothesis", "locator": "x"})
        assert r.status_code == 409
    assert client.post(f"/api/v1/graph/claims/{first['id']}/review", json={"decision": "reviewed"}).status_code == 409
    assert client.get("/api/v1/graph/claims", params={"as_of_recorded": "yesterday"}).status_code == 422


# ---- conflicts ------------------------------------------------------------

def test_single_valued_relation_with_two_values_is_listed_as_potential_conflict(client, src):
    a = claim(client, src[0], YEAR, "DEFINED_AS", D365).json()
    b = claim(client, src[1], YEAR, "DEFINED_AS", D360).json()
    c = client.get("/api/v1/graph/conflicts").json()
    assert len(c["potential"]) == 1 and c["recorded"] == [] and c["school_alternatives"] == []
    pair = c["potential"][0]
    assert pair["relation"] == "DEFINED_AS" and pair["single_valued_per"] == "subject"
    assert {x["id"] for x in pair["claims"]} == {a["id"], b["id"]}
    assert {x["source_title"] for x in pair["claims"]} == {"Source A", "Source B"}
    assert "does not decide" in c["note"]
    # Both claims are still there: nothing was resolved or hidden.
    assert len(client.get("/api/v1/graph/claims").json()) == 2
    client.post(f"/api/v1/graph/claims/{b['id']}/review", json={"decision": "rejected"})
    assert client.get("/api/v1/graph/conflicts").json()["potential"] == []


def test_object_side_functional_relation_and_school_alternatives(client, src):
    mesha = {"type": "Rashi", "name": "Mesha"}
    claim(client, src[0], {"type": "Graha", "name": "Mangala"}, "RULES", mesha, school="parashari")
    claim(client, src[1], {"type": "Graha", "name": "Shukra"}, "RULES", mesha, school="parashari")
    claim(client, src[0], {"type": "Graha", "name": "Mangala"}, "RULES", {"type": "Rashi", "name": "Vrishchika"},
          school="parashari")                                    # one lord, two signs: not a conflict
    c = client.get("/api/v1/graph/conflicts").json()
    assert len(c["potential"]) == 1 and c["potential"][0]["single_valued_per"] == "object"
    for cl in client.get("/api/v1/graph/claims").json():
        if cl["subject"] == "Shukra":
            client.delete(f"/api/v1/graph/claims/{cl['id']}")
    claim(client, src[1], {"type": "Graha", "name": "Shukra"}, "RULES", mesha, school="invented school")
    c = client.get("/api/v1/graph/conflicts").json()
    assert c["potential"] == [] and len(c["school_alternatives"]) == 1   # different schools: alternatives


def test_non_overlapping_validity_is_not_a_conflict(client, src):
    claim(client, src[0], YEAR, "DEFINED_AS", D360, valid_to="1999-12-31")
    claim(client, src[1], YEAR, "DEFINED_AS", D365, valid_from="2000-01-01")
    assert client.get("/api/v1/graph/conflicts").json()["potential"] == []


def test_recorded_contradiction_links(client, src):
    a = claim(client, src[0], {"type": "Graha", "name": "Guru"}, "ASSOCIATED_WITH", {"type": "Concept", "name": "Vidya"},
              predicate_label="favours", claim_type="traditional-interpretation").json()["id"]
    b = claim(client, src[1], {"type": "Graha", "name": "Guru"}, "ASSOCIATED_WITH", {"type": "Concept", "name": "Vidya"},
              predicate_label="is unrelated to", claim_type="commentary").json()["id"]
    assert client.get("/api/v1/graph/conflicts").json()["recorded"] == []    # free-text labels are not compared
    link = {"from_claim_id": b, "to_claim_id": a, "relation": "contradicts", "note": "opposite statements"}
    assert client.post("/api/v1/graph/claim-links", json=link).status_code == 201
    assert client.post("/api/v1/graph/claim-links", json=link).status_code == 409
    assert client.post("/api/v1/graph/claim-links", json={**link, "to_claim_id": b}).status_code == 422
    assert client.post("/api/v1/graph/claim-links", json={**link, "relation": "refutes"}).status_code == 422
    rec = client.get("/api/v1/graph/conflicts").json()["recorded"]
    assert len(rec) == 1 and rec[0]["note"] == "opposite statements"
    assert len(client.get(f"/api/v1/graph/claims/{a}").json()["links"]) == 1
    client.delete(f"/api/v1/graph/claims/{b}")
    assert client.get(f"/api/v1/graph/claims/{a}").json()["links"] == []


# ---- traversal, export, deletion ------------------------------------------

def test_bounded_traversal_with_provenance(client, src):
    chain = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon"]
    for x, y in zip(chain, chain[1:]):
        claim(client, src[0], {"type": "Concept", "name": x}, "DEPENDS_ON", {"type": "Concept", "name": y})
    alpha = client.get("/api/v1/graph/entities", params={"q": "alpha"}).json()[0]["id"]
    one = client.get(f"/api/v1/graph/entities/{alpha}/neighbors").json()
    assert {e["name"] for e in one["entities"]} == {"Alpha", "Beta"} and one["claims"][0]["distance"] == 1
    assert one["claims"][0]["source_title"] == "Source A" and one["claims"][0]["locator"]
    three = client.get(f"/api/v1/graph/entities/{alpha}/neighbors", params={"depth": 3}).json()
    assert {e["name"] for e in three["entities"]} == {"Alpha", "Beta", "Gamma", "Delta"}
    capped = client.get(f"/api/v1/graph/entities/{alpha}/neighbors", params={"depth": 99}).json()
    assert capped["depth"] == 3 and "Epsilon" not in {e["name"] for e in capped["entities"]}
    # A rejected claim cuts the path.
    first = next(c for c in client.get("/api/v1/graph/claims").json() if c["subject"] == "Alpha")
    client.post(f"/api/v1/graph/claims/{first['id']}/review", json={"decision": "rejected"})
    assert client.get(f"/api/v1/graph/entities/{alpha}/neighbors", params={"depth": 3}).json()["claims"] == []


def test_export_and_source_deletion_propagation(client, src):
    claim(client, src[0], YEAR, "DEFINED_AS", D365)
    claim(client, src[1], YEAR, "DEFINED_AS", D360)
    ex = client.get("/api/v1/graph/export").json()
    assert len(ex["claims"]) == 2 and ex["ontology"]["version"] == 1
    assert {e["name"] for e in ex["entities"]} == {"Vimshottari dasha year", "365.25 days", "360 days"}
    client.delete(f"/api/v1/sources/{src[1]}")                   # retracting a source removes its claims
    left = client.get("/api/v1/graph/claims").json()
    assert [c["source_title"] for c in left] == ["Source A"]
    assert client.get("/api/v1/graph/conflicts").json()["potential"] == []
    st = client.get("/api/v1/graph/consistency").json()
    assert st["consistent"] is True and st["counts"]["claims"] == 1 and st["counts"]["entities"] == 3


def test_legacy_edge_api_still_works_and_old_rows_migrate_once(client, src, settings):
    r = client.post("/api/v1/graph/edges", json={"source_id": src[0], "subject": "Guru", "predicate": "linked in tradition with",
                                                 "object": "Vidya", "locator": "text"})
    assert r.status_code == 201 and r.json()["status"] == "candidate"
    edge = client.get("/api/v1/graph/edges").json()[0]
    assert (edge["subject"], edge["predicate"], edge["object"]) == ("Guru", "linked in tradition with", "Vidya")
    as_claim = client.get(f"/api/v1/graph/claims/{edge['id']}").json()
    assert (as_claim["predicate"], as_claim["claim_type"]) == ("ASSOCIATED_WITH", "traditional-interpretation")
    conn = db.connect(settings.db_path)
    owner = db.local_owner_id(conn)
    conn.execute("INSERT INTO graph_edges(id,owner_id,source_id,subject,predicate,object,locator,status,recorded_at) "
                 "VALUES('old1',?,?,?,?,?,?,?,?)", (owner, src[0], "Shukra", "mentioned with", "Kala", "p. 1",
                                                    "candidate", "2026-01-01T00:00:00+00:00"))
    conn.execute("INSERT INTO graph_edges(id,owner_id,source_id,subject,predicate,object,locator,status,recorded_at) "
                 "VALUES('old2',?,?,?,?,?,?,?,?)", (owner, src[0], "Same", "is", "same", "p. 2", "candidate", db.now()))
    assert graph.migrate_legacy_edges(conn) == 2 and graph.migrate_legacy_edges(conn) in (0, 1)
    migrated = [c for c in graph.list_claims(conn, owner) if c["subject"] == "Shukra"]
    assert len(migrated) == 1 and migrated[0]["recorded_at"] == "2026-01-01T00:00:00+00:00"
    assert conn.execute("SELECT COUNT(*) FROM graph_edges").fetchone()[0] == 2    # old rows kept
    assert not [c for c in graph.list_claims(conn, owner) if c["subject"] == "Same"]
    conn.close()


def test_owner_isolation(client, src, settings):
    cid = claim(client, src[0], YEAR, "DEFINED_AS", D365).json()["id"]
    eid = client.get("/api/v1/graph/entities").json()[0]["id"]
    conn = db.connect(settings.db_path)
    conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES('other','x','owner','active',?)",
                 (db.now(),))
    assert graph.list_claims(conn, "other") == [] and graph.list_entities(conn, "other") == []
    assert graph.export(conn, "other")["claims"] == [] and graph.conflicts(conn, "other")["potential"] == []
    assert graph.resolve(conn, "other", "Vimshottari dasha year")["exact"] == []
    for call in (lambda: graph.get_claim(conn, "other", cid), lambda: graph.get_entity(conn, "other", eid),
                 lambda: graph.neighbors(conn, "other", eid), lambda: graph.delete_claim(conn, "other", cid),
                 lambda: graph.add_claim(conn, "other", subject={"id": eid}, predicate="DEFINED_AS", object=D360,
                                         claim_type="hypothesis", source_id=src[0], locator="x"),
                 lambda: graph.merge_entities(conn, "other", eid, eid)):
        with pytest.raises(ApiError) as e:
            call()
        assert e.value.status == 404
    conn.close()


def test_entities_can_only_be_deleted_when_unused(client, src):
    cid = claim(client, src[0], YEAR, "DEFINED_AS", D365).json()["id"]
    spare = client.post("/api/v1/graph/entities", json={"type": "Concept", "name": "Unused"}).json()["id"]
    year = client.get("/api/v1/graph/entities", params={"q": "vimshottari"}).json()[0]["id"]
    r = client.delete(f"/api/v1/graph/entities/{year}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "entity_in_use"
    assert client.delete(f"/api/v1/graph/entities/{spare}").status_code == 200
    assert client.post("/api/v1/graph/entities/prune-unused").json() == {"deleted_entities": 0}
    client.delete(f"/api/v1/graph/claims/{cid}")
    assert client.post("/api/v1/graph/entities/prune-unused").json() == {"deleted_entities": 2}
    assert client.get("/api/v1/graph/entities").json() == []
