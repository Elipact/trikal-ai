"""Prediction registry (foundation): manually preregistered forecasts and outcomes.

There is no trained or validated forecasting model in this system. A
probability here is a manual EXPERIMENTAL estimate typed in by the user.
Forecast rows are immutable: a change is a new revision row linked to the one
it replaces, and the original stays stored and scoreable.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone

from core import db
from core.errors import conflict, invalid, not_found

from . import persona

CATEGORIES = ("traditional", "experimental", "scenario")
VOID_STATES = {
    "invalid": "the question or its criteria turned out to be defective, so it cannot be scored",
    "unverifiable": "the deadline passed and it cannot be established whether the event happened",
    "cancelled": "withdrawn by the owner before the deadline; it stays on record and is counted",
}


def registration_context(conn: sqlite3.Connection, owner_id: str) -> dict:
    """A frozen description of what the system contained when a forecast was registered, so the
    forecast can later be read against the knowledge and code that existed at that moment."""
    from . import embedding, ontology  # local imports keep this module light
    versions = [r[0] for r in conn.execute(
        "SELECT v.id FROM source_versions v JOIN sources s ON s.id=v.source_id WHERE s.owner_id=? ORDER BY v.id",
        (owner_id,))]
    rules = [f"{r[0]}:{r[1]}" for r in conn.execute(
        "SELECT r.rule_key, v.version_no FROM rule_versions v JOIN rules r ON r.id=v.rule_id "
        "WHERE r.owner_id=? AND v.status='reviewed' ORDER BY r.rule_key", (owner_id,))]
    return {
        "schema_version": db.schema_version(conn), "ontology_version": ontology.VERSION,
        "retrieval_model": embedding.DEFAULT.name,
        "source_versions": len(versions),
        "knowledge_snapshot_sha256": hashlib.sha256("|".join(versions).encode()).hexdigest(),
        "reviewed_rules": rules,
        "forecast_model": "none (manual entry)",
    }


def _parse_ts(value: str, field: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise invalid(f"{field} must be an ISO-8601 timestamp", field) from exc
    if dt.tzinfo is None:
        raise invalid(f"{field} must include a UTC offset, e.g. 2028-01-01T00:00:00+05:30", field)
    return dt.astimezone(timezone.utc)


def _validate(category: str, probability: float | None, baseline: float | None,
              deadline: str, window_start: str | None) -> tuple[str, str | None]:
    if category == "empirical":
        raise invalid("No validated empirical model exists; register manual estimates as 'experimental'",
                      "category", "empirical_model_unavailable")
    if category not in CATEGORIES:
        raise invalid(f"category must be one of {CATEGORIES}", "category")
    if probability is not None and category != "experimental":
        raise invalid("Traditional readings and conditional scenarios cannot carry a probability",
                      "probability", "probability_not_allowed")
    for name, p in (("probability", probability), ("baseline", baseline)):
        if p is not None and not 0 <= p <= 1:
            raise invalid(f"{name} must be between 0 and 1", name)
    end = _parse_ts(deadline, "deadline")
    if end <= datetime.now(timezone.utc):
        raise invalid("deadline must be in the future", "deadline")
    start = None
    if window_start:
        s = _parse_ts(window_start, "window_start")
        if s >= end:
            raise invalid("window_start must be before deadline", "window_start")
        start = s.isoformat()
    return end.isoformat(), start


def _insert(conn, owner_id, persona_id, prior_id, question, criteria, window_start, deadline,
            category, probability, baseline, basis) -> dict:
    end, start = _validate(category, probability, baseline, deadline, window_start)
    version = persona.latest_version(conn, owner_id, persona_id)
    from . import twin  # local import: twin reads forecasts
    twin.require_adult_for_forecast(conn, owner_id, persona_id)
    fid = db.new_id()
    conn.execute(
        "INSERT INTO forecasts(id,owner_id,persona_id,persona_version_id,prior_forecast_id,question,"
        "criteria,window_start,deadline,category,probability,baseline,basis,created_at,registration_context) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (fid, owner_id, persona_id, version["id"], prior_id, question.strip(), criteria.strip(),
         start, end, category, probability, baseline, basis.strip(), db.now(),
         json.dumps(registration_context(conn, owner_id), sort_keys=True)))
    return {"id": fid, "persona_version_no": version["version_no"],
            "status": "registered; manual entry, not produced or validated by a model"}


def register(conn: sqlite3.Connection, owner_id: str, persona_id: str, **fields) -> dict:
    out = _insert(conn, owner_id, persona_id, None, **fields)
    db.audit(conn, owner_id, "forecast.register", "forecast", out["id"])
    return out


def _owned(conn: sqlite3.Connection, owner_id: str, forecast_id: str) -> dict:
    f = db.one(conn, "SELECT * FROM forecasts WHERE id=? AND owner_id=?", (forecast_id, owner_id))
    if not f:
        raise not_found("Forecast")
    return f


def _require_open_latest(conn: sqlite3.Connection, f: dict) -> None:
    if db.one(conn, "SELECT 1 AS x FROM forecasts WHERE prior_forecast_id=?", (f["id"],)):
        raise conflict("This forecast has been superseded by a revision; use the latest revision",
                       "superseded")
    if db.one(conn, "SELECT 1 AS x FROM outcomes WHERE forecast_id=?", (f["id"],)):
        raise conflict("This forecast is already resolved", "already_resolved")
    void = db.one(conn, "SELECT state FROM forecast_voids WHERE forecast_id=?", (f["id"],))
    if void:
        raise conflict(f"This forecast was closed as {void['state']}", "already_closed")


def revise(conn: sqlite3.Connection, owner_id: str, forecast_id: str, **fields) -> dict:
    prior = _owned(conn, owner_id, forecast_id)
    _require_open_latest(conn, prior)
    out = _insert(conn, owner_id, prior["persona_id"], forecast_id, **fields)
    db.audit(conn, owner_id, "forecast.revise", "forecast", out["id"], {"prior": forecast_id})
    return {**out, "prior_forecast_id": forecast_id}


def resolve(conn: sqlite3.Connection, owner_id: str, forecast_id: str, occurred: bool,
            evidence: str, actual_date: str | None) -> dict:
    f = _owned(conn, owner_id, forecast_id)
    _require_open_latest(conn, f)
    if not occurred and datetime.fromisoformat(f["deadline"]) > datetime.now(timezone.utc):
        raise invalid("A negative outcome cannot be recorded before the deadline", "occurred",
                      "before_deadline")
    conn.execute("INSERT INTO outcomes(forecast_id,occurred,evidence,verification_class,actual_date,"
                 "created_at) VALUES(?,?,?,?,?,?)",
                 (forecast_id, int(occurred), evidence.strip(), "user-reported", actual_date, db.now()))
    db.audit(conn, owner_id, "outcome.record", "forecast", forecast_id, {"occurred": bool(occurred)})
    return {"forecast_id": forecast_id,
            "status": "user-reported outcome recorded; not independently verified"}


def void(conn: sqlite3.Connection, owner_id: str, forecast_id: str, state: str, reason: str) -> dict:
    """Close a forecast without a yes/no outcome. It stays on record and is counted, not scored."""
    f = _owned(conn, owner_id, forecast_id)
    if state not in VOID_STATES:
        raise invalid(f"state must be one of {tuple(VOID_STATES)}", "state")
    if not reason.strip():
        raise invalid("A reason is required", "reason")
    _require_open_latest(conn, f)
    past_deadline = datetime.fromisoformat(f["deadline"]) <= datetime.now(timezone.utc)
    if state == "cancelled" and past_deadline:
        raise invalid("A forecast can only be cancelled before its deadline; after it, record the outcome "
                      "or close it as unverifiable", "state", "after_deadline")
    if state == "unverifiable" and not past_deadline:
        raise invalid("A forecast can only be called unverifiable after its deadline", "state",
                      "before_deadline")
    conn.execute("INSERT INTO forecast_voids(forecast_id,state,reason,created_at) VALUES(?,?,?,?)",
                 (forecast_id, state, reason.strip()[:1000], db.now()))
    db.audit(conn, owner_id, "forecast.void", "forecast", forecast_id, {"state": state})
    return {"forecast_id": forecast_id, "status": state}


def review_outcome(conn: sqlite3.Connection, owner_id: str, forecast_id: str, verdict: str, basis: str,
                   adjudicator: str, evidence_source_id: str | None = None) -> dict:
    """Record that someone checked a recorded outcome against evidence and confirms or disputes it.

    The outcome itself is never edited. The system cannot check who the adjudicator is or whether
    they are independent of the person who made the forecast; it records what it is told.
    """
    _owned(conn, owner_id, forecast_id)
    if not db.one(conn, "SELECT 1 AS x FROM outcomes WHERE forecast_id=?", (forecast_id,)):
        raise conflict("There is no recorded outcome to review", "no_outcome")
    if verdict not in ("confirms", "disputes"):
        raise invalid("verdict must be confirms or disputes", "verdict")
    if not basis.strip():
        raise invalid("basis is required: what record or evidence was checked", "basis")
    if not adjudicator.strip():
        raise invalid("adjudicator is required: who checked it", "adjudicator")
    if evidence_source_id and not db.one(conn, "SELECT 1 AS x FROM sources WHERE id=? AND owner_id=?",
                                         (evidence_source_id, owner_id)):
        raise not_found("Source")
    rid = db.new_id()
    conn.execute("INSERT INTO outcome_reviews(id,forecast_id,verdict,basis,adjudicator,evidence_source_id,"
                 "created_at) VALUES(?,?,?,?,?,?,?)",
                 (rid, forecast_id, verdict, basis.strip()[:2000], adjudicator.strip()[:200],
                  evidence_source_id, db.now()))
    db.audit(conn, owner_id, "outcome.review", "forecast", forecast_id, {"verdict": verdict})
    return {"id": rid, "forecast_id": forecast_id, "verdict": verdict,
            "verification": _verification(conn, forecast_id)}


def _verification(conn: sqlite3.Connection, forecast_id: str) -> str:
    verdicts = [r[0] for r in conn.execute("SELECT verdict FROM outcome_reviews WHERE forecast_id=?",
                                           (forecast_id,))]
    if "disputes" in verdicts:
        return "disputed"
    return "confirmed-by-review" if verdicts else "user-reported"


def list_all(conn: sqlite3.Connection, owner_id: str) -> list[dict]:
    out = db.rows(conn, """
        SELECT f.*, p.alias AS persona_alias, v.version_no AS persona_version_no,
               o.occurred, o.evidence, o.verification_class, o.actual_date, o.created_at AS resolved_at,
               x.state AS void_state, x.reason AS void_reason, x.created_at AS voided_at,
               (SELECT n.id FROM forecasts n WHERE n.prior_forecast_id=f.id) AS superseded_by
        FROM forecasts f JOIN personas p ON p.id=f.persona_id
        JOIN persona_versions v ON v.id=f.persona_version_id
        LEFT JOIN outcomes o ON o.forecast_id=f.id
        LEFT JOIN forecast_voids x ON x.forecast_id=f.id
        WHERE f.owner_id=? ORDER BY f.created_at DESC""", (owner_id,))
    reviews: dict[str, list[dict]] = {}
    for r in db.rows(conn, """
            SELECT r.forecast_id, r.id, r.verdict, r.basis, r.adjudicator, r.evidence_source_id, r.created_at
            FROM outcome_reviews r JOIN forecasts f ON f.id=r.forecast_id
            WHERE f.owner_id=? ORDER BY r.created_at""", (owner_id,)):
        reviews.setdefault(r.pop("forecast_id"), []).append(r)
    now = datetime.now(timezone.utc)
    for f in out:
        f.pop("owner_id")
        f["registration_context"] = json.loads(f["registration_context"]) if f["registration_context"] else None
        f["reviews"] = reviews.get(f["id"], [])
        verdicts = [r["verdict"] for r in f["reviews"]]
        f["verification"] = None if f["occurred"] is None else (
            "disputed" if "disputes" in verdicts else "confirmed-by-review" if verdicts else "user-reported")
        if f["superseded_by"]:
            f["status"] = "superseded"
        elif f["void_state"]:
            f["status"] = f["void_state"]
        elif f["occurred"] is not None:
            f["status"] = "occurred" if f["occurred"] else "did-not-occur"
        elif datetime.fromisoformat(f["deadline"]) > now:
            f["status"] = "active"
        else:
            f["status"] = "unresolved"  # deadline passed, no outcome recorded
    return out


def export_csv(conn: sqlite3.Connection, owner_id: str) -> str:
    """The whole registry as CSV, one row per forecast row (including superseded revisions)."""
    import csv
    import io
    cols = ["id", "prior_forecast_id", "persona_alias", "persona_version_no", "category", "question",
            "criteria", "window_start", "deadline", "probability", "baseline", "basis", "created_at",
            "status", "occurred", "actual_date", "verification", "void_reason", "resolved_at"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for f in reversed(list_all(conn, owner_id)):
        w.writerow(["" if f[c] is None else f[c] for c in cols])
    return buf.getvalue()
