"""Book Hunter jobs: persisted searches, results and downloads, run by one background thread.

Search:   queued -> running -> succeeded | partial | failed | cancelled
Download: queued -> running -> succeeded | failed | skipped | cancelled
          stages: queued, checking_rights, fetching, validating_file, ingesting, indexing, done

A download succeeds only when the existing ingestion pipeline has produced a source. The file goes
through services.ingestion (object store, parser, OCR, chunking, keyword and vector index), so the
new book is searchable and can be cited by "Ask your books" like any uploaded book.
Every query is scoped by owner_id.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import pathlib
import shutil
import sqlite3
import threading
import time
from typing import Any, Callable

import httpx

from core import db
from core.config import Settings
from core.errors import ApiError, conflict, invalid, not_found
from services import ingestion, keystore, knowledge, runtime, safe_fetch

from . import catalogue, files, rights
from . import providers as P
from . import search as S

SEARCH_TERMINAL = ("succeeded", "partial", "failed", "cancelled")
DL_TERMINAL = ("succeeded", "failed", "skipped", "cancelled")
MAX_ACTIVE_SEARCHES = 3
MAX_OPEN_DOWNLOADS = 100
MAX_DOWNLOAD_ATTEMPTS = 3
PAGE_MAX = 100
RAW_MAX = 4000

# Test hooks: an httpx transport for catalogue calls and a file fetcher for downloads.
HOOKS: dict[str, Any] = {"transport": None, "file_fetcher": None}


class _Cancel(Exception):
    pass


def google_key(eff: Settings) -> str | None:
    """The Google Books key from the Setup tab's key store, else the environment. Never logged or stored in results."""
    return keystore.CURRENT.get("google_books") or eff.google_books_api_key


def require_enabled(eff: Settings) -> None:
    if not eff.book_hunter_enabled:
        raise ApiError(403, "feature_disabled", "Book Hunter is switched off. Turn it on in the Setup tab "
                       "(or set BOOK_HUNTER_ENABLED=true).")


# ---- searches -----------------------------------------------------------------------------------

def _search_row(conn: sqlite3.Connection, owner_id: str, sid: str) -> dict:
    row = db.one(conn, "SELECT * FROM book_hunt_searches WHERE id=? AND owner_id=?", (sid, owner_id))
    if not row:
        raise not_found("Search")
    return row


def _search_public(conn: sqlite3.Connection, row: dict) -> dict:
    counts = {r["download_eligibility"]: r["n"] for r in db.rows(
        conn, "SELECT download_eligibility, COUNT(*) AS n FROM book_hunt_results WHERE search_id=? AND owner_id=? "
              "GROUP BY download_eligibility", (row["id"], row["owner_id"]))}
    total, done = row["steps_total"], min(row["steps_done"], row["steps_total"])
    share = done / total if total else 0.0
    # Catalogue queries fill the first 60%, per-book rights checks the rest; both count finished work.
    pct = (100 if row["status"] in SEARCH_TERMINAL else 60 + round(39 * share) if row["stage"] == "checking_rights"
           else 99 if row["stage"] == "saving_results" else round(60 * share))
    return {"id": row["id"], "status": row["status"], "stage": row["stage"], "progress_percent": pct,
            "steps_total": total, "steps_done": done, "query": json.loads(row["query_json"]),
            "provider_status": json.loads(row["provider_status_json"]), "result_count": row["result_count"],
            "merged_count": row["merged_count"],
            "counts": {s: counts.get(s, 0) for s in rights.STATES} | {"manual": conn.execute(
                "SELECT COUNT(*) FROM book_hunt_results WHERE search_id=? AND owner_id=? AND manual_file=1",
                (row["id"], row["owner_id"])).fetchone()[0]},
            "cancel_requested": bool(row["cancel_requested"]), "error_code": row["error_code"],
            "error_message": row["error_message"], "created_at": row["created_at"], "updated_at": row["updated_at"],
            "finished_at": row["finished_at"]}


def create_search(conn: sqlite3.Connection, owner_id: str, req: dict, eff: Settings) -> dict:
    active = conn.execute("SELECT COUNT(*) FROM book_hunt_searches WHERE owner_id=? AND status IN ('queued','running')",
                          (owner_id,)).fetchone()[0]
    if active >= MAX_ACTIVE_SEARCHES:
        raise ApiError(429, "too_many_searches", f"{active} searches are still running; wait for one to finish",
                       retryable=True)
    per = min(req.get("results_per_provider") or eff.book_hunter_max_results_per_provider,
              eff.book_hunter_max_results_per_provider)
    req = {**req, "results_per_provider": per}
    sid, ts = db.new_id(), db.now()
    conn.execute("INSERT INTO book_hunt_searches(id,owner_id,query_json,status,stage,steps_total,created_at,updated_at) "
                 "VALUES(?,?,?,?,?,?,?,?)", (sid, owner_id, json.dumps(req), "queued", "queued",
                                            S.total_steps(req, per), ts, ts))
    db.audit(conn, owner_id, "book_hunter.search.create", "book_hunt_search", sid,
             {"providers": req.get("providers"), "deep": bool(req.get("deep_search"))})  # no query text
    return _search_public(conn, _search_row(conn, owner_id, sid))


def get_search(conn: sqlite3.Connection, owner_id: str, sid: str) -> dict:
    return _search_public(conn, _search_row(conn, owner_id, sid))


def list_searches(conn: sqlite3.Connection, owner_id: str, limit: int = 20) -> list[dict]:
    return [_search_public(conn, r) for r in db.rows(
        conn, "SELECT * FROM book_hunt_searches WHERE owner_id=? ORDER BY created_at DESC LIMIT ?",
        (owner_id, max(1, min(limit, 50))))]


def cancel_search(conn: sqlite3.Connection, owner_id: str, sid: str) -> dict:
    row = _search_row(conn, owner_id, sid)
    if row["status"] in SEARCH_TERMINAL:
        raise conflict(f"This search is already {row['status']}", "already_finished")
    ts = db.now()
    if row["status"] == "queued":
        conn.execute("UPDATE book_hunt_searches SET status='cancelled', stage='cancelled', finished_at=?, updated_at=? "
                     "WHERE id=? AND owner_id=?", (ts, ts, sid, owner_id))
    else:
        conn.execute("UPDATE book_hunt_searches SET cancel_requested=1, updated_at=? WHERE id=? AND owner_id=?",
                     (ts, sid, owner_id))
    return get_search(conn, owner_id, sid)


def delete_search(conn: sqlite3.Connection, owner_id: str, sid: str) -> dict:
    """Remove a finished search with its results and download records. Books already added to the
    library stay (delete them in the library if wanted)."""
    row = _search_row(conn, owner_id, sid)
    if row["status"] not in SEARCH_TERMINAL:
        raise conflict("Cancel the search before deleting it", "still_active")
    if conn.execute("SELECT 1 FROM book_hunt_downloads WHERE search_id=? AND owner_id=? AND status IN ('queued','running')",
                    (sid, owner_id)).fetchone():
        raise conflict("Downloads from this search are still running; cancel them first", "still_active")
    conn.execute("DELETE FROM book_hunt_searches WHERE id=? AND owner_id=?", (sid, owner_id))
    db.audit(conn, owner_id, "book_hunter.search.delete", "book_hunt_search", sid, {})
    return {"deleted": sid}


# ---- results ------------------------------------------------------------------------------------

def _gone(d: dict) -> bool:
    """The book was added, and its source has since been deleted from the library: it may be added again."""
    return d["status"] == "succeeded" and not d["source_id"]


def _downloads_by_key(conn: sqlite3.Connection, owner_id: str) -> dict[tuple[str, str], dict]:
    return {(d["provider"], d["external_id"]): d for d in db.rows(
        conn, "SELECT id, provider, external_id, status, stage, source_id, error_message, retryable, attempts, manual "
              "FROM book_hunt_downloads WHERE owner_id=?", (owner_id,))}


def _result_public(r: dict, dl: dict | None) -> dict:
    return {"id": r["id"], "search_id": r["search_id"], "rank": r["rank"], "provider": r["provider"],
            "provider_label": P.LABELS.get(r["provider"], r["provider"]), "external_id": r["external_id"],
            "title": r["title"], "authors": json.loads(r["authors_json"]), "publisher": r["publisher"],
            "year": r["year"], "language": r["language"], "subjects": json.loads(r["subjects_json"]),
            "isbns": json.loads(r["isbns_json"]), "description": r["description"], "landing_url": r["landing_url"],
            "file_format": r["file_format"], "file_size": r["file_size"], "license_name": r["license_name"],
            "license_url": r["license_url"], "rights_evidence": r["rights_evidence"], "availability": r["availability"],
            "download_eligibility": r["download_eligibility"], "eligibility_reason": r["eligibility_reason"],
            "also_found": json.loads(r["also_found_json"]), "manual_file": bool(r["manual_file"]),
            "file_url": (json.loads(r["raw_json"]).get("file_url") if r["manual_file"] else None),
            "download": ({"id": dl["id"], "status": "removed" if _gone(dl) else dl["status"],
                          "stage": "removed" if _gone(dl) else dl["stage"], "source_id": dl["source_id"],
                          "error_message": dl["error_message"], "manual": bool(dl["manual"]),
                          "can_retry": dl["status"] == "failed" and bool(dl["retryable"])
                          and dl["attempts"] < MAX_DOWNLOAD_ATTEMPTS} if dl else None)}


SORTS = ("relevance", "title", "author", "year_asc", "year_desc", "source", "downloadable", "recent")


def results(conn: sqlite3.Connection, owner_id: str, sid: str, *, text: str = "", eligibility: str = "",
            provider: str = "", language: str = "", fmt: str = "", year_from: int | None = None,
            year_to: int | None = None, downloaded: str = "", sort: str = "relevance", page: int = 1,
            page_size: int = 50) -> dict:
    _search_row(conn, owner_id, sid)
    if sort not in SORTS:
        raise invalid(f"sort must be one of {SORTS}", "sort")
    if eligibility and eligibility not in rights.STATES + ("manual",):
        raise invalid(f"eligibility must be one of {rights.STATES + ('manual',)}", "eligibility")
    if downloaded not in ("", "yes", "no"):
        raise invalid("downloaded must be yes or no", "downloaded")
    page, page_size = max(1, page), max(1, min(page_size, PAGE_MAX))
    dls = _downloads_by_key(conn, owner_id)
    rows = db.rows(conn, "SELECT * FROM book_hunt_results WHERE search_id=? AND owner_id=? ORDER BY rank",
                   (sid, owner_id))
    needle = S.fold(text)
    out = []
    for r in rows:
        dl = dls.get((r["provider"], r["external_id"]))
        if eligibility == "manual":
            if not r["manual_file"]:
                continue
        elif eligibility and (r["download_eligibility"] != eligibility or (eligibility == "not_available" and r["manual_file"])):
            continue
        if provider and r["provider"] != provider:
            continue
        if language and language.casefold() not in (r["language"] or "").casefold():
            continue
        if fmt and (r["file_format"] or "") != fmt:
            continue
        if year_from and (r["year_num"] is None or r["year_num"] < year_from):
            continue
        if year_to and (r["year_num"] is None or r["year_num"] > year_to):
            continue
        is_done = bool(dl and dl["status"] == "succeeded" and dl["source_id"])
        if (downloaded == "yes" and not is_done) or (downloaded == "no" and is_done):
            continue
        if needle:
            hay = S.fold(" ".join([r["title"], r["authors_json"], r["subjects_json"], r["publisher"] or "",
                                   r["isbns_json"], P.LABELS.get(r["provider"], r["provider"])]))
            if not all(w in hay for w in needle.split()):
                continue
        out.append((r, dl))
    key: dict[str, Callable] = {
        "relevance": lambda x: x[0]["rank"],
        "title": lambda x: S.fold(x[0]["title"]),
        "author": lambda x: S.fold((json.loads(x[0]["authors_json"]) or ["~"])[0]),
        "year_asc": lambda x: (x[0]["year_num"] is None, x[0]["year_num"] or 0),
        "year_desc": lambda x: (x[0]["year_num"] is None, -(x[0]["year_num"] or 0)),
        "source": lambda x: (x[0]["provider"], x[0]["rank"]),
        "downloadable": lambda x: (1 if x[0]["manual_file"] else ["eligible", "", "review_required", "not_available",
                                                                    "restricted"].index(x[0]["download_eligibility"]),
                                   x[0]["rank"]),
        "recent": lambda x: (not (x[1] and x[1]["status"] == "succeeded"), x[0]["rank"]),
    }
    out.sort(key=key[sort])
    start = (page - 1) * page_size
    return {"total": len(out), "page": page, "page_size": page_size,
            "items": [_result_public(r, dl) for r, dl in out[start:start + page_size]]}


# ---- downloads ----------------------------------------------------------------------------------

def _dl_row(conn: sqlite3.Connection, owner_id: str, did: str) -> dict:
    row = db.one(conn, "SELECT * FROM book_hunt_downloads WHERE id=? AND owner_id=?", (did, owner_id))
    if not row:
        raise not_found("Download")
    return row


def _dl_public(conn: sqlite3.Connection, d: dict) -> dict:
    title = conn.execute("SELECT title FROM book_hunt_results WHERE id=? AND owner_id=?",
                         (d["result_id"], d["owner_id"])).fetchone()
    total = d["bytes_total"]
    pct = 100 if d["status"] == "succeeded" else (
        round(100 * d["bytes_received"] / total) if total and d["stage"] == "fetching" else None)
    return {"id": d["id"], "search_id": d["search_id"], "result_id": d["result_id"], "title": title[0] if title else None,
            "provider": d["provider"], "external_id": d["external_id"], "manual": bool(d["manual"]), "status": d["status"], "stage": d["stage"], "progress_percent": pct,
            "bytes_received": d["bytes_received"], "bytes_total": total, "file_format": d["file_format"],
            "sha256": d["sha256"], "attempts": d["attempts"],
            "can_retry": d["status"] == "failed" and bool(d["retryable"]) and d["attempts"] < MAX_DOWNLOAD_ATTEMPTS,
            "cancel_requested": bool(d["cancel_requested"]), "ingestion_job_id": d["ingestion_job_id"],
            "source_id": d["source_id"], "rights_note": d["rights_note"], "error_code": d["error_code"],
            "error_message": d["error_message"], "created_at": d["created_at"], "updated_at": d["updated_at"],
            "finished_at": d["finished_at"]}


def _queue(conn: sqlite3.Connection, owner_id: str, r: dict) -> tuple[dict, bool]:
    """Queue one eligible result. Returns (download, newly_queued). One download per book per owner."""
    existing = db.one(conn, "SELECT * FROM book_hunt_downloads WHERE owner_id=? AND provider=? AND external_id=?",
                      (owner_id, r["provider"], r["external_id"]))
    ts = db.now()
    if existing:
        if existing["status"] == "cancelled" or _gone(existing):
            conn.execute("UPDATE book_hunt_downloads SET status='queued', stage='queued', cancel_requested=0, manual=0, "
                         "error_code=NULL, error_message=NULL, bytes_received=0, finished_at=NULL, updated_at=?, "
                         "result_id=?, search_id=?, source_id=NULL, ingestion_job_id=NULL WHERE id=?",
                         (ts, r["id"], r["search_id"], existing["id"]))  # attempts keep counting: each run gets a new job
            return _dl_row(conn, owner_id, existing["id"]), True
        return existing, False
    if conn.execute("SELECT COUNT(*) FROM book_hunt_downloads WHERE owner_id=? AND status IN ('queued','running')",
                    (owner_id,)).fetchone()[0] >= MAX_OPEN_DOWNLOADS:
        raise ApiError(429, "too_many_downloads", f"{MAX_OPEN_DOWNLOADS} downloads are already waiting", retryable=True)
    did = db.new_id()
    conn.execute("INSERT INTO book_hunt_downloads(id,owner_id,search_id,result_id,provider,external_id,file_format,"
                 "status,stage,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                 (did, owner_id, r["search_id"], r["id"], r["provider"], r["external_id"], r["file_format"],
                  "queued", "queued", ts, ts))
    db.audit(conn, owner_id, "book_hunter.download.queue", "book_hunt_download", did,
             {"provider": r["provider"], "external_id": r["external_id"]})
    return _dl_row(conn, owner_id, did), True


def request_download(conn: sqlite3.Connection, owner_id: str, result_id: str) -> dict:
    r = db.one(conn, "SELECT * FROM book_hunt_results WHERE id=? AND owner_id=?", (result_id, owner_id))
    if not r:
        raise not_found("Result")
    if r["download_eligibility"] != rights.ELIGIBLE or not r["download_url"]:
        raise conflict("Only results marked 'eligible' can be downloaded; open the source page for this one",
                       "not_eligible")
    d, new = _queue(conn, owner_id, r)
    return _dl_public(conn, d) | {"newly_queued": new}


def download_all(conn: sqlite3.Connection, owner_id: str, sid: str) -> dict:
    """Queue every eligible result stored for this search (not just the rows on screen). Idempotent."""
    row = _search_row(conn, owner_id, sid)
    if row["status"] not in SEARCH_TERMINAL:
        raise conflict("Wait for the search to finish", "still_running")
    eligible = db.rows(conn, "SELECT * FROM book_hunt_results WHERE search_id=? AND owner_id=? AND "
                             "download_eligibility='eligible' AND download_url IS NOT NULL ORDER BY rank", (sid, owner_id))
    queued, already = 0, 0
    for r in eligible:
        _, new = _queue(conn, owner_id, r)
        queued, already = queued + new, already + (not new)
    return {"eligible": len(eligible), "queued": queued, "already": already}


def get_download(conn: sqlite3.Connection, owner_id: str, did: str) -> dict:
    return _dl_public(conn, _dl_row(conn, owner_id, did))


def list_downloads(conn: sqlite3.Connection, owner_id: str, search_id: str | None = None, limit: int = 100) -> dict:
    args: tuple = (owner_id,)
    sql = "SELECT * FROM book_hunt_downloads WHERE owner_id=?"
    if search_id:
        _search_row(conn, owner_id, search_id)
        sql += " AND search_id=?"
        args += (search_id,)
    items = [_dl_public(conn, d) for d in db.rows(conn, sql + " ORDER BY created_at DESC LIMIT ?",
                                                  args + (max(1, min(limit, 500)),))]
    counts = {s: 0 for s in ("queued", "running") + DL_TERMINAL}
    for d in items:
        counts[d["status"]] += 1
    return {"items": items, "counts": counts}


def cancel_download(conn: sqlite3.Connection, owner_id: str, did: str) -> dict:
    d = _dl_row(conn, owner_id, did)
    if d["status"] in DL_TERMINAL:
        raise conflict(f"This download is already {d['status']}", "already_finished")
    ts = db.now()
    if d["status"] == "queued":
        conn.execute("UPDATE book_hunt_downloads SET status='cancelled', stage='cancelled', finished_at=?, updated_at=? "
                     "WHERE id=? AND owner_id=?", (ts, ts, did, owner_id))
    else:
        conn.execute("UPDATE book_hunt_downloads SET cancel_requested=1, updated_at=? WHERE id=? AND owner_id=?",
                     (ts, did, owner_id))
    return get_download(conn, owner_id, did)


def retry_download(conn: sqlite3.Connection, owner_id: str, did: str) -> dict:
    d = _dl_row(conn, owner_id, did)
    if d["status"] != "failed":
        raise conflict(f"Only failed downloads can be retried; this one is {d['status']}", "not_failed")
    if not d["retryable"]:
        raise conflict("This failure would happen again (for example the file or its rights are not acceptable)",
                       "not_retryable")
    if d["attempts"] >= MAX_DOWNLOAD_ATTEMPTS:
        raise conflict("Retry limit reached", "retry_limit")
    conn.execute("UPDATE book_hunt_downloads SET status='queued', stage='queued', error_code=NULL, error_message=NULL, "
                 "retryable=NULL, bytes_received=0, finished_at=NULL, updated_at=? WHERE id=? AND owner_id=?",
                 (db.now(), did, owner_id))
    return get_download(conn, owner_id, did)


# ---- running searches ---------------------------------------------------------------------------

def _claim(conn: sqlite3.Connection, table: str, jid: str) -> dict | None:
    n = conn.execute(f"UPDATE {table} SET status='running', updated_at=? WHERE id=? AND status='queued'",
                     (db.now(), jid)).rowcount
    conn.commit()
    return db.one(conn, f"SELECT * FROM {table} WHERE id=?", (jid,)) if n else None


def run_search(settings: Settings, sid: str, transport=None) -> dict | None:
    conn = db.connect(settings.db_path)
    try:
        row = _claim(conn, "book_hunt_searches", sid)
        if not row:
            return None
        owner = row["owner_id"]
        eff = runtime.effective(conn, settings, owner)
        req = json.loads(row["query_json"])
        prog = {"total": row["steps_total"], "done": 0, "status": []}

        def on_step(provider: str, st: dict) -> None:
            if provider == "__items__":  # catalogue queries are finished; now each candidate book is checked
                prog.update(total=int(st.get("total", 0)), done=0, stage="checking_rights")
            else:
                prog["done"] += 1
            conn.execute("UPDATE book_hunt_searches SET stage=?, steps_total=?, steps_done=?, updated_at=? WHERE id=?",
                         (prog.get("stage", "provider_search"), prog["total"], prog["done"], db.now(), sid))
            conn.commit()

        def cancelled() -> bool:
            return bool(conn.execute("SELECT cancel_requested FROM book_hunt_searches WHERE id=?", (sid,)).fetchone()[0])

        conn.execute("UPDATE book_hunt_searches SET stage='provider_search', updated_at=? WHERE id=?", (db.now(), sid))
        conn.commit()
        try:
            books, status, merged = asyncio.run(S.run(
                req, contact=eff.contact_email, timeout=eff.book_hunter_provider_timeout_seconds,
                allow_nc=eff.book_hunter_allow_noncommercial, allow_nd=eff.book_hunter_allow_no_derivatives,
                catalogue_path=catalogue.db_file(settings),
                max_file_bytes=min(eff.book_hunter_max_file_bytes, eff.max_upload_bytes),
                google_key=google_key(eff), per_provider=req["results_per_provider"],
                on_step=on_step, cancelled=cancelled, transport=transport or HOOKS["transport"]))
        except S.Cancelled:
            ts = db.now()
            conn.execute("UPDATE book_hunt_searches SET status='cancelled', stage='cancelled', finished_at=?, "
                         "updated_at=? WHERE id=?", (ts, ts, sid))
            conn.commit()
            return get_search(conn, owner, sid)
        except Exception as exc:  # keep the worker alive; record the failure
            ts = db.now()
            conn.execute("UPDATE book_hunt_searches SET status='failed', stage='failed', error_code='internal_error', "
                         "error_message=?, finished_at=?, updated_at=? WHERE id=?",
                         (f"Search failed ({type(exc).__name__})", ts, ts, sid))
            conn.commit()
            return get_search(conn, owner, sid)
        conn.execute("UPDATE book_hunt_searches SET stage='saving_results', updated_at=? WHERE id=?", (db.now(), sid))
        ts = db.now()
        for rank, b in enumerate(books):
            conn.execute(
                "INSERT OR IGNORE INTO book_hunt_results(id,search_id,owner_id,rank,provider,external_id,title,authors_json,"
                "publisher,year,year_num,language,subjects_json,isbns_json,description,landing_url,download_url,"
                "file_format,file_size,license_name,license_url,rights_evidence,availability,download_eligibility,"
                "eligibility_reason,also_found_json,raw_json,created_at,manual_file) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,"
                "?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (db.new_id(), sid, owner, rank, b.provider, b.external_id, b.title, json.dumps(b.authors[:30]),
                 b.publisher, b.year, rights.year_of(b.year), b.language, json.dumps(b.subjects[:30]),
                 json.dumps(b.isbns[:20]), b.description, b.landing_url,
                 b.download_url if b.eligibility == rights.ELIGIBLE else None, b.file_format, b.file_size,
                 b.license_name, b.license_url, b.rights_evidence, b.availability, b.eligibility, b.reason,
                 json.dumps(b.also_found[:20]), json.dumps(b.raw)[:RAW_MAX] if len(json.dumps(b.raw)) <= RAW_MAX else "{}",
                 ts, int(b.manual_file)))
        oks = [s for s in status if s["status"] in ("ok", "partial")]
        errs = [s for s in status if s["status"] in ("error", "partial")]
        final = "failed" if not oks else "partial" if errs else "succeeded"
        msg = None if final != "failed" else "Every catalogue failed: " + "; ".join(
            f"{s['label']}: {s['message']}" for s in status)[:500]
        ts = db.now()
        conn.execute("UPDATE book_hunt_searches SET status=?, stage=?, steps_done=steps_total, provider_status_json=?, "
                     "result_count=?, merged_count=?, error_code=?, error_message=?, finished_at=?, updated_at=? "
                     "WHERE id=?", (final, final, json.dumps(status), len(books), merged,
                                    "all_providers_failed" if final == "failed" else None, msg, ts, ts, sid))
        conn.commit()
        return get_search(conn, owner, sid)
    finally:
        conn.close()


# ---- running downloads --------------------------------------------------------------------------

FileFetcher = Callable[[str, int, frozenset, Callable[[int, int | None], None]], safe_fetch.FetchResult]


def _default_fetcher(url: str, max_bytes: int, hosts: frozenset, on_progress) -> safe_fetch.FetchResult:
    return safe_fetch.fetch_file(url, max_bytes, hosts, on_progress=on_progress, timeout=60.0)


def _recheck(r: dict, eff: Settings, transport) -> tuple[str, str]:
    """Repeat the rights and URL checks right before fetching. Returns (https url, format)."""
    if r["provider"] == "internet_archive":
        book = P.Book(provider="internet_archive", external_id=r["external_id"], title=r["title"],
                      year=r["year"], landing_url=r["landing_url"])
        formats = {r["file_format"]} if r["file_format"] else set()

        async def go() -> P.Book:
            async with httpx.AsyncClient(
                    timeout=eff.book_hunter_provider_timeout_seconds, follow_redirects=True, max_redirects=3,
                    headers={"User-Agent": S.user_agent(eff.contact_email)}, transport=transport) as c:
                return await P.resolve_internet_archive(book, S.Fetcher(c).get, allow_nc=eff.book_hunter_allow_noncommercial,
                                                        formats=formats, max_bytes=eff.book_hunter_max_file_bytes,
                                                        allow_nd=eff.book_hunter_allow_no_derivatives)
        fresh = asyncio.run(go())
        if fresh.eligibility != rights.ELIGIBLE or not fresh.download_url:
            raise files.Rejected("rights_changed", "On re-checking, the item is no longer eligible: " + fresh.reason)
        return fresh.download_url, fresh.file_format or r["file_format"]
    if r["provider"] != "google_books":
        raise files.Rejected("provider_not_downloadable", "This catalogue's files are not fetched by the app")
    url = rights.safe_download_url(r["download_url"], r["provider"])
    if not url:
        raise files.Rejected("url_not_allowed", "The file address is not https on this provider's own hosts")
    return url, r["file_format"]


def library_title(r: dict) -> str:
    """A title short enough for lists: old catalogue titles often carry the whole title page. The
    full title is kept in the source's notes."""
    title = " ".join(r["title"].split())
    if len(title) > 110:
        for sep in (" : ", " ; ", "; ", ": ", " / ", ". "):
            head = title.split(sep)[0].strip()
            if 8 <= len(head) <= 110:
                title = head
                break
        else:
            title = title[:107].rstrip() + "…"
    year = f" ({r['year_num']})" if r["year_num"] and str(r["year_num"]) not in title else ""
    return (title + year)[:300]


def _rights_note(r: dict, sha: str, ts: str, supplied: bool = False) -> str:
    lic = r["license_name"] or "?"
    if r["license_url"]:
        lic += f" <{r['license_url']}>"
    return (f"Book Hunter{' (file supplied by the owner)' if supplied else ''}, {P.LABELS.get(r['provider'], r['provider'])} {r['external_id'][:80]}; licence: {lic[:120]}; "
            f"page: {r['landing_url'][:160]}; fetched {ts[:19]}Z; sha256 {sha}; "
            f"basis: {r['eligibility_reason']}; evidence: {(r['rights_evidence'] or '-')[:300]}")


def _record_source(conn: sqlite3.Connection, owner: str, r: dict, did: str, job: dict, note: str) -> str:
    """After ingestion succeeded: save the book's details on the new source and return its id."""
    sid = job["source_id"]
    if not job["duplicate"]:
        meta = {"author": ", ".join(json.loads(r["authors_json"])[:3])[:200] or None,
                "year": (str(r["year_num"]) if r["year_num"] else None), "language": (r["language"] or None),
                "edition": (r["publisher"] or None), "subject": "other",
                "notes": (note + " | full title: " + r["title"])[:2000]}
        knowledge.set_metadata(conn, owner, sid, {k: v for k, v in meta.items() if v})
    db.audit(conn, owner, "book_hunter.download.done", "book_hunt_download", did,
             {"source_id": sid, "duplicate": bool(job["duplicate"])})
    return sid


def attach_file(conn: sqlite3.Connection, eff: Settings, owner_id: str, result_id: str, filename: str,
                data: bytes) -> dict:
    """Add a file the owner saved themselves (in a browser) for a result whose licence is accepted.
    The file gets the same checks, rights note and library path as a fetched one."""
    r = db.one(conn, "SELECT * FROM book_hunt_results WHERE id=? AND owner_id=?", (result_id, owner_id))
    if not r:
        raise not_found("Result")
    if not (r["manual_file"] or r["download_eligibility"] == rights.ELIGIBLE):
        raise conflict("A file can be added here only when the licence is accepted. For other books use the "
                       "library upload below and state your own right to keep the file.", "licence_not_accepted")
    if r["provider"] == "doab":  # the switches may have changed since the search
        d = rights.evaluate(r["rights_evidence"], allow_nc=eff.book_hunter_allow_noncommercial,
                            allow_nd=eff.book_hunter_allow_no_derivatives)
        if not d.eligible:
            raise conflict(d.reason, "rights_changed")
    suffix = pathlib.PurePath(filename.replace("\\", "/")).suffix.lower()
    fmt = {".pdf": "pdf", ".epub": "epub", ".txt": "txt"}.get(suffix)
    if not fmt:
        raise invalid("Choose a PDF, EPUB or TXT file", "file", "unsupported_format")
    try:
        files.validate(data, fmt, "", min(eff.book_hunter_max_file_bytes, eff.max_upload_bytes))
    except files.Rejected as exc:
        raise invalid(exc.message, "file", exc.code) from exc
    existing = db.one(conn, "SELECT * FROM book_hunt_downloads WHERE owner_id=? AND provider=? AND external_id=?",
                      (owner_id, r["provider"], r["external_id"]))
    if existing and existing["status"] == "succeeded" and not _gone(existing):
        raise conflict("This book is already in the library", "already_added")
    if existing and existing["status"] in ("queued", "running"):
        raise conflict("This book is already being added", "already_running")
    ts, sha = db.now(), hashlib.sha256(data).hexdigest()
    did = existing["id"] if existing else db.new_id()
    note = _rights_note(r, sha, ts, supplied=True)
    job = ingestion.create_upload_job(conn, eff, owner_id, f"book-{did[:8]}{files.SUFFIX[fmt]}", data, library_title(r),
                                      "unreviewed", retain_original=True, rights_note=note,
                                      idempotency_key=f"book-hunter-attach:{did}:{sha[:16]}:{ts}")
    cols = {"search_id": r["search_id"], "result_id": r["id"], "file_format": fmt, "status": "running", "stage": "indexing",
            "bytes_total": len(data), "bytes_received": len(data), "sha256": sha, "manual": 1, "cancel_requested": 0,
            "retryable": None, "ingestion_job_id": job["id"], "source_id": None, "rights_note": note, "error_code": None,
            "error_message": None, "updated_at": ts, "finished_at": None}
    if existing:
        conn.execute(f"UPDATE book_hunt_downloads SET {', '.join(k + '=?' for k in cols)}, attempts=attempts+1 WHERE id=?",
                     (*cols.values(), did))
    else:
        cols |= {"id": did, "owner_id": owner_id, "provider": r["provider"], "external_id": r["external_id"],
                 "attempts": 1, "created_at": ts}
        conn.execute(f"INSERT INTO book_hunt_downloads({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                     tuple(cols.values()))
    db.audit(conn, owner_id, "book_hunter.file.attach", "book_hunt_download", did,
             {"provider": r["provider"], "external_id": r["external_id"], "bytes": len(data)})
    return _dl_public(conn, _dl_row(conn, owner_id, did))


def reconcile(settings: Settings) -> int:
    """Attached files are read by the normal ingestion worker; this closes their download records
    when that job has finished (and passes on a cancel request)."""
    conn = db.connect(settings.db_path)
    try:
        rows = db.rows(conn, "SELECT * FROM book_hunt_downloads WHERE manual=1 AND status='running'")
        closed = 0
        for d in rows:
            job = db.one(conn, "SELECT * FROM ingestion_jobs WHERE id=?", (d["ingestion_job_id"] or "",))
            ts, cols = db.now(), None
            if not job:
                cols = {"status": "failed", "stage": "failed", "error_code": "job_gone", "retryable": 0,
                        "error_message": "The reading job no longer exists; add the file again"}
            elif job["status"] == "succeeded":
                r = db.one(conn, "SELECT * FROM book_hunt_results WHERE id=?", (d["result_id"],))
                sid = _record_source(conn, d["owner_id"], r, d["id"], job, d["rights_note"] or "") if r else job["source_id"]
                cols = {"status": "succeeded", "stage": "done", "source_id": sid}
            elif job["status"] == "cancelled":
                cols = {"status": "cancelled", "stage": "cancelled"}
            elif job["status"] == "failed":
                cols = {"status": "failed", "stage": "failed", "error_code": job["error_code"] or "ingestion_failed",
                        "retryable": 0, "error_message": "Adding to the library failed: " + (job["error_message"] or "")}
            elif d["cancel_requested"] and not job["cancel_requested"]:
                ingestion.cancel(conn, runtime.effective(conn, settings, d["owner_id"]), d["owner_id"], job["id"])
                conn.commit()
            if cols:
                cols |= {"finished_at": ts, "updated_at": ts}
                conn.execute(f"UPDATE book_hunt_downloads SET {', '.join(k + '=?' for k in cols)} WHERE id=?",
                             (*cols.values(), d["id"]))
                conn.commit()
                closed += 1
        return closed
    finally:
        conn.close()


def run_download(settings: Settings, did: str, *, fetcher: FileFetcher | None = None, transport=None) -> dict | None:
    conn = db.connect(settings.db_path)
    try:
        row = _claim(conn, "book_hunt_downloads", did)
        if not row:
            return None
        owner = row["owner_id"]
        conn.execute("UPDATE book_hunt_downloads SET attempts=attempts+1 WHERE id=?", (did,))
        conn.commit()
        eff = runtime.effective(conn, settings, owner)
        r = db.one(conn, "SELECT * FROM book_hunt_results WHERE id=? AND owner_id=?", (row["result_id"], owner))

        def stage(name: str, **cols: Any) -> None:
            sets = ", ".join(["stage=?", "updated_at=?"] + [k + "=?" for k in cols])
            conn.execute(f"UPDATE book_hunt_downloads SET {sets} WHERE id=?", (name, db.now(), *cols.values(), did))
            conn.commit()

        def finish(status: str, **cols: Any) -> dict:
            ts = db.now()
            cols = {"status": status, "stage": cols.pop("stage", status), "finished_at": ts, "updated_at": ts, **cols}
            conn.execute(f"UPDATE book_hunt_downloads SET {', '.join(k + '=?' for k in cols)} WHERE id=?",
                         (*cols.values(), did))
            conn.commit()
            return get_download(conn, owner, did)

        def cancel_flag() -> bool:
            return bool(conn.execute("SELECT cancel_requested FROM book_hunt_downloads WHERE id=?", (did,)).fetchone()[0])

        try:
            if not r or r["download_eligibility"] != rights.ELIGIBLE:
                return finish("skipped", error_code="not_eligible", error_message="The result is not eligible", retryable=0)
            stage("checking_rights")
            url, fmt = _recheck(r, eff, transport or HOOKS["transport"])
            max_bytes = min(eff.book_hunter_max_file_bytes, eff.max_upload_bytes)
            if r["file_size"] and r["file_size"] > max_bytes:
                return finish("failed", error_code="too_large", retryable=0, error_message=(
                    f"The file is {r['file_size'] // 1_000_000} MB; the upload limit is {max_bytes // 1_000_000} MB. "
                    "Raise it in Setup, then queue it again."))
            free = shutil.disk_usage(settings.db_path.parent).free
            if free < (r["file_size"] or max_bytes) * 3 + 200_000_000:
                return finish("failed", error_code="disk_full", retryable=1,
                              error_message="Not enough free space on the data volume for this file")
            if cancel_flag():
                raise _Cancel()
            stage("fetching", bytes_total=r["file_size"], bytes_received=0)
            last = [0.0]

            def progress(got: int, total: int | None) -> None:
                now = time.monotonic()
                if now - last[0] >= 0.5:
                    last[0] = now
                    conn.execute("UPDATE book_hunt_downloads SET bytes_received=?, bytes_total=?, updated_at=? WHERE id=?",
                                 (got, total, db.now(), did))
                    conn.commit()
                    if cancel_flag():
                        raise _Cancel()

            got = (fetcher or HOOKS["file_fetcher"] or _default_fetcher)(url, max_bytes, rights.DOWNLOAD_HOSTS[r["provider"]],
                                                                       progress)
            stage("validating_file", bytes_received=len(got.data), bytes_total=len(got.data))
            files.validate(got.data, fmt, got.content_type, max_bytes)
            sha = hashlib.sha256(got.data).hexdigest()
            note = _rights_note(r, sha, db.now())
            if cancel_flag():
                raise _Cancel()
            stage("ingesting", sha256=sha, rights_note=note)
            attempt = conn.execute("SELECT attempts FROM book_hunt_downloads WHERE id=?", (did,)).fetchone()[0]
            job = ingestion.create_upload_job(
                conn, eff, owner, f"book-{did[:8]}{files.SUFFIX[fmt]}", got.data, library_title(r), "unreviewed",
                retain_original=True, rights_note=note, idempotency_key=f"book-hunter:{did}:{attempt}")
            stage("indexing", ingestion_job_id=job["id"])
            job = ingestion.run_job(settings, job["id"])
            deadline = time.monotonic() + eff.parser_timeout_seconds * 4 + 600
            while job["status"] not in ingestion.TERMINAL and time.monotonic() < deadline:
                if cancel_flag():
                    ingestion.cancel(conn, eff, owner, job["id"])
                    conn.commit()
                time.sleep(1.0)
                job = ingestion.get(conn, owner, job["id"])
            if job["status"] == "cancelled":
                return finish("cancelled")
            if job["status"] != "succeeded":
                return finish("failed", error_code=job.get("error_code") or "ingestion_failed",
                              error_message="Adding to the library failed: " + (job.get("error_message") or job["status"]),
                              retryable=int(bool(job.get("retryable"))))
            return finish("succeeded", stage="done", source_id=_record_source(conn, owner, r, did, job, note))
        except _Cancel:
            conn.rollback()
            return finish("cancelled")
        except files.Rejected as exc:
            conn.rollback()
            return finish("failed", error_code=exc.code, error_message=exc.message, retryable=0)
        except safe_fetch.FetchError as exc:
            conn.rollback()
            return finish("failed", error_code=exc.code, error_message=exc.message, retryable=int(exc.retryable))
        except ApiError as exc:
            conn.rollback()
            return finish("failed", error_code=exc.code, error_message=exc.message, retryable=int(exc.retryable))
        except Exception as exc:
            conn.rollback()
            return finish("failed", error_code="internal_error", retryable=1,
                          error_message=f"Unexpected {type(exc).__name__} while downloading")
    finally:
        conn.close()


# ---- worker -------------------------------------------------------------------------------------

def recover(settings: Settings) -> int:
    """After a restart nothing stays 'running': searches are marked failed (run them again) and
    downloads go back to the queue unless they used up their attempts."""
    conn = db.connect(settings.db_path)
    try:
        ts = db.now()
        n = conn.execute("UPDATE book_hunt_searches SET status='failed', stage='failed', error_code='interrupted', "
                         "error_message='The server restarted during this search; search again', finished_at=?, "
                         "updated_at=? WHERE status='running'", (ts, ts)).rowcount
        n += conn.execute("UPDATE book_hunt_downloads SET status='queued', stage='queued', updated_at=? "
                          "WHERE status='running' AND manual=0 AND attempts < ? AND cancel_requested=0",
                          (ts, MAX_DOWNLOAD_ATTEMPTS)).rowcount
        n += conn.execute("UPDATE book_hunt_downloads SET status=CASE WHEN cancel_requested=1 THEN 'cancelled' "
                          "ELSE 'failed' END, stage=CASE WHEN cancel_requested=1 THEN 'cancelled' ELSE 'failed' END, "
                          "error_code='interrupted', error_message='The server restarted during this download', "
                          "retryable=0, finished_at=?, updated_at=? WHERE status='running' AND manual=0",
                          (ts, ts)).rowcount
        conn.commit()
        return n
    finally:
        conn.close()


def run_pending(settings: Settings, *, transport=None, fetcher: FileFetcher | None = None) -> int:
    """Run queued searches first (they are short), then queued downloads, oldest first."""
    conn = db.connect(settings.db_path)
    try:
        sids = [r[0] for r in conn.execute("SELECT id FROM book_hunt_searches WHERE status='queued' ORDER BY created_at")]
        dids = [r[0] for r in conn.execute("SELECT id FROM book_hunt_downloads WHERE status='queued' ORDER BY created_at")]
    finally:
        conn.close()
    done = reconcile(settings) + catalogue.start_pending(settings)
    for sid in sids:
        run_search(settings, sid, transport)
    for did in dids[:1] if sids else dids:  # a new search goes ahead of a long download queue
        run_download(settings, did, fetcher=fetcher, transport=transport)
    return len(sids) + len(dids) + done


class Worker(threading.Thread):
    """One thread for all Book Hunter work, so only one download runs at a time."""

    def __init__(self, settings: Settings, poll_seconds: float = 1.0) -> None:
        super().__init__(name="trikal-book-hunter", daemon=True)
        self.settings, self.poll_seconds = settings, poll_seconds
        self.stop_event = threading.Event()

    def run(self) -> None:
        # see ingestion.Worker.run: recovery waits out a locked database instead of ending the thread
        if not db.retry_locked(lambda: recover(self.settings), self.stop_event):
            return
        if not db.retry_locked(lambda: catalogue.recover(self.settings), self.stop_event):
            return
        while not self.stop_event.is_set():
            try:
                ran = run_pending(self.settings)
            except Exception:  # each job records its own failure
                ran = 0
            if not ran:
                self.stop_event.wait(self.poll_seconds)

    def stop(self) -> None:
        self.stop_event.set()
