"""Phase 16: feedback, learning candidates, evaluation gate, no auto-apply, rule rollback,
and saved calculator runs reaching exports and reports. All content is fictional."""
import sqlite3

import pytest

from core import db
from core.errors import ApiError
from services import learning

BIRTH = {"birth_date": "2000-01-01", "birth_time": "12:00:00", "timezone": "Asia/Kolkata",
         "latitude": 28.6139, "longitude": 77.2090}


def feedback(client, **kw):
    body = {"type": "interpretation-dispute", "text": "The fictional rule's reading disagrees with the text.", **kw}
    return client.post("/api/v1/feedback", json=body)


def candidate(client, **kw):
    body = {"kind": "rule-change", "title": "Correct the fictional rule", "rationale": "The cited text says otherwise.",
            "proposed_change": {"rule_key": "fixture", "change": "replace the interpretation"}, **kw}
    return client.post("/api/v1/learning/candidates", json=body)


# ---- feedback -------------------------------------------------------------

def test_feedback_types_targets_and_lifecycle(client, settings):
    v = client.get("/api/v1/learning/vocabulary").json()
    assert len(v["feedback_types"]) == 8 and "does not change the system" in v["note"]
    f = feedback(client, target_type="rule", target_id="fixture", details={"version": 1}).json()
    assert (f["status"], f["counts_as_evidence"]) == ("open", True)
    assert feedback(client, type="praise").status_code == 422 and feedback(client, target_type="universe").status_code == 422
    assert feedback(client, text="  ").status_code == 422
    u = feedback(client, type="usability", text="The page was pleasant.").json()
    assert u["counts_as_evidence"] is False
    r = client.post(f"/api/v1/feedback/{f['id']}/status", json={"status": "resolved"})
    assert r.status_code == 422 and r.json()["error"]["field"] == "resolution"
    assert client.post(f"/api/v1/feedback/{f['id']}/status", json={"status": "triaged"}).json()["status"] == "triaged"
    done = client.post(f"/api/v1/feedback/{f['id']}/status", json={"status": "resolved", "resolution": "new rule version entered"}).json()
    assert done["status"] == "resolved" and done["resolved_at"]
    assert [x["id"] for x in client.get("/api/v1/feedback", params={"status": "open"}).json()] == [u["id"]]
    assert [x["id"] for x in client.get("/api/v1/feedback", params={"type": "usability"}).json()] == [u["id"]]
    conn = db.connect(settings.db_path)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE feedback SET text='rewritten'")
    conn.close()
    assert client.delete(f"/api/v1/feedback/{u['id']}").status_code == 200
    assert client.delete(f"/api/v1/feedback/{u['id']}").status_code == 404


# ---- candidates -----------------------------------------------------------

def test_candidate_cannot_be_approved_without_an_evaluation(client):
    fid = feedback(client).json()["id"]
    c = candidate(client, feedback_ids=[fid]).json()
    assert (c["status"], c["applies_automatically"], c["evaluation"]) == ("candidate", False, None)
    assert [f["id"] for f in c["feedback"]] == [fid]
    r = client.post(f"/api/v1/learning/candidates/{c['id']}/decision", json={"decision": "approved", "note": "looks right"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_evaluated"
    assert client.post(f"/api/v1/learning/candidates/{c['id']}/applied", json={"reference": "x"}).json()["error"]["code"] == "not_approved"
    assert client.get("/api/v1/feedback").json()[0]["cited_by_candidates"] == [c["id"]]

    def code(**kw):
        return candidate(client, **kw).status_code
    assert code(kind="magic") == 422 and code(proposed_change={}) == 422 and code(title=" ") == 422
    assert code(feedback_ids=["nope"]) == 404


def test_usability_feedback_is_not_evidence_for_rule_or_model_changes(client):
    liked = feedback(client, type="usability", text="Users liked this reading.").json()["id"]
    r = candidate(client, feedback_ids=[liked])
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_evidence"
    for kind in ("claim-change", "calculation-fix", "retrieval-setting", "source-update"):
        assert candidate(client, kind=kind, feedback_ids=[liked]).status_code == 422
    assert candidate(client, kind="documentation", feedback_ids=[liked]).status_code == 201    # wording may follow usability
    assert len(client.get("/api/v1/learning/candidates").json()) == 1


def test_evaluation_gate_negative_result_and_override(client):
    c = candidate(client).json()["id"]

    def evaluate(**kw):
        body = {"method": "Re-read the cited passage", "result": "The passage supports the proposed wording.",
                "supports_change": True, **kw}
        return client.post(f"/api/v1/learning/candidates/{c}/evaluation", json=body)
    assert evaluate(metric_before=0.8).status_code == 422                       # both or neither
    assert evaluate(metric_before=0.8, metric_after=0.9).status_code == 422     # needs a name
    e = evaluate(supports_change=False, metric_name="recall@5", metric_before=0.917, metric_after=0.889).json()
    assert e["status"] == "evaluated" and e["evaluation"]["supports_change"] is False
    assert "held-out" in e["evaluation"]["caution"]
    r = client.post(f"/api/v1/learning/candidates/{c}/decision", json={"decision": "approved", "note": "want it anyway"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "evaluation_negative"
    forced = client.post(f"/api/v1/learning/candidates/{c}/decision",
                         json={"decision": "approved", "note": "accepted the trade-off", "override_negative_evaluation": True}).json()
    assert forced["status"] == "approved" and forced["overrode_evaluation"] == 1          # the override is on record
    assert "Nothing has changed in the system" in forced["what_happens_now"]
    assert evaluate().status_code == 409                                                  # decided: no more evaluations
    held = candidate(client).json()["id"]
    ok = client.post(f"/api/v1/learning/candidates/{held}/evaluation",
                     json={"method": "m", "result": "r", "supports_change": True, "held_out": True}).json()
    assert ok["evaluation"]["caution"] is None


def test_approval_applies_nothing_and_decisions_are_final(client, settings):
    sid = client.post("/api/v1/sources", files={"file": ("s.txt", b"Invented rule text.")}, data={"title": "Invented"}).json()["id"]
    client.post("/api/v1/rules", json={"rule_key": "fixture", "title": "Fixture", "school": "invented", "kind": "general",
                                       "condition": {"pred": "lagna_in_sign", "signs": ["Mesha"]},
                                       "interpretation": "Old reading.", "source_id": sid, "locator": "v. 1"})
    client.post("/api/v1/rules/fixture/versions/1/review", json={"decision": "reviewed"})
    before = client.get("/api/v1/rules/fixture").json()
    c = candidate(client, proposed_change={"rule_key": "fixture", "new_interpretation": "New reading."}).json()["id"]
    client.post(f"/api/v1/learning/candidates/{c}/evaluation", json={"method": "m", "result": "r", "supports_change": True})
    client.post(f"/api/v1/learning/candidates/{c}/decision", json={"decision": "approved", "note": "agreed"})
    assert client.get("/api/v1/rules/fixture").json() == before                          # the rule is untouched
    r = client.post(f"/api/v1/learning/candidates/{c}/decision", json={"decision": "rejected", "note": "changed my mind"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_decided"
    applied = client.post(f"/api/v1/learning/candidates/{c}/applied", json={"reference": "rule fixture version 2"}).json()
    assert applied["applied_reference"] == "rule fixture version 2" and applied["applied_at"]
    conn = db.connect(settings.db_path)
    for sql in ("UPDATE learning_candidates SET status='candidate'", "UPDATE learning_candidates SET title='x'",
                "UPDATE learning_candidates SET proposed_change='{}'"):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)
    conn.execute("INSERT INTO learning_candidates(id,owner_id,kind,title,rationale,proposed_change,proposed_by,status,created_at) "
                 "VALUES('c2',?,?,?,?,?,?,?,?)", (db.local_owner_id(conn), "documentation", "t", "r", "{}", "owner", "candidate", db.now()))
    with pytest.raises(sqlite3.IntegrityError):                                          # the database itself refuses
        conn.execute("UPDATE learning_candidates SET status='approved' WHERE id='c2'")   # approval without evaluation
    conn.close()


def test_rejected_candidates_are_kept_and_summary_counts_everything(client):
    a = candidate(client).json()["id"]
    r = client.post(f"/api/v1/learning/candidates/{a}/decision", json={"decision": "rejected", "note": "the source does not say this"}).json()
    assert r["status"] == "rejected" and "Kept as a record" in r["what_happens_now"]
    assert client.post(f"/api/v1/learning/candidates/{a}/decision", json={"decision": "rejected", "note": " "}).status_code in (409, 422)
    candidate(client)
    feedback(client)
    feedback(client, type="retrieval-miss", text="Search for 'sadesati' found nothing.", target_type="search",
             details={"query": "sadesati", "expected_source": "sade_sati.md"})
    s = client.get("/api/v1/learning/summary").json()
    assert s["candidates_by_status"] == {"candidate": 1, "evaluated": 0, "approved": 0, "rejected": 1}
    assert s["feedback_by_status"]["open"] == 2 and s["feedback_by_type"]["retrieval-miss"] == 1
    assert "No retraining" in s["learning_level_reached"] and "not a measure of accuracy" in s["note"]
    assert [c["status"] for c in client.get("/api/v1/learning/candidates", params={"status": "rejected"}).json()] == ["rejected"]


def test_owner_isolation(client, settings):
    fid = feedback(client).json()["id"]
    cid = candidate(client).json()["id"]
    conn = db.connect(settings.db_path)
    conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES('other','x','owner','active',?)", (db.now(),))
    assert learning.list_feedback(conn, "other") == [] and learning.list_candidates(conn, "other") == []
    for call in (lambda: learning.set_feedback_status(conn, "other", fid, "triaged", None),
                 lambda: learning.decide(conn, "other", cid, "rejected", "x"),
                 lambda: learning.propose(conn, "other", kind="documentation", title="t", rationale="r",
                                          proposed_change={"a": 1}, feedback_ids=[fid])):
        with pytest.raises(ApiError) as e:
            call()
        assert e.value.status == 404
    conn.close()


# ---- rule rollback --------------------------------------------------------

def test_rule_rollback_reactivates_an_earlier_reviewed_version(client):
    sid = client.post("/api/v1/sources", files={"file": ("s.txt", b"Invented rule text.")}, data={"title": "Invented"}).json()["id"]
    kw = {"interpretation": "Invented.", "source_id": sid, "locator": "v. 1"}
    client.post("/api/v1/rules", json={"rule_key": "fixture", "title": "Fixture", "school": "invented", "kind": "general",
                                       "condition": {"pred": "lagna_in_sign", "signs": ["Meena"]}, **kw})
    client.post("/api/v1/rules/fixture/versions/1/review", json={"decision": "reviewed"})
    client.post("/api/v1/rules/fixture/versions", json={"condition": {"pred": "lagna_in_sign", "signs": ["Mesha"]}, **kw})
    client.post("/api/v1/rules/fixture/versions/2/review", json={"decision": "reviewed"})
    client.post("/api/v1/rules/fixture/versions", json={"condition": {"pred": "lagna_in_sign", "signs": ["Tula"]}, **kw})   # never reviewed
    outcome = lambda: client.post("/api/v1/rules/evaluate", json={"birth": BIRTH}).json()["results"][0]  # noqa: E731
    assert (outcome()["version_no"], outcome()["outcome"]) == (2, "absent")

    def roll(to, note="the newer version was entered from the wrong verse"):
        r = client.post("/api/v1/rules/fixture/rollback", json={"to_version": to, "note": note})
        return r.status_code, (r.json().get("error") or {}).get("code")
    assert roll(2) == (409, "already_active") and roll(3) == (409, "never_reviewed") and roll(9) == (404, "not_found")
    assert roll(1, " ")[0] == 422
    assert roll(1) == (200, None)
    rule = client.get("/api/v1/rules/fixture").json()
    assert rule["active_version"] == 1
    assert {v["version_no"]: v["status"] for v in rule["versions"]} == {3: "candidate", 2: "superseded", 1: "reviewed"}
    assert rule["versions"][2]["review_note"].startswith("rollback:")
    assert (outcome()["version_no"], outcome()["outcome"]) == (1, "present")
    assert roll(2) == (200, None) and client.get("/api/v1/rules/fixture").json()["active_version"] == 2   # and forward again


# ---- saved calculator runs in export and report ---------------------------

def test_saved_savings_runs_reach_persona_export_and_report(client):
    pid = client.post("/api/v1/personas", json={"alias": "Fictional", "consent_store_profile": True, "birth": BIRTH}).json()["id"]
    rep = lambda: {s["key"]: s for s in client.post("/api/v1/reports", json={  # noqa: E731
        "persona_id": pid, "depth": "research", "transit_date": "2024-01-01"}).json()["sections"]}
    assert rep()["finance"]["status"] == "unavailable"
    inputs = {"starting_amount": 100000, "monthly_contribution": 5000, "annual_return_pct": 8, "horizon_months": 120}
    saved = client.post("/api/v1/simulations/savings", json={"inputs": inputs, "save": True, "persona_id": pid, "label": "House fund"}).json()
    client.post("/api/v1/simulations/milestone", json={"inputs": {"total_hours": 100, "hours_per_week": 5, "start_date": "2027-01-01"},
                                                       "save": True, "persona_id": pid})
    fin = rep()["finance"]
    assert fin["status"] == "included" and fin["category"] == "CONDITIONAL SCENARIO"
    runs = fin["content"]["saved_savings_calculations"]
    assert len(runs) == 1 and runs[0]["label"] == "House fund" and runs[0]["result"] == saved["result"]
    assert "No probability" in fin["content"]["note"] and rep()["futures"]["status"] == "unavailable"
    ex = client.get(f"/api/v1/personas/{pid}/export").json()
    assert sorted(r["kind"] for r in ex["simulation_runs"]) == ["milestone", "savings"]
    assert next(r for r in ex["simulation_runs"] if r["kind"] == "savings")["result"]["result"] == saved["result"]


def test_owner_can_delete_a_proposal_and_the_deletion_is_audited(client, settings):
    cid = candidate(client).json()["id"]
    client.post(f"/api/v1/learning/candidates/{cid}/decision", json={"decision": "rejected", "note": "no"})
    assert client.delete(f"/api/v1/learning/candidates/{cid}").status_code == 200
    assert client.get("/api/v1/learning/candidates").json() == []
    assert client.delete(f"/api/v1/learning/candidates/{cid}").status_code == 404
    conn = db.connect(settings.db_path)
    row = conn.execute("SELECT details FROM audit_events WHERE action='candidate.delete'").fetchone()
    conn.close()
    assert "rejected" in row[0]
