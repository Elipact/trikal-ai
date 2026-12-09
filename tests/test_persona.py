"""Personas: consent, immutable versions, saved charts, export, deletion, owner isolation."""
import pytest

from core import db
from core.errors import ApiError
from services import persona

BIRTH = {"birth_date": "2000-01-01", "birth_time": "12:00:00", "timezone": "Asia/Kolkata",
         "latitude": 28.6139, "longitude": 77.2090}


def make(client, **extra) -> str:
    r = client.post("/api/v1/personas", json={"alias": "Fictional A", "consent_store_profile": True, **extra})
    assert r.status_code == 201
    return r.json()["id"]


def test_consent_is_required_and_recorded(client):
    r = client.post("/api/v1/personas", json={"alias": "Fictional A"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "consent_required"
    assert client.get("/api/v1/personas").json() == []
    pid = make(client)
    p = client.get(f"/api/v1/personas/{pid}").json()
    assert [c["purpose"] for c in p["consents"]] == ["store_profile"]
    assert p["fact_category"] == "SELF-REPORTED FACT"


def test_versions_are_numbered_and_history_is_kept(client):
    pid = make(client, context={"goal": "finish a certification"}, birth=BIRTH)
    r = client.post(f"/api/v1/personas/{pid}/versions",
                    json={"alias": "Fictional B", "context": {"goal": "changed"}})
    assert r.status_code == 201 and r.json()["version_no"] == 2
    p = client.get(f"/api/v1/personas/{pid}").json()
    assert p["alias"] == "Fictional B"
    assert [v["version_no"] for v in p["versions"]] == [2, 1]
    assert p["versions"][1]["data"]["context"] == {"goal": "finish a certification"}
    assert p["versions"][1]["data"]["birth"]["birth_date"] == "2000-01-01"
    assert p["versions"][0]["data"]["birth"] is None
    assert client.get("/api/v1/personas").json()[0]["latest_version"] == 2


def test_consent_grant_and_revoke(client):
    pid = make(client)
    assert client.post(f"/api/v1/personas/{pid}/consents", json={"purpose": "nonsense"}).status_code == 422
    cid = client.post(f"/api/v1/personas/{pid}/consents", json={"purpose": "reminders"}).json()["id"]
    assert client.post(f"/api/v1/personas/{pid}/consents", json={"purpose": "reminders"}).json()["already_granted"]
    assert client.post(f"/api/v1/personas/{pid}/consents/{cid}/revoke").status_code == 200
    consents = {c["purpose"]: c for c in client.get(f"/api/v1/personas/{pid}").json()["consents"]}
    assert consents["reminders"]["revoked_at"] is not None
    storage = consents["store_profile"]["id"]
    r = client.post(f"/api/v1/personas/{pid}/consents/{storage}/revoke")
    assert r.status_code == 409 and r.json()["error"]["code"] == "delete_persona_instead"


def test_saved_chart_is_linked_reproducible_and_exported(client):
    pid = make(client, birth=BIRTH)
    r = client.post("/api/v1/charts/calculate", json={**BIRTH, "save": True, "persona_id": pid})
    assert r.status_code == 200
    saved = r.json()["saved"]
    again = client.post("/api/v1/charts/calculate", json={**BIRTH, "save": True, "persona_id": pid}).json()
    assert again["saved"]["calculation_hash"] == saved["calculation_hash"]  # deterministic
    stored = client.get(f"/api/v1/charts/{saved['chart_run_id']}").json()
    assert stored["result"]["grahas"] == r.json()["grahas"] and stored["persona_id"] == pid
    assert len(client.get("/api/v1/charts", params={"persona_id": pid}).json()) == 2
    # Not saved unless asked; persona_id without save is refused rather than ignored.
    assert "saved" not in client.post("/api/v1/charts/calculate", json=BIRTH).json()
    assert client.post("/api/v1/charts/calculate", json={**BIRTH, "persona_id": pid}).status_code == 422
    assert client.post("/api/v1/charts/calculate",
                       json={**BIRTH, "save": True, "persona_id": "nope"}).status_code == 404
    export = client.get(f"/api/v1/personas/{pid}/export").json()
    assert len(export["chart_runs"]) == 2 and export["forecasts"] == []


def test_delete_removes_every_linked_row(client, settings):
    pid = make(client, birth=BIRTH)
    client.post("/api/v1/charts/calculate", json={**BIRTH, "save": True, "persona_id": pid})
    deadline = "2099-01-01T00:00:00+00:00"
    fid = client.post("/api/v1/forecasts", json={
        "persona_id": pid, "question": "Fictional event?", "criteria": "Documented",
        "deadline": deadline, "probability": 0.6, "basis": "test"}).json()["id"]
    client.post(f"/api/v1/forecasts/{fid}/outcome", json={"occurred": True, "evidence": "fictional"})
    r = client.delete(f"/api/v1/personas/{pid}")
    assert r.status_code == 200 and r.json()["deleted_rows"]["forecasts"] == 1
    assert client.get(f"/api/v1/personas/{pid}").status_code == 404
    assert client.delete(f"/api/v1/personas/{pid}").status_code == 404
    conn = db.connect(settings.db_path)
    for table in ("personas", "persona_versions", "consents", "chart_runs", "forecasts", "outcomes"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
    # The audit trail keeps the action and ID only, never the profile content.
    details = " ".join(r[0] for r in conn.execute("SELECT details FROM audit_events"))
    assert "Fictional" not in details
    conn.close()


def test_other_owner_cannot_read_or_delete(client, settings):
    pid = make(client)
    conn = db.connect(settings.db_path)
    conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES('other','x','owner','active',?)",
                 (db.now(),))
    for call in (lambda: persona.get(conn, "other", pid), lambda: persona.delete(conn, "other", pid),
                 lambda: persona.export(conn, "other", pid),
                 lambda: persona.add_version(conn, "other", pid, "x", {}, None)):
        with pytest.raises(ApiError) as e:
            call()
        assert e.value.status == 404
    assert persona.list_all(conn, "other") == []
    conn.close()


def test_oversized_snapshot_rejected(client):
    r = client.post("/api/v1/personas", json={"alias": "Fictional", "consent_store_profile": True,
                                              "context": {"blob": "x" * 120_000}})
    assert r.status_code == 422
