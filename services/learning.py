"""Controlled learning: feedback records and proposals for change, both reviewed by a person.

Nothing here changes how the system behaves. The loop is deliberately manual:

    feedback (what someone noticed)  ->  learning candidate (a proposed change, citing feedback)
        ->  evaluation recorded (what was checked, and the result)  ->  approved or rejected
        ->  the change itself is made through the normal reviewed route (a new rule version, a
            corrected claim, a code change) and its reference is recorded on the candidate.

Rules that keep this honest:
- Approving a candidate applies nothing. It records a decision.
- A candidate cannot be approved without a recorded evaluation.
- Rejected candidates and failed evaluations are kept; they are the record of what did not work.
- "Usability" feedback is about the software being pleasant or not. It is never evidence that a
  prediction or a rule was right, and it cannot be cited as support for a rule or model change.
- No model is trained from any of this. There is no model.
"""
from __future__ import annotations

import json
import sqlite3

from core import db
from core.errors import conflict, invalid, not_found

FEEDBACK_TYPES = {
    "source-correction": "A source record is wrong (title, attribution, edition, rights)",
    "extraction-error": "Extracted or translated text does not match the original",
    "calculation-error": "A calculated value looks wrong",
    "retrieval-miss": "A search did not return a passage that exists",
    "factual-correction": "A recorded fact about a persona is wrong",
    "interpretation-dispute": "A rule's stated interpretation or a claim is disputed",
    "outcome-evidence": "New evidence about a forecast's outcome",
    "usability": "The software was hard or pleasant to use (never evidence of correctness)",
}
TARGET_TYPES = ("source", "claim", "rule", "persona", "forecast", "chart", "search", "report", "application")
FEEDBACK_STATUS = ("open", "triaged", "resolved", "rejected")
CANDIDATE_KINDS = {
    "rule-change": "Add, correct or retire a rule version",
    "claim-change": "Add, correct or retire a graph claim",
    "calculation-fix": "Change a calculation or convention",
    "retrieval-setting": "Change a search threshold, weighting or the evaluation set",
    "source-update": "Replace or correct a source",
    "documentation": "Clarify wording, labels or documentation",
}
NOT_EVIDENCE = {"usability"}


def vocabulary() -> dict:
    return {"feedback_types": FEEDBACK_TYPES, "target_types": TARGET_TYPES, "feedback_status": FEEDBACK_STATUS,
            "candidate_kinds": CANDIDATE_KINDS,
            "candidate_status": ["candidate", "evaluated", "approved", "rejected"],
            "note": "Approval records a decision; it does not change the system. Usability feedback is "
                    "never counted as evidence that something was correct."}


# ---- feedback -------------------------------------------------------------

def _feedback(conn: sqlite3.Connection, owner_id: str, feedback_id: str) -> dict:
    f = db.one(conn, "SELECT * FROM feedback WHERE id=? AND owner_id=?", (feedback_id, owner_id))
    if not f:
        raise not_found("Feedback")
    f.pop("owner_id")
    f["counts_as_evidence"] = f["type"] not in NOT_EVIDENCE
    return f


def add_feedback(conn: sqlite3.Connection, owner_id: str, *, type: str, text: str, target_type: str = "application",
                 target_id: str | None = None, details: dict | None = None) -> dict:
    if type not in FEEDBACK_TYPES:
        raise invalid(f"type must be one of {tuple(FEEDBACK_TYPES)}", "type")
    if target_type not in TARGET_TYPES:
        raise invalid(f"target_type must be one of {TARGET_TYPES}", "target_type")
    if not text.strip():
        raise invalid("text is required", "text")
    payload = json.dumps(details or {}, ensure_ascii=False, sort_keys=True)
    if len(payload) > 10_000:
        raise invalid("details is too large", "details")
    fid = db.new_id()
    conn.execute("INSERT INTO feedback(id,owner_id,type,target_type,target_id,text,details,status,created_at) "
                 "VALUES(?,?,?,?,?,?,?,?,?)",
                 (fid, owner_id, type, target_type, (target_id or "").strip() or None, text.strip()[:4000],
                  payload, "open", db.now()))
    db.audit(conn, owner_id, "feedback.add", "feedback", fid, {"type": type})
    return _feedback(conn, owner_id, fid)


def list_feedback(conn: sqlite3.Connection, owner_id: str, status: str | None = None,
                  type: str | None = None) -> list[dict]:
    sql, args = "SELECT id FROM feedback WHERE owner_id=?", [owner_id]
    if status:
        sql, args = sql + " AND status=?", args + [status]
    if type:
        sql, args = sql + " AND type=?", args + [type]
    out = [_feedback(conn, owner_id, r[0]) for r in conn.execute(sql + " ORDER BY created_at DESC", args)]
    for f in out:
        f["details"] = json.loads(f["details"])
        f["cited_by_candidates"] = [r[0] for r in conn.execute(
            "SELECT candidate_id FROM candidate_feedback WHERE feedback_id=?", (f["id"],))]
    return out


def set_feedback_status(conn: sqlite3.Connection, owner_id: str, feedback_id: str, status: str,
                        resolution: str | None) -> dict:
    _feedback(conn, owner_id, feedback_id)
    if status not in FEEDBACK_STATUS:
        raise invalid(f"status must be one of {FEEDBACK_STATUS}", "status")
    note = (resolution or "").strip() or None
    if status in ("resolved", "rejected") and not note:
        raise invalid("Say how it was resolved, or why it was rejected", "resolution")
    conn.execute("UPDATE feedback SET status=?, resolution=?, resolved_at=? WHERE id=?",
                 (status, note, db.now() if status in ("resolved", "rejected") else None, feedback_id))
    db.audit(conn, owner_id, "feedback.status", "feedback", feedback_id, {"status": status})
    return _feedback(conn, owner_id, feedback_id)


def delete_feedback(conn: sqlite3.Connection, owner_id: str, feedback_id: str) -> dict:
    _feedback(conn, owner_id, feedback_id)
    conn.execute("DELETE FROM feedback WHERE id=?", (feedback_id,))
    db.audit(conn, owner_id, "feedback.delete", "feedback", feedback_id)
    return {"deleted": feedback_id}


# ---- learning candidates --------------------------------------------------

def _candidate(conn: sqlite3.Connection, owner_id: str, candidate_id: str) -> dict:
    c = db.one(conn, "SELECT * FROM learning_candidates WHERE id=? AND owner_id=?", (candidate_id, owner_id))
    if not c:
        raise not_found("Learning candidate")
    c.pop("owner_id")
    c["proposed_change"] = json.loads(c["proposed_change"])
    c["evaluation"] = json.loads(c["evaluation"]) if c["evaluation"] else None
    c["feedback"] = db.rows(conn, """SELECT f.id, f.type, f.text, f.status FROM candidate_feedback cf
                                     JOIN feedback f ON f.id=cf.feedback_id WHERE cf.candidate_id=?
                                     ORDER BY f.created_at""", (candidate_id,))
    c["applies_automatically"] = False
    return c


def propose(conn: sqlite3.Connection, owner_id: str, *, kind: str, title: str, rationale: str,
            proposed_change: dict, feedback_ids: list[str] | None = None, proposed_by: str = "owner") -> dict:
    if kind not in CANDIDATE_KINDS:
        raise invalid(f"kind must be one of {tuple(CANDIDATE_KINDS)}", "kind")
    if not title.strip() or not rationale.strip():
        raise invalid("title and rationale are required", "title" if not title.strip() else "rationale")
    if not isinstance(proposed_change, dict) or not proposed_change:
        raise invalid("proposed_change must describe the change (a non-empty object)", "proposed_change")
    payload = json.dumps(proposed_change, ensure_ascii=False, sort_keys=True)
    if len(payload) > 20_000:
        raise invalid("proposed_change is too large", "proposed_change")
    ids = list(dict.fromkeys(feedback_ids or []))
    cited = [_feedback(conn, owner_id, i) for i in ids]
    weak = [f["id"] for f in cited if not f["counts_as_evidence"]]
    if weak and kind != "documentation":
        raise invalid("Usability feedback cannot be cited in support of this kind of change: liking or "
                      "disliking the software says nothing about whether a rule, claim or calculation is "
                      "right", "feedback_ids", "not_evidence")
    cid = db.new_id()
    conn.execute("INSERT INTO learning_candidates(id,owner_id,kind,title,rationale,proposed_change,proposed_by,"
                 "status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                 (cid, owner_id, kind, title.strip()[:300], rationale.strip()[:4000], payload,
                  proposed_by.strip()[:100] or "owner", "candidate", db.now()))
    for i in ids:
        conn.execute("INSERT INTO candidate_feedback(candidate_id,feedback_id) VALUES(?,?)", (cid, i))
    db.audit(conn, owner_id, "candidate.propose", "learning_candidate", cid, {"kind": kind})
    return _candidate(conn, owner_id, cid)


def list_candidates(conn: sqlite3.Connection, owner_id: str, status: str | None = None) -> list[dict]:
    sql, args = "SELECT id FROM learning_candidates WHERE owner_id=?", [owner_id]
    if status:
        sql, args = sql + " AND status=?", args + [status]
    return [_candidate(conn, owner_id, r[0]) for r in conn.execute(sql + " ORDER BY created_at DESC", args)]


def record_evaluation(conn: sqlite3.Connection, owner_id: str, candidate_id: str, *, method: str,
                      result: str, supports_change: bool, metric_before: float | None = None,
                      metric_after: float | None = None, metric_name: str | None = None,
                      held_out: bool = False) -> dict:
    c = _candidate(conn, owner_id, candidate_id)
    if c["status"] not in ("candidate", "evaluated"):
        raise conflict(f"This candidate is already {c['status']}", "already_decided")
    if not method.strip() or not result.strip():
        raise invalid("method and result are required: what was checked, and what was found",
                      "method" if not method.strip() else "result")
    if (metric_before is None) != (metric_after is None):
        raise invalid("Give both metric_before and metric_after, or neither", "metric_after")
    if metric_before is not None and not (metric_name or "").strip():
        raise invalid("metric_name is required when metric values are given", "metric_name")
    evaluation = {"method": method.strip()[:2000], "result": result.strip()[:4000],
                  "supports_change": bool(supports_change), "metric_name": (metric_name or "").strip() or None,
                  "metric_before": metric_before, "metric_after": metric_after, "held_out": bool(held_out),
                  "recorded_at": db.now(),
                  "caution": None if held_out else "Not evaluated on held-out data: an improvement measured on "
                                                   "the same data used to choose the change can be an illusion."}
    conn.execute("UPDATE learning_candidates SET evaluation=?, status='evaluated' WHERE id=?",
                 (json.dumps(evaluation), candidate_id))
    db.audit(conn, owner_id, "candidate.evaluate", "learning_candidate", candidate_id,
             {"supports_change": bool(supports_change)})
    return _candidate(conn, owner_id, candidate_id)


def decide(conn: sqlite3.Connection, owner_id: str, candidate_id: str, decision: str, note: str,
           override_negative_evaluation: bool = False) -> dict:
    c = _candidate(conn, owner_id, candidate_id)
    if decision not in ("approved", "rejected"):
        raise invalid("decision must be approved or rejected", "decision")
    if c["status"] in ("approved", "rejected"):
        raise conflict(f"This candidate is already {c['status']}", "already_decided")
    if not note.strip():
        raise invalid("A note explaining the decision is required", "note")
    if decision == "approved":
        if not c["evaluation"]:
            raise conflict("A candidate cannot be approved before an evaluation is recorded", "not_evaluated")
        if not c["evaluation"]["supports_change"] and not override_negative_evaluation:
            raise conflict("The recorded evaluation does not support this change. Reject it, record a new "
                           "evaluation, or approve with override_negative_evaluation=true and say why",
                           "evaluation_negative")
    conn.execute("UPDATE learning_candidates SET status=?, decision_note=?, decided_at=?, overrode_evaluation=? "
                 "WHERE id=?", (decision, note.strip()[:2000], db.now(),
                                int(decision == "approved" and not c["evaluation"]["supports_change"])
                                if c["evaluation"] else 0, candidate_id))
    db.audit(conn, owner_id, "candidate.decide", "learning_candidate", candidate_id, {"decision": decision})
    out = _candidate(conn, owner_id, candidate_id)
    out["what_happens_now"] = ("Nothing has changed in the system. Make the change through its normal reviewed "
                               "route, then record where it was applied." if decision == "approved"
                               else "Kept as a record of a change that was considered and not made.")
    return out


def record_applied(conn: sqlite3.Connection, owner_id: str, candidate_id: str, reference: str) -> dict:
    """Note where an approved change was actually made (e.g. 'rule fixture-x version 3')."""
    c = _candidate(conn, owner_id, candidate_id)
    if c["status"] != "approved":
        raise conflict("Only an approved candidate can be marked as applied", "not_approved")
    if not reference.strip():
        raise invalid("reference is required: where the change was made", "reference")
    conn.execute("UPDATE learning_candidates SET applied_reference=?, applied_at=? WHERE id=?",
                 (reference.strip()[:500], db.now(), candidate_id))
    db.audit(conn, owner_id, "candidate.applied", "learning_candidate", candidate_id)
    return _candidate(conn, owner_id, candidate_id)


def delete_candidate(conn: sqlite3.Connection, owner_id: str, candidate_id: str) -> dict:
    """Erase a proposal entirely. The system never removes one on its own (rejected proposals are
    kept as a record), but the owner can delete their own data; the deletion is audited."""
    c = _candidate(conn, owner_id, candidate_id)
    conn.execute("DELETE FROM learning_candidates WHERE id=?", (candidate_id,))
    db.audit(conn, owner_id, "candidate.delete", "learning_candidate", candidate_id, {"status_when_deleted": c["status"]})
    return {"deleted": candidate_id}


def summary(conn: sqlite3.Connection, owner_id: str) -> dict:
    fb = dict(conn.execute("SELECT status, COUNT(*) FROM feedback WHERE owner_id=? GROUP BY status", (owner_id,)).fetchall())
    by_type = dict(conn.execute("SELECT type, COUNT(*) FROM feedback WHERE owner_id=? GROUP BY type", (owner_id,)).fetchall())
    cand = dict(conn.execute("SELECT status, COUNT(*) FROM learning_candidates WHERE owner_id=? GROUP BY status",
                             (owner_id,)).fetchall())
    applied = conn.execute("SELECT COUNT(*) FROM learning_candidates WHERE owner_id=? AND applied_reference IS NOT NULL",
                           (owner_id,)).fetchone()[0]
    return {"feedback_by_status": {s: fb.get(s, 0) for s in FEEDBACK_STATUS},
            "feedback_by_type": {t: by_type.get(t, 0) for t in FEEDBACK_TYPES},
            "candidates_by_status": {s: cand.get(s, 0) for s in ("candidate", "evaluated", "approved", "rejected")},
            "approved_and_applied": applied,
            "learning_level_reached": "Records and reviewed proposals only. No retraining, no automatic rule "
                                      "discovery, no fine-tuning: none of these exists.",
            "note": "Counts of feedback are not a measure of accuracy."}
