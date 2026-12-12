"""Phase 20 (first slice): recurring local tasks, run history, outcome reminders."""
from datetime import datetime, timedelta, timezone

import pytest

from core import db
from services import backup, scheduler

FUTURE = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
PAST = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()


@pytest.fixture()
def pid(client) -> str:
    p = client.post("/api/v1/personas", json={"alias": "Fictional", "consent_store_profile": True}).json()["id"]
    assert client.post(f"/api/v1/personas/{p}/consents", json={"purpose": "reminders"}).status_code == 201
    return p


def backdated(settings, pid, fid, prior=None) -> str:
    """A forecast whose deadline has already passed (inserted directly; the API refuses past deadlines)."""
    conn = db.connect(settings.db_path)
    owner = db.local_owner_id(conn)
    version = conn.execute("SELECT id FROM persona_versions WHERE persona_id=?", (pid,)).fetchone()[0]
    conn.execute("INSERT INTO forecasts(id,owner_id,persona_id,persona_version_id,prior_forecast_id,question,criteria,"
                 "deadline,category,probability,baseline,basis,created_at) "
                 "VALUES(?,?,?,?,?,?,'c',?,'experimental',0.3,0.5,'b',?)",
                 (fid, owner, pid, version, prior, "Fictional question " + fid, PAST, PAST))
    conn.commit()
    conn.close()
    return fid


def open_future(client, pid) -> str:
    r = client.post("/api/v1/forecasts", json={
        "persona_id": pid, "question": "Will fictional event Y occur?", "criteria": "A dated document shows Y",
        "deadline": FUTURE, "category": "experimental", "probability": 0.6, "baseline": 0.5, "basis": "manual"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_nothing_is_configured_or_enabled_by_default(client):
    s = client.get("/api/v1/scheduler/tasks").json()
    assert {t["kind"] for t in s["tasks"]} == {"outcome_reminders", "backup"}
    assert all(not t["configured"] and not t["enabled"] and t["next_run_at"] is None for t in s["tasks"])
    assert "not running" in s["scheduler_thread"]          # ENABLE_SCHEDULER is off under test
    assert client.get("/api/v1/reminders").json() == []
    # an unconfigured task cannot be run, and nothing runs on its own
    assert client.post("/api/v1/scheduler/tasks/backup/run").status_code == 422
    assert client.post("/api/v1/scheduler/tasks/nonsense/run").status_code == 404


def test_task_settings_are_validated(client):
    put = lambda kind, **b: client.put(f"/api/v1/scheduler/tasks/{kind}", json=b)  # noqa: E731
    assert put("backup", interval_hours=0, enabled=True).status_code == 422
    assert put("backup", interval_hours=9000, enabled=True).status_code == 422
    assert put("backup", interval_hours=24).status_code == 422
    assert put("backup", interval_hours=24, enabled=True, extra=1).status_code == 422
    assert put("nonsense", interval_hours=24, enabled=True).status_code == 404
    t = put("backup", interval_hours=24, enabled=False).json()
    assert t["configured"] and not t["enabled"] and t["next_run_at"] is None


def test_reminders_only_for_overdue_unresolved_latest_forecasts(client, pid, settings):
    overdue = backdated(settings, pid, "overdue")
    with_outcome = backdated(settings, pid, "resolved")
    assert client.post(f"/api/v1/forecasts/{with_outcome}/outcome",
                       json={"occurred": False, "evidence": "fictional note"}).status_code in (200, 201)
    voided = backdated(settings, pid, "voided")
    assert client.post(f"/api/v1/forecasts/{voided}/void",
                       json={"state": "unverifiable", "reason": "no record exists"}).status_code in (200, 201)
    backdated(settings, pid, "superseded")
    backdated(settings, pid, "revision", prior="superseded")
    open_future(client, pid)

    client.put("/api/v1/scheduler/tasks/outcome_reminders", json={"interval_hours": 24, "enabled": True})
    run = client.post("/api/v1/scheduler/tasks/outcome_reminders/run").json()
    assert run["status"] == "succeeded" and run["detail"] == "2 new reminder(s)"
    got = client.get("/api/v1/reminders").json()
    assert sorted(r["forecast_id"] for r in got) == ["overdue", "revision"]
    assert all(r["state"] == "open" for r in got)

    # running again does not duplicate
    assert client.post("/api/v1/scheduler/tasks/outcome_reminders/run").json()["detail"] == "0 new reminder(s)"
    assert len(client.get("/api/v1/reminders").json()) == 2

    # recording the outcome resolves the reminder without anyone touching it
    client.post(f"/api/v1/forecasts/{overdue}/outcome", json={"occurred": True, "evidence": "fictional note"})
    assert [r["forecast_id"] for r in client.get("/api/v1/reminders").json()] == ["revision"]
    states = {r["forecast_id"]: r["state"] for r in client.get("/api/v1/reminders?include_closed=true").json()}
    assert states == {"overdue": "resolved", "revision": "open"}


def test_dismissing_a_reminder_leaves_the_forecast_unresolved(client, pid, settings):
    backdated(settings, pid, "overdue")
    client.put("/api/v1/scheduler/tasks/outcome_reminders", json={"interval_hours": 24, "enabled": True})
    client.post("/api/v1/scheduler/tasks/outcome_reminders/run")
    rid = client.get("/api/v1/reminders").json()[0]["id"]
    out = client.post(f"/api/v1/reminders/{rid}/dismiss").json()
    assert out["state"] == "dismissed" and "unchanged" in out["note"]
    assert client.get("/api/v1/reminders").json() == []
    assert client.post("/api/v1/reminders/does-not-exist/dismiss").status_code == 404
    # no new reminder is made for a dismissed one, and the forecast is still open in the registry
    assert client.post("/api/v1/scheduler/tasks/outcome_reminders/run").json()["detail"] == "0 new reminder(s)"
    conn = db.connect(settings.db_path)
    assert conn.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM forecast_voids").fetchone()[0] == 0
    conn.close()


def test_run_due_respects_enabled_flag_and_time(client, pid, settings):
    backdated(settings, pid, "overdue")
    assert scheduler.run_due(settings) == []                                   # nothing configured
    client.put("/api/v1/scheduler/tasks/outcome_reminders", json={"interval_hours": 6, "enabled": False})
    assert scheduler.run_due(settings) == []                                   # configured but off
    client.put("/api/v1/scheduler/tasks/outcome_reminders", json={"interval_hours": 6, "enabled": True})
    ran = scheduler.run_due(settings)
    assert [(r["kind"], r["trigger"], r["status"]) for r in ran] == [("outcome_reminders", "schedule", "succeeded")]
    assert scheduler.run_due(settings) == []                                   # next run is six hours away
    task = next(t for t in client.get("/api/v1/scheduler/tasks").json()["tasks"] if t["kind"] == "outcome_reminders")
    gap = datetime.fromisoformat(task["next_run_at"]) - datetime.now(timezone.utc)
    assert timedelta(hours=5, minutes=59) < gap <= timedelta(hours=6)
    later = datetime.now(timezone.utc) + timedelta(hours=6, minutes=1)
    assert len(scheduler.run_due(settings, at=later)) == 1                     # one run, not one per missed interval
    runs = client.get("/api/v1/scheduler/tasks/outcome_reminders/runs").json()
    assert [r["trigger"] for r in runs] == ["schedule", "schedule"]


def test_backup_task_makes_a_backup_that_verifies(client, settings):
    client.put("/api/v1/scheduler/tasks/backup", json={"interval_hours": 24, "enabled": True})
    run = client.post("/api/v1/scheduler/tasks/backup/run").json()
    assert run["status"] == "succeeded" and run["detail"].startswith("backup folder ")
    found = backup.list_backups(backup.default_root(settings))
    assert len(found) == 1
    import pathlib
    assert backup.verify(pathlib.Path(found[0]["path"]))["ok"] is True
    assert "/" not in run["detail"].split("backup folder ")[1]                # folder name only, no full path


def test_a_failing_task_is_recorded_and_does_not_stop_the_scheduler(client, settings, monkeypatch):
    client.put("/api/v1/scheduler/tasks/backup", json={"interval_hours": 1, "enabled": True})
    client.put("/api/v1/scheduler/tasks/outcome_reminders", json={"interval_hours": 1, "enabled": True})

    def boom(conn, owner_id, s):
        raise RuntimeError("disk is fictional")
    monkeypatch.setitem(scheduler.HANDLERS, "backup", boom)
    ran = {r["kind"]: r for r in scheduler.run_due(settings)}
    assert ran["backup"]["status"] == "failed" and "RuntimeError: disk is fictional" in ran["backup"]["detail"]
    assert ran["outcome_reminders"]["status"] == "succeeded"
    last = next(t for t in client.get("/api/v1/scheduler/tasks").json()["tasks"] if t["kind"] == "backup")["last_run"]
    assert last["status"] == "failed"
    conn = db.connect(settings.db_path)
    with pytest.raises(Exception):
        conn.execute("UPDATE task_runs SET status='succeeded'")               # history cannot be rewritten
    conn.close()


def test_scheduler_thread_starts_and_stops(settings):
    db.migrate(settings.db_path)
    t = scheduler.Scheduler(settings, poll_seconds=0.05)
    t.start()
    t.stop()
    t.join(timeout=5)
    assert not t.is_alive()


def test_deleting_a_persona_removes_its_reminders(client, pid, settings):
    backdated(settings, pid, "overdue")
    client.put("/api/v1/scheduler/tasks/outcome_reminders", json={"interval_hours": 24, "enabled": True})
    client.post("/api/v1/scheduler/tasks/outcome_reminders/run")
    assert len(client.get("/api/v1/reminders").json()) == 1
    assert client.delete(f"/api/v1/personas/{pid}").status_code in (200, 204)
    assert client.get("/api/v1/reminders").json() == []


def test_no_reminder_without_the_personas_reminders_consent(client, settings):
    p = client.post("/api/v1/personas", json={"alias": "No reminders", "consent_store_profile": True}).json()["id"]
    backdated(settings, p, "f-no-consent")
    conn = db.connect(settings.db_path)
    try:
        msg = scheduler._run_outcome_reminders(conn, db.local_owner_id(conn), settings)
        assert "0 new reminder(s)" in msg and "1 held back" in msg
        assert conn.execute("SELECT COUNT(*) FROM reminders").fetchone()[0] == 0
    finally:
        conn.close()
