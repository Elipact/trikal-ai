"""Process a whole source (a book, notes) passage by passage with the active AI provider.

Each passage becomes one ordinary gateway request (purpose `book_extraction`), so every rule of the
gateway still applies to every passage: policy, purpose, monthly budget, masking, the ledger, and
the checks on each proposed claim and rule. A batch stops by itself when the budget would be
exceeded, when the policy forbids sending, or after three failed passages in a row; it can be
resumed and then skips passages already answered. Nothing becomes a claim or a rule until the
owner accepts it, and an accepted rule is still only a candidate until reviewed in the Rules tab.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading

from core import db
from core.config import Settings
from core.errors import ApiError, conflict, invalid, not_found
from services import ai_gateway, graph

PURPOSE = "book_extraction"
MAX_FAILURES_IN_A_ROW = 3
_running: set[str] = set()
_lock = threading.Lock()


def _batch(conn, owner_id: str, batch_id: str) -> dict:
    b = db.one(conn, "SELECT * FROM ai_batches WHERE id=? AND owner_id=?", (batch_id, owner_id))
    if not b:
        raise not_found("Batch")
    return b


def _progress(conn, b: dict) -> dict:
    rows = db.rows(conn, "SELECT status, cost FROM ai_requests WHERE batch_id=?", (b["id"],))
    spent = db.one(conn, "SELECT COALESCE(SUM(s.cost),0) AS c FROM ai_spend s JOIN ai_requests r ON r.id=s.request_id "
                         "WHERE r.batch_id=?", (b["id"],))
    out = {k: b[k] for k in ("id", "source_id", "provider", "purpose", "status", "total", "stop_reason", "created_at",
                             "updated_at")}
    out["answered"] = sum(r["status"] == "answered" for r in rows)
    out["failed"] = sum(r["status"] == "failed" for r in rows)
    out["cost"] = round(float(spent["c"]) if spent else 0.0, 6)
    title = db.one(conn, "SELECT title FROM sources WHERE id=?", (b["source_id"],))
    out["source_title"] = title["title"] if title else None
    return out


def estimate(conn: sqlite3.Connection, owner_id: str, source_id: str, provider: str) -> dict:
    if provider not in ai_gateway.PROVIDERS:
        raise invalid("Unknown provider", "provider")
    prov = ai_gateway._configured(conn, owner_id, provider)
    ps = ai_gateway.passages(conn, owner_id, source_id)
    upper = sum(prov.estimate_cost("x" * (p["chars"] + 6000)) for p in ps)   # passage + instructions, as an upper bound
    policy = ai_gateway._policy_row(conn, owner_id)
    left = max(policy["monthly_budget"] - ai_gateway.month_spend(conn, owner_id), 0.0)
    return {"passages": len(ps), "upper_bound_cost": None if upper == float("inf") else round(upper, 4),
            "currency": "USD", "budget_left_this_month": round(left, 4),
            "note": "The upper bound assumes every passage uses the provider's full output allowance at its highest "
                    "price; real cost is usually a small fraction of it. The batch stops by itself before the monthly "
                    "limit is crossed."}


def create(conn: sqlite3.Connection, owner_id: str, source_id: str, provider: str) -> dict:
    if provider not in ai_gateway.PROVIDERS:
        raise invalid("Choose an automated provider (claude, deepseek or openrouter)", "provider")
    version = graph._source_version(conn, owner_id, source_id)
    if db.one(conn, "SELECT 1 AS x FROM ai_batches WHERE owner_id=? AND source_id=? AND status IN ('queued','running','stopping')",
              (owner_id, source_id)):
        raise conflict("This source is already being processed", "batch_running")
    total = conn.execute("SELECT COUNT(*) FROM chunks WHERE source_version_id=?", (version,)).fetchone()[0]
    bid, now = db.new_id(), db.now()
    conn.execute("INSERT INTO ai_batches(id,owner_id,source_id,source_version_id,purpose,provider,status,total,created_at,"
                 "updated_at) VALUES(?,?,?,?,?,?,'queued',?,?,?)", (bid, owner_id, source_id, version, PURPOSE, provider,
                                                                     total, now, now))
    db.audit(conn, owner_id, "ai.batch.create", "ai_batch", bid, {"provider": provider, "passages": total})
    return _progress(conn, _batch(conn, owner_id, bid))


def _set_status(conn, batch_id: str, status: str, reason: str | None = None) -> None:
    conn.execute("UPDATE ai_batches SET status=?, stop_reason=COALESCE(?, stop_reason), updated_at=? WHERE id=?",
                 (status, reason, db.now(), batch_id))
    conn.commit()


def run(settings: Settings, batch_id: str) -> None:
    """Work through the batch. Safe to call again: passages already answered are skipped."""
    with _lock:
        if batch_id in _running:
            return
        _running.add(batch_id)
    conn = db.connect(settings.db_path)
    try:
        b = db.one(conn, "SELECT * FROM ai_batches WHERE id=?", (batch_id,))
        if not b or b["status"] not in ("queued", "paused", "stopped"):
            return
        owner_id = b["owner_id"]
        conn.execute("UPDATE ai_batches SET status='running', stop_reason=NULL, updated_at=? WHERE id=?", (db.now(), batch_id))
        conn.commit()
        chunks = [r["id"] for r in db.rows(conn, "SELECT id FROM chunks WHERE source_version_id=? ORDER BY id",
                                           (b["source_version_id"],))]
        done = {r["chunk_id"] for r in db.rows(conn, "SELECT chunk_id FROM ai_requests WHERE batch_id=? AND status='answered'",
                                               (batch_id,))}
        failures = 0
        for chunk_id in chunks:
            if chunk_id in done:
                continue
            state = db.one(conn, "SELECT status FROM ai_batches WHERE id=?", (batch_id,))
            if not state or state["status"] == "stopping":
                _set_status(conn, batch_id, "stopped", "stopped by you")
                return
            try:
                req = ai_gateway.prepare(conn, owner_id, PURPOSE, b["source_id"], chunk_id, b["provider"], batch_id)
                out = ai_gateway.send(conn, owner_id, req["id"])
                conn.commit()
            except ApiError as exc:
                conn.rollback()
                reason = {"budget_exceeded": "the monthly AI budget is reached",
                          "egress_not_allowed": "automatic sending is off in the AI policy",
                          "purpose_not_allowed": "the AI policy does not allow processing books",
                          "no_api_key": "no API key is set for this provider",
                          "provider_not_ready": "the provider's model is not chosen"}.get(exc.code, exc.message)
                _set_status(conn, batch_id, "stopped", reason)
                return
            failures = failures + 1 if out["status"] == "failed" else 0
            if failures >= MAX_FAILURES_IN_A_ROW:
                _set_status(conn, batch_id, "stopped", "three passages failed in a row: " + (out.get("failure") or "")[:200])
                return
        _set_status(conn, batch_id, "done")
    except Exception as exc:                       # the thread must leave the batch in a resumable state
        try:
            conn.rollback()
            _set_status(conn, batch_id, "paused", "interrupted: " + type(exc).__name__)
        except sqlite3.Error:
            pass
    finally:
        conn.close()
        with _lock:
            _running.discard(batch_id)


def start(settings: Settings, batch_id: str) -> None:
    """In a background thread when the server runs workers; inline otherwise (tests)."""
    if settings.enable_worker:
        threading.Thread(target=run, args=(settings, batch_id), name="trikal-ai-batch", daemon=True).start()
    else:
        run(settings, batch_id)


def stop(conn: sqlite3.Connection, owner_id: str, batch_id: str) -> dict:
    b = _batch(conn, owner_id, batch_id)
    if b["status"] in ("queued", "running"):
        conn.execute("UPDATE ai_batches SET status='stopping', updated_at=? WHERE id=?", (db.now(), batch_id))
    return _progress(conn, _batch(conn, owner_id, batch_id))


def resume(conn: sqlite3.Connection, owner_id: str, batch_id: str) -> dict:
    b = _batch(conn, owner_id, batch_id)
    if b["status"] not in ("stopped", "paused"):
        raise conflict(f"The batch is {b['status']}", "batch_not_resumable")
    conn.execute("UPDATE ai_batches SET status='queued', updated_at=? WHERE id=?", (db.now(), batch_id))
    return _progress(conn, _batch(conn, owner_id, batch_id))


def recover(conn: sqlite3.Connection) -> int:
    """At start-up: batches that were running when the server stopped become 'paused'."""
    n = conn.execute("UPDATE ai_batches SET status='paused', stop_reason='the server restarted', updated_at=? "
                     "WHERE status IN ('queued','running','stopping')", (db.now(),)).rowcount
    return n


def list_batches(conn: sqlite3.Connection, owner_id: str, source_id: str | None = None) -> list[dict]:
    rows = db.rows(conn, "SELECT * FROM ai_batches WHERE owner_id=? AND (? IS NULL OR source_id=?) ORDER BY created_at DESC",
                   (owner_id, source_id, source_id))
    return [_progress(conn, b) for b in rows]


def get(conn: sqlite3.Connection, owner_id: str, batch_id: str) -> dict:
    return _progress(conn, _batch(conn, owner_id, batch_id))


def proposals(conn: sqlite3.Connection, owner_id: str, batch_id: str, only_open: bool = True) -> dict:
    _batch(conn, owner_id, batch_id)
    out, seen = [], set()
    for r in db.rows(conn, "SELECT * FROM ai_requests WHERE batch_id=? AND status='answered' ORDER BY chunk_id", (batch_id,)):
        p = ai_gateway.proposals(r)
        for item in p["items"]:
            # passages overlap, so the same statement can be proposed twice: keep the first, and treat an
            # accepted twin as accepting this one too
            key = _same(item)
            if key in seen:
                continue
            if item.get("accepted_id"):
                seen.add(key)
            if only_open and (item.get("accepted_id") or not item["acceptable"]):
                continue
            seen.add(key)
            out.append({"request_id": r["id"], "locator": r["locator"], **item})
    counts = {"claims": sum(i["kind"] == "claim" for i in out), "rules": sum(i["kind"] == "rule" for i in out)}
    return {"items": out, "counts": counts}


def _same(item: dict) -> str:
    if item["kind"] == "rule":
        body = {"c": item.get("condition"), "k": item.get("rule_kind")}
    else:
        body = {"s": item.get("subject"), "p": item.get("predicate"), "l": item.get("predicate_label"),
                "o": item.get("object"), "t": item.get("claim_type")}
    return item["kind"] + json.dumps(body, sort_keys=True, ensure_ascii=False).lower()


def accept_all(conn: sqlite3.Connection, owner_id: str, batch_id: str, kinds: list[str]) -> dict:
    made = {"claim": 0, "rule": 0}
    problems = []
    for item in proposals(conn, owner_id, batch_id)["items"]:
        if item["kind"] not in kinds:
            continue
        try:
            ai_gateway.accept(conn, owner_id, item["request_id"], item["index"])
            made[item["kind"]] += 1
        except ApiError as exc:
            problems.append(f"{item['locator']}: {exc.message}")
    return {"claims_created": made["claim"], "rules_created": made["rule"], "problems": problems[:50],
            "note": "All are candidates. Claims are reviewed in the Graph tab, rules in the Rules tab."}


# ---- rule keys -------------------------------------------------------------------------------

def rule_key_for(conn, owner_id: str, title: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "rule"
    if not base[0].isalnum():
        base = "r-" + base
    key, n = base, 1
    while db.one(conn, "SELECT 1 AS x FROM rules WHERE owner_id=? AND rule_key=?", (owner_id, key)):
        n += 1
        key = f"{base}-{n}"
    return key


def source_school(conn, source_id: str) -> str:
    row = db.one(conn, "SELECT metadata FROM sources WHERE id=?", (source_id,))
    meta = json.loads(row["metadata"] or "{}") if row else {}
    return (meta.get("tradition") or "").strip().lower()[:100] or "unspecified"
