"""Forecast registry: validation, immutability, revisions, outcome timing, Brier scoring."""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from core import db
from services.evaluation import brier

FUTURE = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
PAST = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()


@pytest.fixture()
def pid(client) -> str:
    return client.post("/api/v1/personas", json={"alias": "Fictional", "consent_store_profile": True}).json()["id"]


def body(pid=None, **kw) -> dict:
    b = {"question": "Will fictional event X occur?", "criteria": "A dated document shows X",
         "deadline": FUTURE, "category": "experimental", "probability": 0.7, "baseline": 0.5,
         "basis": "Manual test estimate", **kw}
    return {**b, "persona_id": pid} if pid else b


def register(client, pid, **kw) -> str:
    r = client.post("/api/v1/forecasts", json=body(pid, **kw))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_brier_known_values():
    assert brier([]) is None
    assert brier([(0.7, 1)]) == pytest.approx(0.09)
    assert brier([(0.7, 1), (0.2, 0), (1.0, 0)]) == pytest.approx((0.09 + 0.04 + 1.0) / 3)
    assert brier([(0.5, 1), (0.5, 0)]) == pytest.approx(0.25)


def test_validation_rules(client, pid):
    def code(**kw):
        r = client.post("/api/v1/forecasts", json=body(pid, **kw))
        return r.status_code, r.json()["error"]["code"]
    assert code(category="empirical") == (422, "empirical_model_unavailable")
    assert code(category="traditional") == (422, "probability_not_allowed")
    assert code(category="scenario") == (422, "probability_not_allowed")
    assert code(deadline=PAST)[0] == 422
    assert code(deadline="2099-01-01T00:00:00")[0] == 422  # no UTC offset
    assert code(deadline="next year")[0] == 422
    assert code(probability=1.2)[0] == 422
    assert code(window_start="2199-01-01T00:00:00+00:00")[0] == 422  # after the deadline
    assert code(criteria="")[0] == 422
    assert client.post("/api/v1/forecasts", json=body("missing")).status_code == 404
    register(client, pid, category="traditional", probability=None)
    assert client.get("/api/v1/forecasts").json()[0]["probability"] is None


def test_forecast_freezes_persona_version(client, pid):
    fid = register(client, pid)
    client.post(f"/api/v1/personas/{pid}/versions", json={"alias": "Fictional", "context": {"later": True}})
    f = next(x for x in client.get("/api/v1/forecasts").json() if x["id"] == fid)
    assert f["persona_version_no"] == 1 and f["status"] == "active"


def test_rows_are_immutable_at_database_level(client, pid, settings):
    fid = register(client, pid)
    client.post(f"/api/v1/forecasts/{fid}/outcome", json={"occurred": True, "evidence": "fictional"})
    conn = db.connect(settings.db_path)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE forecasts SET probability=0.99 WHERE id=?", (fid,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE outcomes SET occurred=0 WHERE forecast_id=?", (fid,))
    conn.close()
    routes = {r.path: r.methods for r in client.app.routes if hasattr(r, "methods")}
    assert not any(m & {"PUT", "PATCH"} for m in routes.values())


def test_outcome_timing_and_single_resolution(client, pid):
    fid = register(client, pid)
    r = client.post(f"/api/v1/forecasts/{fid}/outcome", json={"occurred": False, "evidence": "not yet"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "before_deadline"
    r = client.post(f"/api/v1/forecasts/{fid}/outcome",
                    json={"occurred": True, "evidence": "Fictional record", "actual_date": "2026-12-08"})
    assert r.status_code == 201 and "not independently verified" in r.json()["status"]
    r = client.post(f"/api/v1/forecasts/{fid}/outcome", json={"occurred": True, "evidence": "again"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_resolved"
    f = client.get("/api/v1/forecasts").json()[0]
    assert (f["status"], f["verification_class"], f["actual_date"]) == ("occurred", "user-reported", "2026-12-08")
    assert client.post(f"/api/v1/forecasts/{fid}/revisions", json=body()).status_code == 409


def test_negative_outcome_allowed_after_deadline(client, pid, settings):
    conn = db.connect(settings.db_path)
    owner = db.local_owner_id(conn)
    version = conn.execute("SELECT id FROM persona_versions WHERE persona_id=?", (pid,)).fetchone()[0]
    conn.execute("INSERT INTO forecasts(id,owner_id,persona_id,persona_version_id,question,criteria,deadline,"
                 "category,probability,baseline,basis,created_at) VALUES('old',?,?,?,'q','c',?,'experimental',0.2,0.5,'b',?)",
                 (owner, pid, version, PAST, PAST))
    conn.commit()
    conn.close()
    assert client.get("/api/v1/forecasts").json()[0]["status"] == "unresolved"
    assert client.post("/api/v1/forecasts/old/outcome",
                       json={"occurred": False, "evidence": "deadline passed, fictional"}).status_code == 201
    m = client.get("/api/v1/evaluation/metrics").json()
    assert m["brier_latest_revision"] == pytest.approx(0.04)
    assert m["paired_baseline_brier"] == pytest.approx(0.25)
    assert m["status_counts"]["did-not-occur"] == 1


def test_revision_keeps_original_and_both_are_scored(client, pid):
    first = register(client, pid, probability=0.3)
    r = client.post(f"/api/v1/forecasts/{first}/revisions", json=body(probability=0.9, basis="Changed my mind"))
    assert r.status_code == 201 and r.json()["prior_forecast_id"] == first
    second = r.json()["id"]
    by_id = {f["id"]: f for f in client.get("/api/v1/forecasts").json()}
    assert by_id[first]["status"] == "superseded" and by_id[first]["probability"] == 0.3
    assert by_id[first]["superseded_by"] == second and by_id[second]["prior_forecast_id"] == first
    # The superseded original can be neither resolved nor revised again.
    for path, payload in ((f"/api/v1/forecasts/{first}/outcome", {"occurred": True, "evidence": "x"}),
                          (f"/api/v1/forecasts/{first}/revisions", body())):
        r = client.post(path, json=payload)
        assert r.status_code == 409 and r.json()["error"]["code"] == "superseded"
    client.post(f"/api/v1/forecasts/{second}/outcome", json={"occurred": True, "evidence": "fictional"})
    m = client.get("/api/v1/evaluation/metrics").json()
    assert m["forecast_chains"] == 1 and m["revisions_superseded"] == 1
    assert m["brier_latest_revision"] == pytest.approx(0.01)
    assert m["brier_original_registration"] == pytest.approx(0.49)  # revising late does not hide the first estimate


def test_metrics_count_unscored_and_unresolved(client, pid):
    register(client, pid)
    t = register(client, pid, category="traditional", probability=None, baseline=None)
    client.post(f"/api/v1/forecasts/{t}/outcome", json={"occurred": True, "evidence": "fictional"})
    m = client.get("/api/v1/evaluation/metrics").json()
    assert m["forecast_chains"] == 2 and m["status_counts"]["active"] == 1
    assert m["resolved_without_probability"] == 1 and m["resolved_scored"] == 0
    assert m["brier_latest_revision"] is None and m["outcome_verification"] == "user-reported only"
