"""Human digital twin: what a person has told the system about their life, kept in time.

Three kinds of record, kept apart on purpose:
  life events  - things that happened, with how precisely the date is known and how well
                 the event is evidenced (self-reported / verified / disputed / unknown);
  facts        - attributes that hold over a period (profession, city, ...);
  goals        - what the person wants. Goals are intentions, never facts.
Forecasts and their outcomes live in the prediction registry and are never copied
here: a prediction, an inference or a resolved forecast does not become biography.

Every record carries the dates it is about and `recorded_at` (when the system
was told). A correction adds a new record and marks the old one superseded, so
"what did we know on that day" can be answered exactly. That is what lets a
forecast be checked against the information available when it was made.

A twin is a record of stated facts. It is not a model of a mind or of fate.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone

from core import db
from core.errors import ApiError, conflict, invalid, not_found

from . import persona

DOMAINS = ("birth-family", "education", "career", "business", "finance", "relationships", "family",
           "travel-relocation", "property", "wellness-habits", "personal-growth", "other")
PRECISIONS = ("day", "month", "year", "range", "approximate", "unknown")
EVIDENCE = ("self-reported", "verified", "disputed", "unknown")
GOAL_STATUS = ("active", "paused", "achieved", "dropped")
AGE_BANDS = ((0, 7), (8, 14), (15, 21), (22, 30), (31, 40), (41, 55), (56, 70), (71, 200))
ADULT_AGE = 18

TABLES = {"events": "life_events", "goals": "goals", "facts": "persona_facts"}


# ---- validation -----------------------------------------------------------

def _full_date(value: str, field: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except (ValueError, TypeError) as exc:
        raise invalid(f"{field} must be a date like 2015-06-30", field) from exc


def _partial_date(value: str | None, precision: str, field: str) -> str | None:
    """Store only as much of a date as is actually known: YYYY, YYYY-MM or YYYY-MM-DD."""
    if precision == "unknown":
        if value:
            raise invalid("A date cannot be given when its precision is 'unknown'", field)
        return None
    if not value:
        raise invalid(f"{field} is required unless date_precision is 'unknown'", field)
    shapes = {"day": (10,), "month": (7,), "year": (4,), "range": (10,), "approximate": (4, 7)}[precision]
    if len(value) not in shapes:
        want = {4: "YYYY", 7: "YYYY-MM", 10: "YYYY-MM-DD"}
        raise invalid(f"With precision '{precision}' {field} must look like "
                      f"{' or '.join(want[n] for n in shapes)}", field)
    try:
        date.fromisoformat(value + "-01-01"[len(value) - 4:] if len(value) < 10 else value)
    except ValueError as exc:
        raise invalid(f"{field} is not a real date", field) from exc
    return value


def _sort_key(d: str | None) -> str:
    return (d + "-01-01"[len(d) - 4:]) if d and len(d) < 10 else (d or "9999-12-31")


def _evidence(state: str, note: str | None) -> tuple[str, str | None]:
    if state not in EVIDENCE:
        raise invalid(f"evidence_state must be one of {EVIDENCE}", "evidence_state")
    note = (note or "").strip() or None
    if state == "verified" and not note:
        raise invalid("A verified record needs evidence_note: what document or record confirms it",
                      "evidence_note", "evidence_note_required")
    return state, note


def _domain(value: str) -> str:
    if value not in DOMAINS:
        raise invalid(f"domain must be one of {DOMAINS}", "domain")
    return value


def _instant(value: str | None, field: str) -> str | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise invalid(f"{field} must be an ISO-8601 timestamp", field) from exc
    if dt.tzinfo is None:
        raise invalid(f"{field} must include a UTC offset", field)
    return dt.astimezone(timezone.utc).isoformat()


def _clean(kind: str, f: dict) -> dict:
    """Validate one record's fields and return the columns to store."""
    if kind == "events":
        precision = f.get("date_precision", "day")
        if precision not in PRECISIONS:
            raise invalid(f"date_precision must be one of {PRECISIONS}", "date_precision")
        start = _partial_date(f.get("date_start"), precision, "date_start")
        end = None
        if precision == "range":
            end = _full_date(f.get("date_end"), "date_end")
            if end < start:
                raise invalid("date_end must not be before date_start", "date_end")
        elif f.get("date_end"):
            raise invalid("date_end is only used with date_precision 'range'", "date_end")
        state, note = _evidence(f.get("evidence_state", "self-reported"), f.get("evidence_note"))
        return {"title": f["title"].strip(), "domain": _domain(f["domain"]),
                "description": (f.get("description") or "").strip() or None, "date_start": start,
                "date_end": end, "date_precision": precision, "evidence_state": state, "evidence_note": note}
    if kind == "goals":
        status = f.get("status", "active")
        if status not in GOAL_STATUS:
            raise invalid(f"status must be one of {GOAL_STATUS}", "status")
        target = _full_date(f["target_date"], "target_date") if f.get("target_date") else None
        return {"title": f["title"].strip(), "domain": _domain(f["domain"]),
                "description": (f.get("description") or "").strip() or None, "target_date": target,
                "status": status}
    start = _full_date(f["valid_from"], "valid_from") if f.get("valid_from") else None
    end = _full_date(f["valid_to"], "valid_to") if f.get("valid_to") else None
    if start and end and start > end:
        raise invalid("valid_from must not be after valid_to", "valid_from")
    state, note = _evidence(f.get("evidence_state", "self-reported"), f.get("evidence_note"))
    return {"key": f["key"].strip().lower(), "value": f["value"].strip(), "valid_from": start,
            "valid_to": end, "evidence_state": state, "evidence_note": note}


# ---- records --------------------------------------------------------------

def _persona(conn: sqlite3.Connection, owner_id: str, persona_id: str) -> dict:
    p = db.one(conn, "SELECT * FROM personas WHERE id=? AND owner_id=?", (persona_id, owner_id))
    if not p:
        raise not_found("Persona")
    return p


def _row(conn: sqlite3.Connection, owner_id: str, persona_id: str, kind: str, record_id: str) -> dict:
    _persona(conn, owner_id, persona_id)
    r = db.one(conn, f"SELECT * FROM {TABLES[kind]} WHERE id=? AND persona_id=?", (record_id, persona_id))
    if not r:
        raise not_found({"events": "Life event", "goals": "Goal", "facts": "Fact"}[kind])
    return r


def _label(kind: str, r: dict) -> dict:
    """Attach the evidence category shown to users, so a record is never presented bare."""
    r["current"] = r["superseded_at"] is None
    if kind == "goals":
        r["category"] = "GOAL (an intention, not a fact)"
    elif r["evidence_state"] == "verified":
        r["category"] = "VERIFIED EVENT"
    elif r["evidence_state"] == "self-reported":
        r["category"] = "SELF-REPORTED FACT"
    else:
        r["category"] = f"SELF-REPORTED FACT ({r['evidence_state']})"
    return r


def _insert(conn: sqlite3.Connection, persona_id: str, kind: str, cols: dict) -> str:
    rid = db.new_id()
    cols = {"id": rid, "persona_id": persona_id, **cols, "recorded_at": db.now()}
    conn.execute(f"INSERT INTO {TABLES[kind]}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                 tuple(cols.values()))
    return rid


def add(conn: sqlite3.Connection, owner_id: str, persona_id: str, kind: str, fields: dict) -> dict:
    _persona(conn, owner_id, persona_id)
    rid = _insert(conn, persona_id, kind, _clean(kind, fields))
    db.audit(conn, owner_id, f"twin.{kind}.add", "persona", persona_id)
    return _label(kind, _row(conn, owner_id, persona_id, kind, rid))


def correct(conn: sqlite3.Connection, owner_id: str, persona_id: str, kind: str, record_id: str,
            fields: dict) -> dict:
    """Replace a record with a corrected one. The old record stays, marked superseded."""
    old = _row(conn, owner_id, persona_id, kind, record_id)
    if old["superseded_at"]:
        raise conflict("This record is already history; correct the current one", "superseded")
    new_id = _insert(conn, persona_id, kind, _clean(kind, fields))
    new = _row(conn, owner_id, persona_id, kind, new_id)
    conn.execute(f"UPDATE {TABLES[kind]} SET superseded_at=?, superseded_by=? WHERE id=?",
                 (new["recorded_at"], new_id, record_id))
    db.audit(conn, owner_id, f"twin.{kind}.correct", "persona", persona_id)
    return {**_label(kind, new), "supersedes": record_id}


def retract(conn: sqlite3.Connection, owner_id: str, persona_id: str, kind: str, record_id: str,
            reason: str) -> dict:
    """Withdraw a record from the current view without replacing it; it remains in history."""
    old = _row(conn, owner_id, persona_id, kind, record_id)
    if old["superseded_at"]:
        raise conflict("This record is already history", "superseded")
    if not reason.strip():
        raise invalid("A reason is required to retract a record", "reason")
    conn.execute(f"UPDATE {TABLES[kind]} SET superseded_at=?, retraction_reason=? WHERE id=?",
                 (db.now(), reason.strip()[:500], record_id))
    db.audit(conn, owner_id, f"twin.{kind}.retract", "persona", persona_id)
    return _label(kind, _row(conn, owner_id, persona_id, kind, record_id))


def delete(conn: sqlite3.Connection, owner_id: str, persona_id: str, kind: str, record_id: str) -> dict:
    """Erase one record entirely (including from history). For privacy, not for corrections."""
    _row(conn, owner_id, persona_id, kind, record_id)
    conn.execute(f"DELETE FROM {TABLES[kind]} WHERE id=?", (record_id,))
    db.audit(conn, owner_id, f"twin.{kind}.delete", "persona", persona_id)
    return {"deleted": record_id}


def _select(conn: sqlite3.Connection, persona_id: str, kind: str, known_at: str | None,
            include_history: bool) -> list[dict]:
    sql, args = f"SELECT * FROM {TABLES[kind]} WHERE persona_id=?", [persona_id]
    if known_at:
        sql += " AND recorded_at<=? AND (superseded_at IS NULL OR superseded_at>?)"
        args += [known_at, known_at]
    elif not include_history:
        sql += " AND superseded_at IS NULL"
    rows = db.rows(conn, sql, tuple(args))
    order = {"events": lambda r: (_sort_key(r["date_start"]), r["recorded_at"]),
             "goals": lambda r: (r["target_date"] or "9999-12-31", r["recorded_at"]),
             "facts": lambda r: (r["key"], r["valid_from"] or "0000-01-01", r["recorded_at"])}[kind]
    for r in rows:
        _label(kind, r)
    return sorted(rows, key=order)


def list_records(conn: sqlite3.Connection, owner_id: str, persona_id: str, kind: str,
                 include_history: bool = False) -> list[dict]:
    _persona(conn, owner_id, persona_id)
    return _select(conn, persona_id, kind, None, include_history)


# ---- derived views --------------------------------------------------------

def birth_date(snapshot: dict | None) -> date | None:
    birth = (snapshot or {}).get("birth") or {}
    try:
        return date.fromisoformat(birth["birth_date"])
    except (KeyError, ValueError, TypeError):
        return None


def age_on(born: date, on: date) -> int:
    return on.year - born.year - ((on.month, on.day) < (born.month, born.day))


def is_minor(conn: sqlite3.Connection, owner_id: str, persona_id: str, today: date | None = None) -> bool | None:
    """True/False when the latest snapshot has a birth date, None when the age is unknown."""
    born = birth_date(persona.latest_version(conn, owner_id, persona_id)["data"])
    return None if born is None else age_on(born, today or date.today()) < ADULT_AGE


def as_of(conn: sqlite3.Connection, owner_id: str, persona_id: str, recorded: str | None = None,
          valid: str | None = None) -> dict:
    """The twin as the system knew it at `recorded`, describing the person as of `valid`.

    recorded: an instant; only snapshots and records stored by then (and not yet superseded
              then) are used. Defaults to now.
    valid:    a date; facts must cover it, events must have started by it. Defaults to no filter.
    """
    p = _persona(conn, owner_id, persona_id)
    known_at = _instant(recorded, "recorded") or db.now()
    on = _full_date(valid, "valid") if valid else None
    version = db.one(conn, "SELECT id, version_no, data, created_at FROM persona_versions "
                           "WHERE persona_id=? AND created_at<=? ORDER BY version_no DESC LIMIT 1",
                     (persona_id, known_at))
    events = _select(conn, persona_id, "events", known_at, False)
    facts = _select(conn, persona_id, "facts", known_at, False)
    if on:
        events = [e for e in events if e["date_start"] is None or _sort_key(e["date_start"]) <= on]
        facts = [f for f in facts if (f["valid_from"] or "0000-01-01") <= on <= (f["valid_to"] or "9999-12-31")]
    return {
        "persona_id": p["id"], "as_of": {"recorded": known_at, "valid": on},
        "existed": version is not None,
        "profile_version": None if not version else {
            "version_no": version["version_no"], "created_at": version["created_at"],
            "data": json.loads(version["data"])},
        "events": events, "facts": facts,
        "goals": _select(conn, persona_id, "goals", known_at, False),
        "undated_events_included": sum(e["date_start"] is None for e in events),
        "note": "Only information recorded by the 'recorded' instant is included; later corrections "
                "and anything learned afterwards are left out.",
    }


def forecast_snapshot(conn: sqlite3.Connection, owner_id: str, forecast_id: str) -> dict:
    """The twin exactly as it stood when a forecast was registered."""
    f = db.one(conn, "SELECT id, persona_id, created_at, question FROM forecasts WHERE id=? AND owner_id=?",
               (forecast_id, owner_id))
    if not f:
        raise not_found("Forecast")
    snap = as_of(conn, owner_id, f["persona_id"], recorded=f["created_at"])
    return {"forecast_id": f["id"], "question": f["question"], "registered_at": f["created_at"], **snap}


def timeline(conn: sqlite3.Connection, owner_id: str, persona_id: str) -> dict:
    """Chronological view. Recorded events and facts, intentions, and predictions are returned in
    separate lists so that nothing predicted can be read as something that happened."""
    _persona(conn, owner_id, persona_id)
    snapshot = persona.latest_version(conn, owner_id, persona_id)["data"]
    born = birth_date(snapshot)
    events = _select(conn, persona_id, "events", None, False)
    for e in events:
        e["age"] = None
        if born and e["date_start"]:
            e["age"] = age_on(born, date.fromisoformat(_sort_key(e["date_start"])))
    bands = []
    if born:
        current_age = age_on(born, date.today())
        for lo, hi in AGE_BANDS:
            if lo > current_age:
                break
            label = f"{lo}-{hi}" if hi < 200 else f"{lo}+"
            bands.append({"ages": label, "events": [e["id"] for e in events
                                                    if e["age"] is not None and lo <= e["age"] <= hi]})
    forecasts = db.rows(conn, """
        SELECT f.id, f.question, f.category, f.created_at, f.deadline, o.occurred, o.verification_class,
               EXISTS(SELECT 1 FROM forecasts n WHERE n.prior_forecast_id=f.id) AS superseded
        FROM forecasts f LEFT JOIN outcomes o ON o.forecast_id=f.id
        WHERE f.persona_id=? AND f.owner_id=? ORDER BY f.created_at""", (persona_id, owner_id))
    return {
        "birth_date": born.isoformat() if born else None,
        "events": events,
        "undated_events": [e["id"] for e in events if e["date_start"] is None],
        "facts": _select(conn, persona_id, "facts", None, False),
        "goals": _select(conn, persona_id, "goals", None, False),
        "age_bands": bands,
        "age_band_note": "Age bands only group what has been recorded. They are not predicted "
                         "milestones and say nothing about the length of a life.",
        "predictions": [{**f, "superseded": bool(f["superseded"]),
                         "category": "FORECAST (registered prediction, not a life event)"} for f in forecasts],
        "unknown_note": "Periods with no recorded events are simply unrecorded; nothing is inferred to fill them.",
    }


def completeness(conn: sqlite3.Connection, owner_id: str, persona_id: str) -> dict:
    """What is missing from this twin and what each gap makes impossible. No scores."""
    _persona(conn, owner_id, persona_id)
    snapshot = persona.latest_version(conn, owner_id, persona_id)["data"]
    birth = snapshot.get("birth")
    events = _select(conn, persona_id, "events", None, False)
    goals = _select(conn, persona_id, "goals", None, False)
    consents = {c["purpose"] for c in db.rows(
        conn, "SELECT purpose FROM consents WHERE persona_id=? AND revoked_at IS NULL", (persona_id,))}
    items = []

    def item(name: str, present: bool, effect: str, detail: str | None = None) -> None:
        items.append({"item": name, "present": present, "effect_if_missing": effect, "detail": detail})

    item("birth date, time and place", bool(birth),
         "No chart, Panchang, Dasha or transit can be calculated for this persona.")
    if birth:
        minutes = birth.get("birth_time_uncertainty_minutes") or 0
        detail = None
        if minutes:
            from . import charts  # local import: charts imports persona
            from datetime import time as clock
            k = charts.calculate({**birth, "birth_date": date.fromisoformat(birth["birth_date"]),
                                  "birth_time": clock.fromisoformat(birth["birth_time"])})
            s = k["birth_time_sensitivity"]
            unstable = [n for n, key in (("Lagna sign", "lagna_rashi_stable"), ("Navamsa Lagna", "navamsa_lagna_stable"),
                                         ("Moon nakshatra", "moon_nakshatra_stable"), ("Moon pada", "moon_pada_stable"))
                        if not s[key]]
            detail = (f"Stated uncertainty ±{minutes:g} min. Changes within that range: "
                      + (", ".join(unstable) if unstable else "none of the checked features"))
        item("exact birth time", not minutes,
             "Features that depend on the Lagna (houses, most divisional charts) may differ across the "
             "stated uncertainty and should not be relied on.", detail)
    dated = [e for e in events if e["date_precision"] in ("day", "month")]
    item("dated life events", bool(dated),
         "There is nothing to compare any timing system against, and no retrospective check is possible.",
         f"{len(events)} event(s) recorded, {len(dated)} dated to the month or day")
    item("verified events", any(e["evidence_state"] == "verified" for e in events),
         "Every event rests on self-report only; outcome checks cannot be called independently verified.")
    item("goals", bool(goals), "Scenario planning has no target to plan toward.")
    for purpose, effect in (("external_providers", "No profile data may be sent to an AI provider."),
                            ("research_participation", "This persona cannot be included in any research dataset."),
                            ("reminders", "No outcome reminders may be scheduled for this persona.")):
        item(f"consent: {purpose}", purpose in consents, effect)
    return {"items": items, "missing": [i["item"] for i in items if not i["present"]],
            "note": "This lists gaps and their consequences. It is not a quality or reliability score."}


def export(conn: sqlite3.Connection, persona_id: str) -> dict:
    return {kind: _select(conn, persona_id, kind, None, True) for kind in TABLES}


def require_adult_for_forecast(conn: sqlite3.Connection, owner_id: str, persona_id: str) -> None:
    if is_minor(conn, owner_id, persona_id):
        raise ApiError(422, "minor_persona",
                       "This persona's birth date is less than 18 years ago. Personal forecasts are not "
                       "registered for minors.", field="persona_id")
