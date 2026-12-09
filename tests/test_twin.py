"""Phase 09: life events, facts, goals, corrections with history, as-of snapshots, timeline,
missing-data report, third-party and minor gates, export/delete propagation. Fictional data only."""
import time
from datetime import date, datetime, timedelta, timezone

import pytest

from core import db
from core.errors import ApiError
from services import twin

BIRTH = {"birth_date": "1990-05-15", "birth_time": "12:00:00", "timezone": "Asia/Kolkata",
         "latitude": 28.6139, "longitude": 77.2090}
FUTURE = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()


def make(client, **extra) -> str:
    r = client.post("/api/v1/personas", json={"alias": "Fictional", "consent_store_profile": True, **extra})
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture()
def pid(client) -> str:
    return make(client, birth=BIRTH)


def event(client, pid, **kw):
    body = {"title": "Finished a fictional degree", "domain": "education", "date_start": "2012-06-30", **kw}
    return client.post(f"/api/v1/personas/{pid}/events", json=body)


# ---- validation -----------------------------------------------------------

def test_event_dates_store_only_what_is_known(client, pid):
    def ok(**kw):
        r = event(client, pid, **kw)
        assert r.status_code == 201, r.text
        return r.json()

    def bad(**kw):
        r = event(client, pid, **kw)
        assert r.status_code == 422, r.text
        return r.json()["error"]["field"]
    assert ok()["date_start"] == "2012-06-30"
    assert ok(date_precision="month", date_start="2012-06")["date_start"] == "2012-06"
    assert ok(date_precision="year", date_start="2012")["date_start"] == "2012"
    assert ok(date_precision="approximate", date_start="2012")["date_precision"] == "approximate"
    r = ok(date_precision="range", date_start="2010-07-01", date_end="2012-06-30")
    assert (r["date_start"], r["date_end"]) == ("2010-07-01", "2012-06-30")
    assert ok(date_precision="unknown", date_start=None)["date_start"] is None
    assert bad(date_precision="year", date_start="2012-06-30") == "date_start"   # more precise than claimed
    assert bad(date_precision="day", date_start="2012") == "date_start"
    assert bad(date_precision="day", date_start="2012-02-30") == "date_start"
    assert bad(date_precision="month", date_start="2012-13") == "date_start"
    assert bad(date_precision="unknown", date_start="2012") == "date_start"
    assert bad(date_precision="range", date_start="2012-01-01", date_end="2011-01-01") == "date_end"
    assert bad(date_precision="day", date_end="2012-07-01") == "date_end"
    assert bad(date_precision="roughly") == "date_precision"
    assert bad(domain="destiny") == "domain"
    assert bad(evidence_state="proven") == "evidence_state"


def test_verified_needs_a_stated_basis_and_categories_are_labelled(client, pid):
    r = event(client, pid, evidence_state="verified")
    assert r.status_code == 422 and r.json()["error"]["code"] == "evidence_note_required"
    v = event(client, pid, evidence_state="verified", evidence_note="degree certificate dated 2012-06-30").json()
    s = event(client, pid, title="Moved city", domain="travel-relocation", date_start="2013-01-10").json()
    d = event(client, pid, title="Unclear job start", domain="career", evidence_state="disputed").json()
    assert (v["category"], s["category"], d["category"]) == \
        ("VERIFIED EVENT", "SELF-REPORTED FACT", "SELF-REPORTED FACT (disputed)")
    g = client.post(f"/api/v1/personas/{pid}/goals", json={"title": "Pass an exam", "domain": "education",
                                                           "target_date": "2030-01-01"}).json()
    assert g["category"].startswith("GOAL") and g["status"] == "active"
    assert client.post(f"/api/v1/personas/{pid}/goals", json={"title": "X", "domain": "career", "status": "fated"}).status_code == 422
    f = client.post(f"/api/v1/personas/{pid}/facts", json={"key": "Profession", "value": "teacher",
                                                           "valid_from": "2013-02-01"}).json()
    assert f["key"] == "profession"
    assert client.post(f"/api/v1/personas/{pid}/facts", json={"key": "city", "value": "X", "valid_from": "2020-01-01",
                                                              "valid_to": "2019-01-01"}).status_code == 422
    assert client.get("/api/v1/twin/vocabulary").json()["evidence_states"] == list(twin.EVIDENCE)


# ---- corrections, retraction, deletion ------------------------------------

def test_correction_keeps_history_and_retraction_needs_a_reason(client, pid):
    first = event(client, pid, date_start="2012-06-30").json()
    fixed = client.post(f"/api/v1/personas/{pid}/events/{first['id']}/correct",
                        json={"title": "Finished a fictional degree", "domain": "education", "date_start": "2013-06-30"})
    assert fixed.status_code == 201 and fixed.json()["supersedes"] == first["id"]
    current = client.get(f"/api/v1/personas/{pid}/events").json()
    assert [e["date_start"] for e in current] == ["2013-06-30"]
    history = client.get(f"/api/v1/personas/{pid}/events", params={"include_history": "true"}).json()
    assert [(e["date_start"], e["current"]) for e in history] == [("2012-06-30", False), ("2013-06-30", True)]
    old = next(e for e in history if not e["current"])
    assert old["superseded_by"] == fixed.json()["id"] and old["superseded_at"] == fixed.json()["recorded_at"]
    again = client.post(f"/api/v1/personas/{pid}/events/{first['id']}/correct",
                        json={"title": "x", "domain": "education", "date_start": "2014-01-01"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "superseded"
    # A failed correction must not leave a half-written new record behind.
    bad = client.post(f"/api/v1/personas/{pid}/events/{fixed.json()['id']}/correct",
                      json={"title": "x", "domain": "nonsense", "date_start": "2014-01-01"})
    assert bad.status_code == 422 and len(client.get(f"/api/v1/personas/{pid}/events").json()) == 1

    rid = fixed.json()["id"]
    assert client.post(f"/api/v1/personas/{pid}/events/{rid}/retract", json={"reason": " "}).status_code == 422
    r = client.post(f"/api/v1/personas/{pid}/events/{rid}/retract", json={"reason": "entered for the wrong person"})
    assert r.status_code == 200 and r.json()["retraction_reason"] == "entered for the wrong person"
    assert client.get(f"/api/v1/personas/{pid}/events").json() == []
    assert len(client.get(f"/api/v1/personas/{pid}/events", params={"include_history": "true"}).json()) == 2
    assert client.delete(f"/api/v1/personas/{pid}/events/{first['id']}").status_code == 200   # erase from history
    assert len(client.get(f"/api/v1/personas/{pid}/events", params={"include_history": "true"}).json()) == 1
    assert client.delete(f"/api/v1/personas/{pid}/events/{first['id']}").status_code == 404


# ---- as-of ----------------------------------------------------------------

def test_as_of_uses_recorded_time_and_valid_time(client, pid):
    client.post(f"/api/v1/personas/{pid}/facts", json={"key": "city", "value": "Jaipur", "valid_to": "2014-12-31"})
    e1 = event(client, pid, date_start="2012-06-30").json()
    time.sleep(0.03)
    checkpoint = db.now()
    time.sleep(0.03)
    client.post(f"/api/v1/personas/{pid}/facts", json={"key": "city", "value": "Pune", "valid_from": "2015-01-01"})
    client.post(f"/api/v1/personas/{pid}/events/{e1['id']}/correct",
                json={"title": "Finished a fictional degree", "domain": "education", "date_start": "2013-06-30"})
    event(client, pid, title="Started a fictional job", domain="career", date_start="2016-03-01")
    client.post(f"/api/v1/personas/{pid}/versions", json={"alias": "Fictional", "context": {"note": "later"}, "birth": BIRTH})

    def view(**params):
        return client.get(f"/api/v1/personas/{pid}/as-of", params=params).json()
    now = view()
    assert [e["date_start"] for e in now["events"]] == ["2013-06-30", "2016-03-01"]
    assert {f["value"] for f in now["facts"]} == {"Jaipur", "Pune"} and now["profile_version"]["version_no"] == 2

    then = view(recorded=checkpoint)                              # before the correction and the new job
    assert [e["date_start"] for e in then["events"]] == ["2012-06-30"]
    assert [f["value"] for f in then["facts"]] == ["Jaipur"] and then["profile_version"]["version_no"] == 1
    assert then["profile_version"]["data"]["context"] == {}

    assert [f["value"] for f in view(valid="2014-06-01")["facts"]] == ["Jaipur"]
    assert [f["value"] for f in view(valid="2015-06-01")["facts"]] == ["Pune"]
    assert [e["date_start"] for e in view(valid="2014-01-01")["events"]] == ["2013-06-30"]   # job not yet started

    before = view(recorded="2000-01-01T00:00:00+00:00")
    assert before["existed"] is False and before["events"] == [] and before["profile_version"] is None
    assert client.get(f"/api/v1/personas/{pid}/as-of", params={"recorded": "yesterday"}).status_code == 422
    assert client.get(f"/api/v1/personas/{pid}/as-of", params={"valid": "2015"}).status_code == 422


def test_forecast_snapshot_ignores_everything_learned_afterwards(client, pid):
    event(client, pid, date_start="2012-06-30")
    fid = client.post("/api/v1/forecasts", json={
        "persona_id": pid, "question": "Will fictional event X occur?", "criteria": "Dated document",
        "deadline": FUTURE, "probability": 0.6, "basis": "manual"}).json()["id"]
    time.sleep(0.03)
    event(client, pid, title="Learned after the forecast", domain="career", date_start="2011-01-01")
    snap = client.get(f"/api/v1/forecasts/{fid}/snapshot").json()
    assert [e["title"] for e in snap["events"]] == ["Finished a fictional degree"]
    assert snap["as_of"]["recorded"] == snap["registered_at"]
    assert len(client.get(f"/api/v1/personas/{pid}/events").json()) == 2
    assert client.get("/api/v1/forecasts/nope/snapshot").status_code == 404


# ---- timeline, completeness -----------------------------------------------

def test_timeline_separates_events_goals_and_predictions(client, pid):
    event(client, pid, date_start="2012-06-30")
    event(client, pid, title="Sometime, date unknown", domain="family", date_precision="unknown", date_start=None)
    client.post(f"/api/v1/personas/{pid}/goals", json={"title": "Pass an exam", "domain": "education"})
    fid = client.post("/api/v1/forecasts", json={
        "persona_id": pid, "question": "Will the exam be passed?", "criteria": "Result sheet",
        "deadline": FUTURE, "probability": 0.7, "basis": "manual"}).json()["id"]
    client.post(f"/api/v1/forecasts/{fid}/outcome", json={"occurred": True, "evidence": "fictional"})
    t = client.get(f"/api/v1/personas/{pid}/timeline").json()
    assert t["birth_date"] == "1990-05-15"
    assert [e["age"] for e in t["events"]] == [22, None] and len(t["undated_events"]) == 1
    band = next(b for b in t["age_bands"] if b["ages"] == "22-30")
    assert band["events"] == [t["events"][0]["id"]]
    assert all(int(b["ages"].split("-")[0].rstrip("+")) <= twin.age_on(date(1990, 5, 15), date.today()) for b in t["age_bands"])
    assert "not predicted" in t["age_band_note"]
    assert t["predictions"][0]["category"].startswith("FORECAST") and t["predictions"][0]["occurred"] == 1
    # A resolved forecast never becomes a life event.
    assert len(t["events"]) == 2 and all("exam" not in e["title"].lower() for e in t["events"])
    assert t["goals"][0]["title"] == "Pass an exam"


def test_completeness_lists_gaps_and_their_consequences(client):
    bare = make(client)
    c = client.get(f"/api/v1/personas/{bare}/completeness").json()
    assert "birth date, time and place" in c["missing"] and "goals" in c["missing"]
    assert "not a quality" in c["note"] and not any("score" in k for k in c)
    fuzzy = make(client, birth={**BIRTH, "birth_time_uncertainty_minutes": 180})
    event(client, fuzzy, evidence_state="verified", evidence_note="certificate")
    c = client.get(f"/api/v1/personas/{fuzzy}/completeness").json()
    by = {i["item"]: i for i in c["items"]}
    assert by["birth date, time and place"]["present"] is True
    assert by["exact birth time"]["present"] is False and "Lagna sign" in by["exact birth time"]["detail"]
    assert by["dated life events"]["present"] and by["verified events"]["present"]
    assert by["consent: reminders"]["present"] is False
    client.post(f"/api/v1/personas/{fuzzy}/consents", json={"purpose": "reminders"})
    assert "consent: reminders" not in client.get(f"/api/v1/personas/{fuzzy}/completeness").json()["missing"]


# ---- gates ----------------------------------------------------------------

def test_third_party_profile_needs_stated_authorization(client):
    body = {"alias": "Friend", "consent_store_profile": True, "profile_of": "other"}
    r = client.post("/api/v1/personas", json=body)
    assert r.status_code == 400 and r.json()["error"]["code"] == "authorization_required"
    assert client.post("/api/v1/personas", json={**body, "third_party_authorized": True}).status_code == 400
    r = client.post("/api/v1/personas", json={**body, "third_party_authorized": True,
                                              "authorization_note": "asked in person, agreed"})
    assert r.status_code == 201
    p = client.get(f"/api/v1/personas/{r.json()['id']}").json()
    assert (p["profile_of"], p["authorization_note"]) == ("other", "asked in person, agreed")
    assert client.get(f"/api/v1/personas/{make(client)}").json()["profile_of"] == "self"
    assert client.post("/api/v1/personas", json={**body, "profile_of": "pet"}).status_code == 422


def test_no_forecasts_for_minors(client):
    child_birth = {**BIRTH, "birth_date": date(date.today().year - 10, 1, 1).isoformat()}
    child = make(client, birth=child_birth)
    assert client.get(f"/api/v1/personas/{child}").json()["is_minor"] is True
    r = client.post("/api/v1/forecasts", json={"persona_id": child, "question": "Q?", "criteria": "C",
                                               "deadline": FUTURE, "basis": "b", "category": "traditional"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "minor_persona"
    assert client.get("/api/v1/forecasts").json() == []
    assert event(client, child, date_start=f"{date.today().year - 3}-01-01").status_code == 201   # records still allowed
    unknown_age = make(client)
    assert client.get(f"/api/v1/personas/{unknown_age}").json()["is_minor"] is None
    assert twin.age_on(date(2008, 12, 9), date(2026, 12, 8)) == 17 and twin.age_on(date(2008, 12, 8), date(2026, 12, 8)) == 18


# ---- export, deletion, isolation ------------------------------------------

def test_export_contains_twin_history_and_delete_removes_it_all(client, pid, settings):
    e = event(client, pid).json()
    client.post(f"/api/v1/personas/{pid}/events/{e['id']}/correct",
                json={"title": "Corrected", "domain": "education", "date_start": "2012-07-01"})
    client.post(f"/api/v1/personas/{pid}/goals", json={"title": "G", "domain": "career"})
    client.post(f"/api/v1/personas/{pid}/facts", json={"key": "city", "value": "X"})
    ex = client.get(f"/api/v1/personas/{pid}/export").json()
    assert len(ex["events"]) == 2 and len(ex["goals"]) == 1 and len(ex["facts"]) == 1   # history included
    r = client.delete(f"/api/v1/personas/{pid}").json()
    assert (r["deleted_rows"]["life_events"], r["deleted_rows"]["goals"], r["deleted_rows"]["persona_facts"]) == (2, 1, 1)
    conn = db.connect(settings.db_path)
    for table in ("life_events", "goals", "persona_facts"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
    details = " ".join(r[0] for r in conn.execute("SELECT details FROM audit_events"))
    assert "Corrected" not in details and "fictional degree" not in details
    conn.close()


def test_owner_and_persona_isolation(client, pid, settings):
    e = event(client, pid).json()
    other_persona = make(client)
    assert client.get(f"/api/v1/personas/{other_persona}/events").json() == []
    assert client.delete(f"/api/v1/personas/{other_persona}/events/{e['id']}").status_code == 404
    assert client.post(f"/api/v1/personas/{other_persona}/events/{e['id']}/retract", json={"reason": "x"}).status_code == 404
    assert client.get("/api/v1/personas/nope/timeline").status_code == 404
    conn = db.connect(settings.db_path)
    conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES('other','x','owner','active',?)",
                 (db.now(),))
    for call in (lambda: twin.list_records(conn, "other", pid, "events"), lambda: twin.timeline(conn, "other", pid),
                 lambda: twin.as_of(conn, "other", pid), lambda: twin.completeness(conn, "other", pid),
                 lambda: twin.add(conn, "other", pid, "goals", {"title": "x", "domain": "career"}),
                 lambda: twin.delete(conn, "other", pid, "events", e["id"])):
        with pytest.raises(ApiError) as err:
            call()
        assert err.value.status == 404
    conn.close()


def test_concurrent_version_writes_do_not_corrupt_numbering(client, pid, settings):
    a, b = db.connect(settings.db_path), db.connect(settings.db_path)
    try:
        owner = db.local_owner_id(a)
        from services import persona
        persona.add_version(a, owner, pid, "Fictional", {"n": 1}, None)
        a.commit()
        persona.add_version(b, owner, pid, "Fictional", {"n": 2}, None)
        b.commit()
    finally:
        a.close()
        b.close()
    versions = client.get(f"/api/v1/personas/{pid}").json()["versions"]
    assert [v["version_no"] for v in versions] == [3, 2, 1]
