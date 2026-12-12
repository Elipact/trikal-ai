"""Recurring local tasks (Phase 20, first slice).

Two task kinds exist. Neither is created or enabled until the owner asks for it.
- ``outcome_reminders``: finds forecasts whose deadline has passed and that have no outcome, no
  closure and no later revision, and writes an in-app reminder for each. A reminder is a row the
  page shows; nothing is e-mailed, pushed or sent anywhere.
- ``backup``: makes a backup folder with ``services.backup.create``. Old backups are never deleted
  by the scheduler.

The scheduler is one thread in the server process. It only runs while the server runs: a task
that came due while the server was off runs once at the next start, not once per missed interval.
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

from core import db
from core.config import Settings
from core.errors import invalid, not_found
from services import backup

KINDS = {
    "outcome_reminders": "Write an in-app reminder for each forecast past its deadline with no outcome recorded",
    "backup": "Make a verified-format backup folder next to the database (old backups are kept)",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _task(conn, owner_id: str, kind: str) -> dict | None:
    return db.one(conn, "SELECT * FROM scheduled_tasks WHERE owner_id=? AND kind=?", (owner_id, kind))


def list_tasks(conn, owner_id: str) -> list[dict]:
    out = []
    for kind, what in KINDS.items():
        t = _task(conn, owner_id, kind)
        last = db.one(conn, "SELECT trigger,started_at,finished_at,status,detail FROM task_runs WHERE task_id=? "
                            "ORDER BY started_at DESC, rowid DESC LIMIT 1", (t["id"],)) if t else None
        out.append({"kind": kind, "what_it_does": what, "configured": bool(t),
                    "enabled": bool(t and t["enabled"]), "interval_hours": t["interval_hours"] if t else None,
                    "next_run_at": t["next_run_at"] if t and t["enabled"] else None, "last_run": last})
    return out


def set_task(conn, owner_id: str, kind: str, interval_hours: int, enabled: bool) -> dict:
    if kind not in KINDS:
        raise not_found("Task kind")
    t, now = _task(conn, owner_id, kind), db.now()
    next_run = now if enabled else None
    if t:
        if enabled and t["enabled"] and t["next_run_at"]:
            # keep the schedule unless the new interval would bring the next run forward
            sooner = (_now() + timedelta(hours=interval_hours)).isoformat()
            next_run = min(t["next_run_at"], sooner)
        conn.execute("UPDATE scheduled_tasks SET interval_hours=?, enabled=?, next_run_at=?, updated_at=? WHERE id=?",
                     (interval_hours, int(enabled), next_run, now, t["id"]))
        tid = t["id"]
    else:
        tid = db.new_id()
        conn.execute("INSERT INTO scheduled_tasks(id,owner_id,kind,interval_hours,enabled,next_run_at,created_at,"
                     "updated_at) VALUES(?,?,?,?,?,?,?,?)",
                     (tid, owner_id, kind, interval_hours, int(enabled), next_run, now, now))
    db.audit(conn, owner_id, "scheduler.task.set", "scheduled_task", tid,
             {"kind": kind, "interval_hours": interval_hours, "enabled": enabled})
    return next(x for x in list_tasks(conn, owner_id) if x["kind"] == kind)


def history(conn, owner_id: str, kind: str, limit: int = 20) -> list[dict]:
    t = _task(conn, owner_id, kind)
    if not t:
        return []
    return db.rows(conn, "SELECT trigger,started_at,finished_at,status,detail FROM task_runs WHERE task_id=? "
                         "ORDER BY started_at DESC, rowid DESC LIMIT ?", (t["id"], limit))


# ---- what the tasks do ---------------------------------------------------------------------

def overdue_forecasts(conn, owner_id: str, at: datetime | None = None) -> list[dict]:
    """Latest-revision forecasts past their deadline with neither an outcome nor a closure."""
    at = at or _now()
    rows = db.rows(conn, """
        SELECT f.id, f.question, f.deadline, f.persona_id FROM forecasts f
        WHERE f.owner_id=?
          AND NOT EXISTS(SELECT 1 FROM outcomes o WHERE o.forecast_id=f.id)
          AND NOT EXISTS(SELECT 1 FROM forecast_voids v WHERE v.forecast_id=f.id)
          AND NOT EXISTS(SELECT 1 FROM forecasts r WHERE r.prior_forecast_id=f.id)""", (owner_id,))
    return [r for r in rows if datetime.fromisoformat(r["deadline"]) <= at]


def _run_outcome_reminders(conn, owner_id: str, settings: Settings) -> str:
    made, held = 0, 0
    for f in overdue_forecasts(conn, owner_id):
        # A forecast about a persona gets a reminder only while that persona has an active 'reminders' consent.
        if f["persona_id"] and not db.one(conn, "SELECT 1 AS x FROM consents WHERE persona_id=? AND purpose='reminders' "
                                                 "AND revoked_at IS NULL", (f["persona_id"],)):
            held += 1
            continue
        if not db.one(conn, "SELECT 1 AS x FROM reminders WHERE forecast_id=?", (f["id"],)):
            conn.execute("INSERT INTO reminders(id,owner_id,forecast_id,created_at) VALUES(?,?,?,?)",
                         (db.new_id(), owner_id, f["id"], db.now()))
            made += 1
    return f"{made} new reminder(s)" + (f"; {held} held back (persona without a 'reminders' consent)" if held else "")


def _run_backup(conn, owner_id: str, settings: Settings) -> str:
    conn.commit()                       # the backup reads the file; make this connection's work visible
    manifest = backup.create(settings)
    return "backup folder " + str(manifest.get("path", "")).replace("\\", "/").rsplit("/", 1)[-1]


HANDLERS = {"outcome_reminders": _run_outcome_reminders, "backup": _run_backup}


def run_task(conn, owner_id: str, settings: Settings, kind: str, trigger: str = "manual") -> dict:
    """Run one task now and record the run. A failing task is recorded, never raised."""
    t = _task(conn, owner_id, kind)
    if not t:
        raise invalid("Configure this task before running it", "kind", "task_not_configured")
    started = db.now()
    try:
        status, detail = "succeeded", HANDLERS[kind](conn, owner_id, settings)
    except Exception as exc:            # recorded as a failed run; the scheduler must keep going
        status, detail = "failed", type(exc).__name__ + ": " + str(exc)[:300]
    conn.execute("INSERT INTO task_runs(id,task_id,trigger,started_at,finished_at,status,detail) VALUES(?,?,?,?,?,?,?)",
                 (db.new_id(), t["id"], trigger, started, db.now(), status, detail))
    if trigger == "schedule":
        conn.execute("UPDATE scheduled_tasks SET next_run_at=? WHERE id=?",
                     ((_now() + timedelta(hours=t["interval_hours"])).isoformat(), t["id"]))
    return {"kind": kind, "trigger": trigger, "status": status, "detail": detail}


def run_due(settings: Settings, at: datetime | None = None) -> list[dict]:
    """Run every enabled task whose time has come. Returns what ran."""
    at = at or _now()
    conn = db.connect(settings.db_path)
    try:
        owner_id = db.local_owner_id(conn)
        due = [t["kind"] for t in db.rows(conn, "SELECT kind,next_run_at FROM scheduled_tasks WHERE owner_id=? "
                                                "AND enabled=1 AND next_run_at IS NOT NULL", (owner_id,))
               if datetime.fromisoformat(t["next_run_at"]) <= at]
        out = []
        for kind in due:
            out.append(run_task(conn, owner_id, settings, kind, "schedule"))
            conn.commit()
        return out
    finally:
        conn.close()


# ---- reminders -----------------------------------------------------------------------------

def reminders(conn, owner_id: str, include_closed: bool = False) -> list[dict]:
    rows = db.rows(conn, """
        SELECT r.id, r.forecast_id, r.created_at, r.dismissed_at, f.question, f.deadline, f.persona_id,
               EXISTS(SELECT 1 FROM outcomes o WHERE o.forecast_id=f.id) AS has_outcome,
               EXISTS(SELECT 1 FROM forecast_voids v WHERE v.forecast_id=f.id) AS is_void,
               EXISTS(SELECT 1 FROM forecasts x WHERE x.prior_forecast_id=f.id) AS revised
        FROM reminders r JOIN forecasts f ON f.id=r.forecast_id
        WHERE r.owner_id=? ORDER BY f.deadline""", (owner_id,))
    out = []
    for r in rows:
        state = ("dismissed" if r["dismissed_at"] else
                 "resolved" if r["has_outcome"] or r["is_void"] or r["revised"] else "open")
        if state == "open" or include_closed:
            out.append({"id": r["id"], "forecast_id": r["forecast_id"], "question": r["question"],
                        "deadline": r["deadline"], "persona_id": r["persona_id"], "created_at": r["created_at"],
                        "state": state,
                        "what_to_do": "Record the outcome, or close the forecast as unverifiable or invalid"})
    return out


def dismiss(conn, owner_id: str, reminder_id: str) -> dict:
    r = db.one(conn, "SELECT id, dismissed_at FROM reminders WHERE id=? AND owner_id=?", (reminder_id, owner_id))
    if not r:
        raise not_found("Reminder")
    if not r["dismissed_at"]:
        conn.execute("UPDATE reminders SET dismissed_at=? WHERE id=?", (db.now(), reminder_id))
        db.audit(conn, owner_id, "reminder.dismiss", "reminder", reminder_id)
    return {"id": reminder_id, "state": "dismissed",
            "note": "The forecast itself is unchanged and still counts as unresolved."}


class Scheduler(threading.Thread):
    """One background thread that runs due tasks. Started only when ENABLE_SCHEDULER is on."""

    def __init__(self, settings: Settings, poll_seconds: float = 60.0) -> None:
        super().__init__(name="trikal-scheduler", daemon=True)
        self.settings, self.poll_seconds = settings, poll_seconds
        self.stop_event = threading.Event()

    def run(self) -> None:
        while not self.stop_event.is_set():
            try:
                run_due(self.settings)
            except Exception:  # the thread must not die; each task records its own failure
                pass
            self.stop_event.wait(self.poll_seconds)

    def stop(self) -> None:
        self.stop_event.set()
