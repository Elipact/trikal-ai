"""Consent-based personas with immutable, numbered snapshots.

A persona snapshot is a complete statement of user-supplied (SELF-REPORTED)
facts at one point in time. Corrections create a new snapshot; old snapshots
are never edited, so forecasts stay linked to the inputs they were made with.
"""
from __future__ import annotations

import json
import sqlite3

from core import db
from core.errors import ApiError, conflict, invalid, not_found

POLICY_VERSION = "local-2026-12"
PURPOSES = ("store_profile", "image_processing", "external_providers",
            "research_participation", "anonymized_dataset", "reminders")
MAX_SNAPSHOT_BYTES = 100_000


def _owned(conn: sqlite3.Connection, owner_id: str, persona_id: str) -> dict:
    p = db.one(conn, "SELECT * FROM personas WHERE id=? AND owner_id=?", (persona_id, owner_id))
    if not p:
        raise not_found("Persona")
    return p


def _snapshot(alias: str, context: dict, birth: dict | None) -> str:
    data = json.dumps({"alias": alias, "context": context, "birth": birth},
                      ensure_ascii=False, sort_keys=True)
    if len(data.encode("utf-8")) > MAX_SNAPSHOT_BYTES:
        raise invalid("Persona snapshot is larger than 100 kB", "context")
    return data


def _add_version(conn: sqlite3.Connection, persona_id: str, data: str) -> dict:
    n = conn.execute("SELECT COALESCE(MAX(version_no),0)+1 FROM persona_versions WHERE persona_id=?",
                     (persona_id,)).fetchone()[0]
    vid = db.new_id()
    conn.execute("INSERT INTO persona_versions(id,persona_id,version_no,data,created_at) VALUES(?,?,?,?,?)",
                 (vid, persona_id, n, data, db.now()))
    return {"version_id": vid, "version_no": n}


def create(conn: sqlite3.Connection, owner_id: str, alias: str, context: dict,
           birth: dict | None, consent_store_profile: bool, profile_of: str = "self",
           third_party_authorized: bool = False, authorization_note: str | None = None) -> dict:
    if not consent_store_profile:
        raise ApiError(400, "consent_required",
                       "Consent to store this profile locally is required", field="consent_store_profile")
    if profile_of not in ("self", "other"):
        raise invalid("profile_of must be 'self' or 'other'", "profile_of")
    note = (authorization_note or "").strip() or None
    if profile_of == "other" and not (third_party_authorized and note):
        raise ApiError(400, "authorization_required",
                       "A profile about another person needs their agreement: confirm it and say briefly "
                       "how it was given", field="third_party_authorized")
    data = _snapshot(alias, context, birth)
    pid, ts = db.new_id(), db.now()
    conn.execute("INSERT INTO personas(id,owner_id,alias,created_at,profile_of,authorization_note) "
                 "VALUES(?,?,?,?,?,?)", (pid, owner_id, alias, ts, profile_of, note if profile_of == "other" else None))
    conn.execute("INSERT INTO consents(id,persona_id,purpose,policy_version,granted_at) VALUES(?,?,?,?,?)",
                 (db.new_id(), pid, "store_profile", POLICY_VERSION, ts))
    v = _add_version(conn, pid, data)
    db.audit(conn, owner_id, "persona.create", "persona", pid)
    return {"id": pid, **v}


def add_version(conn: sqlite3.Connection, owner_id: str, persona_id: str, alias: str,
                context: dict, birth: dict | None) -> dict:
    _owned(conn, owner_id, persona_id)
    v = _add_version(conn, persona_id, _snapshot(alias, context, birth))
    conn.execute("UPDATE personas SET alias=? WHERE id=?", (alias, persona_id))
    db.audit(conn, owner_id, "persona.version", "persona", persona_id, {"version_no": v["version_no"]})
    return {"id": persona_id, **v}


def list_all(conn: sqlite3.Connection, owner_id: str) -> list[dict]:
    return db.rows(conn, """
        SELECT p.id, p.alias, p.created_at,
               (SELECT MAX(version_no) FROM persona_versions v WHERE v.persona_id=p.id) AS latest_version
        FROM personas p WHERE p.owner_id=? ORDER BY p.created_at DESC""", (owner_id,))


def _versions(conn: sqlite3.Connection, persona_id: str) -> list[dict]:
    out = db.rows(conn, "SELECT id AS version_id, version_no, data, created_at FROM persona_versions "
                        "WHERE persona_id=? ORDER BY version_no DESC", (persona_id,))
    for v in out:
        v["data"] = json.loads(v["data"])
    return out


def get(conn: sqlite3.Connection, owner_id: str, persona_id: str) -> dict:
    p = _owned(conn, owner_id, persona_id)
    return {
        "id": p["id"], "alias": p["alias"], "created_at": p["created_at"],
        "profile_of": p["profile_of"], "authorization_note": p["authorization_note"],
        "fact_category": "SELF-REPORTED FACT",
        "versions": _versions(conn, persona_id),
        "consents": db.rows(conn, "SELECT id, purpose, policy_version, granted_at, revoked_at "
                                  "FROM consents WHERE persona_id=? ORDER BY granted_at", (persona_id,)),
    }


def latest_version(conn: sqlite3.Connection, owner_id: str, persona_id: str) -> dict:
    _owned(conn, owner_id, persona_id)
    v = db.one(conn, "SELECT id, version_no, data FROM persona_versions WHERE persona_id=? "
                     "ORDER BY version_no DESC LIMIT 1", (persona_id,))
    v["data"] = json.loads(v["data"])
    return v


def grant_consent(conn: sqlite3.Connection, owner_id: str, persona_id: str, purpose: str) -> dict:
    _owned(conn, owner_id, persona_id)
    if purpose not in PURPOSES:
        raise invalid(f"Unknown consent purpose; use one of {PURPOSES}", "purpose")
    active = db.one(conn, "SELECT id FROM consents WHERE persona_id=? AND purpose=? AND revoked_at IS NULL",
                    (persona_id, purpose))
    if active:
        return {"id": active["id"], "already_granted": True}
    cid = db.new_id()
    conn.execute("INSERT INTO consents(id,persona_id,purpose,policy_version,granted_at) VALUES(?,?,?,?,?)",
                 (cid, persona_id, purpose, POLICY_VERSION, db.now()))
    db.audit(conn, owner_id, "consent.grant", "persona", persona_id, {"purpose": purpose})
    return {"id": cid, "already_granted": False}


def revoke_consent(conn: sqlite3.Connection, owner_id: str, persona_id: str, consent_id: str) -> dict:
    _owned(conn, owner_id, persona_id)
    c = db.one(conn, "SELECT * FROM consents WHERE id=? AND persona_id=?", (consent_id, persona_id))
    if not c:
        raise not_found("Consent")
    if c["purpose"] == "store_profile":
        raise conflict("Storage consent cannot be withdrawn while the profile is stored; "
                       "delete the persona instead", "delete_persona_instead")
    if c["revoked_at"] is None:
        conn.execute("UPDATE consents SET revoked_at=? WHERE id=?", (db.now(), consent_id))
        db.audit(conn, owner_id, "consent.revoke", "persona", persona_id, {"purpose": c["purpose"]})
    return {"id": consent_id, "revoked": True}


def export(conn: sqlite3.Connection, owner_id: str, persona_id: str) -> dict:
    """Everything stored about one persona, for the owner's own download."""
    out = get(conn, owner_id, persona_id)
    out["chart_runs"] = db.rows(conn, "SELECT id, input, settings, calculation_hash, created_at "
                                      "FROM chart_runs WHERE persona_id=? ORDER BY created_at", (persona_id,))
    for r in out["chart_runs"]:
        r["input"], r["settings"] = json.loads(r["input"]), json.loads(r["settings"])
    out["forecasts"] = db.rows(conn, """
        SELECT f.*, o.occurred, o.evidence, o.verification_class, o.actual_date, o.created_at AS resolved_at,
               x.state AS void_state, x.reason AS void_reason
        FROM forecasts f LEFT JOIN outcomes o ON o.forecast_id=f.id
        LEFT JOIN forecast_voids x ON x.forecast_id=f.id
        WHERE f.persona_id=? ORDER BY f.created_at""", (persona_id,))
    out["outcome_reviews"] = db.rows(conn, """
        SELECT r.forecast_id, r.verdict, r.basis, r.adjudicator, r.created_at FROM outcome_reviews r
        JOIN forecasts f ON f.id=r.forecast_id WHERE f.persona_id=? ORDER BY r.created_at""", (persona_id,))
    from . import twin  # local import: twin imports this module
    out.update(twin.export(conn, persona_id))
    out["simulation_runs"] = [
        {"id": r["id"], "kind": r["kind"], "label": r["label"], "created_at": r["created_at"],
         "result": json.loads(r["result"])}
        for r in db.rows(conn, "SELECT id, kind, label, result, created_at FROM simulation_runs "
                               "WHERE persona_id=? ORDER BY created_at", (persona_id,))]
    out["exported_at"] = db.now()
    db.audit(conn, owner_id, "persona.export", "persona", persona_id)
    return out


def delete(conn: sqlite3.Connection, owner_id: str, persona_id: str) -> dict:
    """Hard-delete the persona and every linked row (versions, consents, charts, forecasts, outcomes)."""
    _owned(conn, owner_id, persona_id)
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t} WHERE persona_id=?", (persona_id,)).fetchone()[0]
              for t in ("persona_versions", "consents", "chart_runs", "forecasts", "life_events", "goals",
                        "persona_facts", "reports", "simulation_runs")}
    conn.execute("DELETE FROM personas WHERE id=?", (persona_id,))
    db.audit(conn, owner_id, "persona.delete", "persona", persona_id, {"deleted_rows": counts})
    return {"deleted": persona_id, "deleted_rows": counts,
            "note": "Rows are removed from the live database. SQLite does not securely erase disk "
                    "blocks, and any .bak-v* migration backup made earlier still contains them."}
