"""Phase 13: closing forecasts without an outcome, reviewing outcomes, and the fuller metrics."""
import csv
import io
import math
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from core import db
from core.errors import ApiError
from services import evaluation as ev
from services import forecasting

FUTURE = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
PAST = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()


@pytest.fixture()
def pid(client) -> str:
    return client.post("/api/v1/personas", json={"alias": "Fictional", "consent_store_profile": True}).json()["id"]


def register(client, pid, **kw) -> str:
    body = {"persona_id": pid, "question": "Will fictional event X occur?", "criteria": "A dated document shows X",
            "deadline": FUTURE, "category": "experimental", "probability": 0.7, "baseline": 0.5, "basis": "manual", **kw}
    r = client.post("/api/v1/forecasts", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def backdated(settings, pid, fid="old", probability=0.2, baseline=0.5) -> str:
    """A forecast whose deadline has already passed (inserted directly; the API refuses past deadlines)."""
    conn = db.connect(settings.db_path)
    owner = db.local_owner_id(conn)
    version = conn.execute("SELECT id FROM persona_versions WHERE persona_id=?", (pid,)).fetchone()[0]
    conn.execute("INSERT INTO forecasts(id,owner_id,persona_id,persona_version_id,question,criteria,deadline,"
                 "category,probability,baseline,basis,created_at) VALUES(?,?,?,?,'q','c',?,'experimental',?,?,'b',?)",
                 (fid, owner, pid, version, PAST, probability, baseline, PAST))
    conn.commit()
    conn.close()
    return fid


def status_of(client, fid):
    return next(f for f in client.get("/api/v1/forecasts").json() if f["id"] == fid)


# ---- metric functions on known values -------------------------------------

def test_log_loss_known_values():
    assert ev.log_loss([]) is None
    assert ev.log_loss([(0.5, 1)]) == pytest.approx(math.log(2))
    assert ev.log_loss([(0.8, 1), (0.8, 0)]) == pytest.approx((-math.log(0.8) - math.log(0.2)) / 2)
    # A confident miss is clipped at 0.99 instead of being infinite, and the clip is reported.
    assert ev.log_loss([(1.0, 0)]) == pytest.approx(-math.log(0.01))
    assert ev.log_loss([(0.0, 0)]) == pytest.approx(-math.log(0.99))


def test_skill_score():
    assert ev.skill_score(0.09, 0.25) == pytest.approx(0.64)
    assert ev.skill_score(0.25, 0.25) == pytest.approx(0.0)
    assert ev.skill_score(0.30, 0.25) == pytest.approx(-0.2)        # worse than the baseline
    assert ev.skill_score(0.1, 0.0) is None and ev.skill_score(None, 0.2) is None and ev.skill_score(0.1, None) is None


def test_calibration_table_and_ece():
    pairs = [(0.1, 0), (0.1, 0), (0.1, 1), (0.9, 1), (0.9, 1), (1.0, 1), (0.5, 0)]
    table = ev.calibration(pairs)
    assert [row["range"] for row in table] == ["0.0-0.2", "0.2-0.4", "0.4-0.6", "0.6-0.8", "0.8-1.0"]
    assert [row["n"] for row in table] == [3, 0, 1, 0, 3]
    assert table[0]["mean_forecast"] == pytest.approx(0.1) and table[0]["observed_rate"] == pytest.approx(1 / 3)
    assert table[4]["mean_forecast"] == pytest.approx(2.8 / 3) and table[4]["observed_rate"] == 1.0   # p = 1.0 included
    assert table[1]["observed_rate"] is None
    expected = (3 * abs(0.1 - 1 / 3) + 1 * abs(0.5 - 0.0) + 3 * abs(2.8 / 3 - 1.0)) / 7
    assert ev.expected_calibration_error(table) == pytest.approx(expected)
    assert ev.expected_calibration_error(ev.calibration([])) is None
    perfect = ev.calibration([(0.0, 0)] * 4 + [(1.0, 1)] * 4)
    assert ev.expected_calibration_error(perfect) == 0.0


def test_bootstrap_interval_is_withheld_for_small_samples_and_reproducible():
    small = ev.brier_interval([(0.7, 1)] * 9)
    assert small["available"] is False and "at least 10" in small["reason"]
    pairs = [(0.7, 1), (0.7, 0), (0.2, 0), (0.9, 1), (0.6, 0), (0.3, 1), (0.8, 1), (0.1, 0), (0.5, 1), (0.4, 0)]
    a, b = ev.brier_interval(pairs), ev.brier_interval(pairs)
    assert a == b and a["available"] is True
    assert a["low"] <= ev.brier(pairs) <= a["high"] and a["low"] < a["high"]
    assert "independent" in a["caveat"]


# ---- closing without an outcome -------------------------------------------

def test_cancel_only_before_deadline_unverifiable_only_after(client, pid, settings):
    live, old = register(client, pid), backdated(settings, pid)

    def void(fid, state, reason="because"):
        r = client.post(f"/api/v1/forecasts/{fid}/void", json={"state": state, "reason": reason})
        return r.status_code, (r.json().get("error") or {}).get("code")
    assert void(live, "unverifiable") == (422, "before_deadline")
    assert void(old, "cancelled") == (422, "after_deadline")
    assert void(live, "abandoned")[0] == 422 and void(live, "cancelled", "  ")[0] == 422
    assert void(live, "cancelled", "question was a duplicate") == (201, None)
    assert void(old, "unverifiable", "no record exists either way") == (201, None)
    assert (status_of(client, live)["status"], status_of(client, old)["status"]) == ("cancelled", "unverifiable")
    assert status_of(client, live)["void_reason"] == "question was a duplicate"
    # A closed forecast accepts nothing further.
    for path, body in ((f"/api/v1/forecasts/{live}/outcome", {"occurred": True, "evidence": "x"}),
                       (f"/api/v1/forecasts/{live}/void", {"state": "invalid", "reason": "x"}),
                       (f"/api/v1/forecasts/{live}/revisions", {"question": "q", "criteria": "c", "deadline": FUTURE, "basis": "b"})):
        r = client.post(path, json=body)
        assert r.status_code == 409 and r.json()["error"]["code"] == "already_closed", path
    assert client.post("/api/v1/forecasts/nope/void", json={"state": "invalid", "reason": "x"}).status_code == 404


def test_invalid_is_allowed_any_time_and_voids_are_counted_not_scored(client, pid, settings):
    a, b, c = register(client, pid), register(client, pid), register(client, pid, probability=0.9)
    old = backdated(settings, pid)
    client.post(f"/api/v1/forecasts/{a}/void", json={"state": "invalid", "reason": "criteria were ambiguous"})
    client.post(f"/api/v1/forecasts/{old}/void", json={"state": "invalid", "reason": "criteria were ambiguous"})
    client.post(f"/api/v1/forecasts/{c}/outcome", json={"occurred": True, "evidence": "fictional"})
    m = client.get("/api/v1/evaluation/metrics").json()
    assert m["forecast_chains"] == 4
    assert (m["status_counts"]["invalid"], m["status_counts"]["active"], m["status_counts"]["occurred"]) == (2, 1, 1)
    assert m["resolved_scored"] == 1 and m["brier_latest_revision"] == pytest.approx(0.01)   # voids not scored
    assert m["rates"]["void_share_of_closed"] == pytest.approx(2 / 3)
    assert b in [f["id"] for f in client.get("/api/v1/forecasts").json() if f["status"] == "active"]


def test_a_resolved_forecast_cannot_be_voided_and_void_rows_are_immutable(client, pid, settings):
    fid = register(client, pid)
    client.post(f"/api/v1/forecasts/{fid}/outcome", json={"occurred": True, "evidence": "fictional"})
    r = client.post(f"/api/v1/forecasts/{fid}/void", json={"state": "invalid", "reason": "regret"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_resolved"
    other = register(client, pid)
    client.post(f"/api/v1/forecasts/{other}/void", json={"state": "cancelled", "reason": "x"})
    conn = db.connect(settings.db_path)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE forecast_voids SET state='invalid'")
    conn.close()


# ---- reviewing outcomes ---------------------------------------------------

def test_outcome_review_confirms_or_disputes_without_editing_the_outcome(client, pid, settings):
    fid = register(client, pid)
    review = {"verdict": "confirms", "basis": "certificate dated 2026-12-08", "adjudicator": "a fictional second person"}
    r = client.post(f"/api/v1/forecasts/{fid}/outcome/reviews", json=review)
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_outcome"
    client.post(f"/api/v1/forecasts/{fid}/outcome", json={"occurred": True, "evidence": "fictional"})
    assert status_of(client, fid)["verification"] == "user-reported"
    assert client.post(f"/api/v1/forecasts/{fid}/outcome/reviews", json={**review, "verdict": "agrees"}).status_code == 422
    assert client.post(f"/api/v1/forecasts/{fid}/outcome/reviews", json={**review, "adjudicator": " "}).status_code == 422
    assert client.post(f"/api/v1/forecasts/{fid}/outcome/reviews", json={**review, "evidence_source_id": "nope"}).status_code == 404
    ok = client.post(f"/api/v1/forecasts/{fid}/outcome/reviews", json=review)
    assert ok.status_code == 201 and ok.json()["verification"] == "confirmed-by-review"
    f = status_of(client, fid)
    assert f["verification"] == "confirmed-by-review" and f["reviews"][0]["adjudicator"] == "a fictional second person"
    assert f["verification_class"] == "user-reported" and f["occurred"] == 1      # the outcome row itself is untouched
    client.post(f"/api/v1/forecasts/{fid}/outcome/reviews",
                json={"verdict": "disputes", "basis": "the certificate is for a different event", "adjudicator": "another fictional person"})
    assert status_of(client, fid)["verification"] == "disputed" and len(status_of(client, fid)["reviews"]) == 2
    conn = db.connect(settings.db_path)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE outcome_reviews SET verdict='confirms'")
    conn.close()


def test_review_can_cite_an_ingested_document_and_survives_its_deletion(client, pid):
    fid = register(client, pid)
    client.post(f"/api/v1/forecasts/{fid}/outcome", json={"occurred": True, "evidence": "fictional"})
    sid = client.post("/api/v1/sources", files={"file": ("cert.txt", b"Fictional certificate text.")},
                      data={"title": "Fictional certificate"}).json()["id"]
    client.post(f"/api/v1/forecasts/{fid}/outcome/reviews",
                json={"verdict": "confirms", "basis": "matches the uploaded certificate", "adjudicator": "fictional reviewer",
                      "evidence_source_id": sid})
    assert status_of(client, fid)["reviews"][0]["evidence_source_id"] == sid
    client.delete(f"/api/v1/sources/{sid}")
    f = status_of(client, fid)
    assert f["reviews"][0]["evidence_source_id"] is None and f["verification"] == "confirmed-by-review"


def test_metrics_report_verification_split_and_never_drop_disputed_silently(client, pid):
    ids = [register(client, pid, probability=p) for p in (0.9, 0.6, 0.2)]
    for fid in ids:
        client.post(f"/api/v1/forecasts/{fid}/outcome", json={"occurred": True, "evidence": "fictional"})
    assert client.get("/api/v1/evaluation/metrics").json()["outcome_verification"] == "user-reported only"
    client.post(f"/api/v1/forecasts/{ids[0]}/outcome/reviews", json={"verdict": "confirms", "basis": "doc", "adjudicator": "x"})
    client.post(f"/api/v1/forecasts/{ids[2]}/outcome/reviews", json={"verdict": "disputes", "basis": "doc", "adjudicator": "y"})
    m = client.get("/api/v1/evaluation/metrics").json()
    assert m["verification_counts"] == {"user-reported": 1, "confirmed-by-review": 1, "disputed": 1}
    assert m["brier_latest_revision"] == pytest.approx((0.01 + 0.16 + 0.64) / 3)            # headline keeps all three
    assert m["brier_confirmed_by_review_only"] == pytest.approx(0.01)
    assert m["brier_excluding_disputed"] == pytest.approx((0.01 + 0.16) / 2)
    assert m["outcome_verification"] == "1 confirmed by review, 1 disputed, 1 user-reported only"
    assert "cannot verify who" in m["note"]


def test_full_metrics_on_a_worked_example(client, pid, settings):
    register(client, pid, probability=0.8, baseline=0.5)                           # will occur
    hit = [f["id"] for f in client.get("/api/v1/forecasts").json()][0]
    client.post(f"/api/v1/forecasts/{hit}/outcome", json={"occurred": True, "evidence": "fictional"})
    miss = backdated(settings, pid, "miss", probability=0.3, baseline=0.5)        # did not occur
    client.post(f"/api/v1/forecasts/{miss}/outcome", json={"occurred": False, "evidence": "deadline passed, fictional"})
    t = register(client, pid, category="traditional", probability=None, baseline=None)
    client.post(f"/api/v1/forecasts/{t}/outcome", json={"occurred": True, "evidence": "fictional"})
    backdated(settings, pid, "stale")                                              # past deadline, never resolved
    m = client.get("/api/v1/evaluation/metrics").json()
    assert m["brier_latest_revision"] == pytest.approx((0.04 + 0.09) / 2)
    assert m["log_loss"] == {"value": pytest.approx((-math.log(0.8) - math.log(0.7)) / 2), "clip": 0.01}
    assert m["paired_baseline_brier"] == pytest.approx(0.25)
    assert m["brier_skill_score_vs_baseline"] == pytest.approx(1 - 0.065 / 0.25)
    assert [row["n"] for row in m["calibration"]] == [0, 1, 0, 0, 1]
    assert m["expected_calibration_error"] == pytest.approx((abs(0.3 - 0) + abs(0.8 - 1)) / 2)
    assert m["brier_interval_95"]["available"] is False
    assert m["by_category"] == {"traditional": 1, "experimental": 3, "scenario": 0}
    assert m["rates"]["past_deadline_without_outcome"] == pytest.approx(1 / 4)
    assert m["rates"]["resolved_without_probability"] == pytest.approx(1 / 3)
    assert m["status_counts"]["unresolved"] == 1


# ---- registration context, export, isolation ------------------------------

def test_registration_context_freezes_what_the_system_contained(client, pid):
    first = register(client, pid)
    client.post("/api/v1/sources", files={"file": ("n.txt", b"A fictional note added later.")}, data={"title": "Later"})
    second = register(client, pid)
    a, b = status_of(client, first)["registration_context"], status_of(client, second)["registration_context"]
    assert a["forecast_model"] == "none (manual entry)" and a["source_versions"] == 0 and b["source_versions"] == 1
    assert a["knowledge_snapshot_sha256"] != b["knowledge_snapshot_sha256"]
    assert a["schema_version"] == b["schema_version"] and a["retrieval_model"] == "char-ngram-hash-v1"
    assert a["reviewed_rules"] == []


def test_csv_export_lists_every_row_including_superseded_and_void(client, pid):
    first = register(client, pid, question='Will "X, Y" occur?')
    second = client.post(f"/api/v1/forecasts/{first}/revisions",
                         json={"question": "Revised?", "criteria": "c", "deadline": FUTURE, "probability": 0.4, "basis": "b"}).json()["id"]
    client.post(f"/api/v1/forecasts/{second}/void", json={"state": "cancelled", "reason": "withdrawn"})
    r = client.get("/api/v1/forecasts.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert [(x["id"], x["status"]) for x in rows] == [(first, "superseded"), (second, "cancelled")]
    assert rows[0]["question"] == 'Will "X, Y" occur?' and rows[1]["prior_forecast_id"] == first
    assert rows[1]["void_reason"] == "withdrawn" and rows[1]["occurred"] == ""


def test_persona_delete_removes_voids_and_reviews_and_export_includes_them(client, pid, settings):
    a, b = register(client, pid), register(client, pid)
    client.post(f"/api/v1/forecasts/{a}/void", json={"state": "invalid", "reason": "x"})
    client.post(f"/api/v1/forecasts/{b}/outcome", json={"occurred": True, "evidence": "fictional"})
    client.post(f"/api/v1/forecasts/{b}/outcome/reviews", json={"verdict": "confirms", "basis": "doc", "adjudicator": "z"})
    ex = client.get(f"/api/v1/personas/{pid}/export").json()
    assert len(ex["outcome_reviews"]) == 1 and {f["void_state"] for f in ex["forecasts"]} == {"invalid", None}
    client.delete(f"/api/v1/personas/{pid}")
    conn = db.connect(settings.db_path)
    for table in ("forecasts", "outcomes", "forecast_voids", "outcome_reviews"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
    conn.close()


def test_owner_isolation(client, pid, settings):
    fid = register(client, pid)
    conn = db.connect(settings.db_path)
    conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES('other','x','owner','active',?)",
                 (db.now(),))
    assert forecasting.export_csv(conn, "other").strip().count("\n") == 0
    for call in (lambda: forecasting.void(conn, "other", fid, "invalid", "x"),
                 lambda: forecasting.review_outcome(conn, "other", fid, "confirms", "b", "a")):
        with pytest.raises(ApiError) as e:
            call()
        assert e.value.status == 404
    conn.close()
