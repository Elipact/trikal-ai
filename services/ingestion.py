"""Ingestion jobs: every upload or URL goes through one recorded, resumable pipeline.

States: queued -> running -> succeeded | failed | cancelled. A failed job says
whether it is retryable; attempts are bounded. Each stage writes a job_steps
row, so a job's history shows where it stopped and why.

Raw bytes are kept on disk (not in the database) only while a job needs them:
- by default the file is deleted as soon as the job succeeds, fails for good,
  or is cancelled;
- if the uploader ticks "retain original" (asserting they have the right to
  keep it), the file stays and is linked to the source version; it is deleted
  with the source.
Files live under <database folder>/objects/<owner>/<sha256>, unencrypted.

Stages: validate -> acquire (URL only) -> extract -> chunk -> index -> publish.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sqlite3
import threading
from typing import Callable

from core import db
from core.config import Settings
from core.errors import ApiError, conflict, invalid, not_found

from . import knowledge, safe_fetch

TERMINAL = ("succeeded", "failed", "cancelled")
Fetcher = Callable[[str, int], safe_fetch.FetchResult]


class _Cancelled(Exception):
    pass


# ---- object storage -------------------------------------------------------

def _objects_dir(settings: Settings) -> pathlib.Path:
    return settings.db_path.parent / "objects"


def _blob_path(settings: Settings, storage_key: str) -> pathlib.Path:
    root = _objects_dir(settings).resolve()
    path = (root / storage_key).resolve()
    if root not in path.parents:  # storage keys are generated here, but never trust a path
        raise ApiError(500, "bad_storage_key", "Invalid storage key")
    return path


def _put_object(conn: sqlite3.Connection, settings: Settings, owner_id: str, data: bytes,
                media_type: str | None, rights_note: str | None) -> str:
    digest = hashlib.sha256(data).hexdigest()
    existing = db.one(conn, "SELECT id, storage_key FROM objects WHERE owner_id=? AND sha256=?",
                      (owner_id, digest))
    if existing:
        path = _blob_path(settings, existing["storage_key"])
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return existing["id"]
    oid, key = db.new_id(), f"{owner_id}/{digest}"
    path = _blob_path(settings, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    # Two uploads of the same bytes can race past the check above; the unique (owner, sha256) index then keeps
    # one row, and the other request uses it instead of failing.
    conn.execute("INSERT OR IGNORE INTO objects(id,owner_id,sha256,byte_length,media_type,storage_key,retention,"
                 "rights_note,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                 (oid, owner_id, digest, len(data), media_type, key, "temporary", rights_note, db.now()))
    return db.one(conn, "SELECT id FROM objects WHERE owner_id=? AND sha256=?", (owner_id, digest))["id"]


def _drop_object(conn: sqlite3.Connection, settings: Settings, object_id: str | None,
                 only_temporary: bool = True) -> None:
    if not object_id:
        return
    o = db.one(conn, "SELECT storage_key, retention FROM objects WHERE id=?", (object_id,))
    if not o or (only_temporary and o["retention"] != "temporary"):
        return
    in_use = conn.execute(
        "SELECT COUNT(*) FROM ingestion_jobs WHERE object_id=? AND status IN ('queued','running')",
        (object_id,)).fetchone()[0]
    if in_use:
        return  # another unfinished job still needs these bytes
    _blob_path(settings, o["storage_key"]).unlink(missing_ok=True)
    conn.execute("DELETE FROM objects WHERE id=?", (object_id,))


def delete_objects(conn: sqlite3.Connection, settings: Settings, object_ids: list[str]) -> None:
    """Remove retained originals (called when their source is deleted)."""
    for oid in object_ids:
        _drop_object(conn, settings, oid, only_temporary=False)


def original_path(conn: sqlite3.Connection, settings: Settings, owner_id: str, source_id: str) -> tuple:
    row = db.one(conn, """
        SELECT o.storage_key, o.media_type, v.filename FROM source_versions v
        JOIN sources s ON s.id=v.source_id JOIN objects o ON o.id=v.object_id
        WHERE s.id=? AND s.owner_id=? AND o.retention='retained'
        ORDER BY v.version_no DESC LIMIT 1""", (source_id, owner_id))
    if not row:
        raise not_found("Retained original for this source")
    return _blob_path(settings, row["storage_key"]), row["filename"] or "original", row["media_type"]


# ---- job records ----------------------------------------------------------

def _public(job: dict, steps: list[dict] | None = None) -> dict:
    out = {k: job[k] for k in (
        "id", "kind", "status", "stage", "title", "classification", "filename", "url",
        "target_source_id", "source_id", "source_version_id", "attempts", "max_attempts",
        "error_code", "error_message", "created_at", "updated_at", "finished_at")}
    out["duplicate"] = bool(job["duplicate"])
    out["retain_original"] = bool(job["retain_original"])
    out["retryable"] = None if job["retryable"] is None else bool(job["retryable"])
    out["cancel_requested"] = bool(job["cancel_requested"])
    out["coverage"] = json.loads(job["coverage"]) if job["coverage"] else None
    out["can_retry"] = (job["status"] == "failed" and bool(job["retryable"])
                        and job["attempts"] < job["max_attempts"])
    if steps is not None:
        for s in steps:
            s["detail"] = json.loads(s["detail"])
        out["steps"] = steps
    return out


def _owned(conn: sqlite3.Connection, owner_id: str, job_id: str) -> dict:
    job = db.one(conn, "SELECT * FROM ingestion_jobs WHERE id=? AND owner_id=?", (job_id, owner_id))
    if not job:
        raise not_found("Ingestion job")
    return job


def get(conn: sqlite3.Connection, owner_id: str, job_id: str) -> dict:
    job = _owned(conn, owner_id, job_id)
    steps = db.rows(conn, "SELECT attempt, stage, status, detail, at FROM job_steps WHERE job_id=? ORDER BY id",
                    (job_id,))
    return _public(job, steps)


def list_jobs(conn: sqlite3.Connection, owner_id: str, limit: int = 50) -> list[dict]:
    return [_public(j) for j in db.rows(
        conn, "SELECT * FROM ingestion_jobs WHERE owner_id=? ORDER BY created_at DESC LIMIT ?",
        (owner_id, max(1, min(limit, 200))))]


def page_jobs(conn: sqlite3.Connection, owner_id: str, page_size: int, cursor: str | None) -> dict:
    from core import paging
    out = paging.page(conn, "SELECT * FROM ingestion_jobs WHERE owner_id=?", (owner_id,), "created_at", "id",
                      page_size, cursor)
    out["items"] = [_public(j) for j in out["items"]]
    return out


def _existing_for_key(conn: sqlite3.Connection, owner_id: str, key: str | None) -> dict | None:
    if not key:
        return None
    if len(key) > 200:
        raise invalid("Idempotency-Key is too long", "Idempotency-Key")
    job = db.one(conn, "SELECT * FROM ingestion_jobs WHERE owner_id=? AND idempotency_key=?", (owner_id, key))
    return _public(job) | {"idempotent_replay": True} if job else None


def _insert_job(conn, owner_id, kind, title, classification, *, filename=None, url=None, object_id=None,
                target_source_id=None, retain_original=False, rights_note=None, key=None) -> dict:
    jid, ts = db.new_id(), db.now()
    try:
        conn.execute(
            "INSERT INTO ingestion_jobs(id,owner_id,kind,status,title,classification,filename,url,object_id,"
            "target_source_id,retain_original,rights_note,idempotency_key,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (jid, owner_id, kind, "queued", title.strip(), classification, filename, url, object_id,
             target_source_id, int(retain_original), rights_note, key, ts, ts))
    except sqlite3.IntegrityError:
        replay = _existing_for_key(conn, owner_id, key) if key else None
        if replay:   # a concurrent request with the same Idempotency-Key created the job first
            return replay
        raise
    db.audit(conn, owner_id, "job.create", "ingestion_job", jid, {"kind": kind})
    return _public(_owned(conn, owner_id, jid))


def create_upload_job(conn: sqlite3.Connection, settings: Settings, owner_id: str, filename: str,
                      data: bytes, title: str, classification: str, *, retain_original: bool = False,
                      rights_note: str | None = None, target_source_id: str | None = None,
                      idempotency_key: str | None = None) -> dict:
    replay = _existing_for_key(conn, owner_id, idempotency_key)
    if replay:
        return replay
    knowledge.validate_metadata(title, classification)
    knowledge.validate_size(data, settings.max_upload_bytes)
    if retain_original and not (rights_note or "").strip():
        raise invalid("State briefly why you may keep this file (e.g. 'my own notes', 'public domain')",
                      "rights_note", "rights_note_required")
    if target_source_id and not db.one(conn, "SELECT 1 AS x FROM sources WHERE id=? AND owner_id=?",
                                       (target_source_id, owner_id)):
        raise not_found("Source")
    name = knowledge.safe_filename(filename)
    oid = _put_object(conn, settings, owner_id, data, None, (rights_note or "").strip()[:500] or None)
    return _insert_job(conn, owner_id, "upload", title, classification, filename=name, object_id=oid,
                       target_source_id=target_source_id, retain_original=retain_original,
                       rights_note=(rights_note or "").strip()[:500] or None, key=idempotency_key)


def create_url_job(conn: sqlite3.Connection, settings: Settings, owner_id: str, url: str, title: str,
                   classification: str, idempotency_key: str | None = None) -> dict:
    if not settings.enable_url_ingestion:
        raise ApiError(403, "feature_disabled",
                       "URL ingestion is switched off. Set ENABLE_URL_INGESTION=true to allow this "
                       "server to fetch pages from the internet.")
    replay = _existing_for_key(conn, owner_id, idempotency_key)
    if replay:
        return replay
    knowledge.validate_metadata(title, classification)
    try:
        target = safe_fetch.parse_url(url)
    except safe_fetch.FetchError as exc:
        raise invalid(exc.message, "url", exc.code) from exc
    return _insert_job(conn, owner_id, "url", title, classification, url=target.url, key=idempotency_key)


def retry(conn: sqlite3.Connection, owner_id: str, job_id: str) -> dict:
    job = _owned(conn, owner_id, job_id)
    if job["status"] != "failed":
        raise conflict(f"Only failed jobs can be retried; this job is {job['status']}", "not_failed")
    if not job["retryable"]:
        raise conflict("This failure is permanent for this input; retrying would fail the same way",
                       "not_retryable")
    if job["attempts"] >= job["max_attempts"]:
        raise conflict("Retry limit reached", "retry_limit")
    if job["kind"] == "upload" and not job["object_id"]:
        raise conflict("The uploaded bytes are no longer stored; upload the file again", "bytes_gone")
    conn.execute("UPDATE ingestion_jobs SET status='queued', stage='received', error_code=NULL, "
                 "error_message=NULL, retryable=NULL, finished_at=NULL, updated_at=? WHERE id=?",
                 (db.now(), job_id))
    return _public(_owned(conn, owner_id, job_id))


def cancel(conn: sqlite3.Connection, settings: Settings, owner_id: str, job_id: str) -> dict:
    job = _owned(conn, owner_id, job_id)
    if job["status"] in TERMINAL and not (job["status"] == "failed" and job["object_id"]):
        raise conflict(f"This job is already {job['status']}", "already_finished")
    if job["status"] == "running":
        conn.execute("UPDATE ingestion_jobs SET cancel_requested=1, updated_at=? WHERE id=?", (db.now(), job_id))
    else:  # queued, or failed-but-retryable: release the stored bytes and close it
        ts = db.now()
        conn.execute("UPDATE ingestion_jobs SET status='cancelled', finished_at=?, updated_at=?, object_id=NULL "
                     "WHERE id=?", (ts, ts, job_id))
        _drop_object(conn, settings, job["object_id"])
    return _public(_owned(conn, owner_id, job_id))


def delete_job(conn: sqlite3.Connection, settings: Settings, owner_id: str, job_id: str) -> dict:
    """Remove a finished job's record (and any bytes it still holds). The source it produced stays."""
    job = _owned(conn, owner_id, job_id)
    if job["status"] not in TERMINAL:
        raise conflict("Cancel the job before deleting its record", "still_active")
    conn.execute("DELETE FROM ingestion_jobs WHERE id=?", (job_id,))
    _drop_object(conn, settings, job["object_id"])
    return {"deleted": job_id}


# ---- the pipeline ---------------------------------------------------------

def _default_fetcher(settings: Settings) -> Fetcher:
    return lambda url, max_bytes: safe_fetch.fetch(url, max_bytes)


def run_job(settings: Settings, job_id: str, fetcher: Fetcher | None = None) -> dict:
    """Run one queued job to a terminal state. Safe to call from a worker thread or inline."""
    conn = db.connect(settings.db_path)
    try:
        from services import runtime          # the owner's Setup-tab switches (media, URL, size)
        settings = runtime.effective(conn, settings)
        claimed = conn.execute(
            "UPDATE ingestion_jobs SET status='running', attempts=attempts+1, updated_at=? "
            "WHERE id=? AND status='queued'", (db.now(), job_id)).rowcount
        conn.commit()
        job = db.one(conn, "SELECT * FROM ingestion_jobs WHERE id=?", (job_id,))
        if not job:
            raise not_found("Ingestion job")
        if not claimed:
            return _public(job)  # someone else is running it, or it is finished
        owner, attempt = job["owner_id"], job["attempts"]

        def step(stage: str, status: str = "ok", **detail) -> None:
            conn.execute("INSERT INTO job_steps(job_id,attempt,stage,status,detail,at) VALUES(?,?,?,?,?,?)",
                         (job_id, attempt, stage, status, json.dumps(detail), db.now()))
            conn.execute("UPDATE ingestion_jobs SET stage=?, updated_at=? WHERE id=?", (stage, db.now(), job_id))
            conn.commit()

        def check_cancel() -> None:
            if conn.execute("SELECT cancel_requested FROM ingestion_jobs WHERE id=?", (job_id,)).fetchone()[0]:
                raise _Cancelled()

        def finish(status: str, **cols) -> None:
            ts = db.now()
            cols = {"status": status, "finished_at": ts, "updated_at": ts, **cols}
            conn.execute(f"UPDATE ingestion_jobs SET {', '.join(k + '=?' for k in cols)} WHERE id=?",
                         (*cols.values(), job_id))
            conn.commit()

        object_id, filename, origin_url = job["object_id"], job["filename"], None
        stage = "validate"
        try:
            if job["kind"] == "upload":
                o = db.one(conn, "SELECT storage_key FROM objects WHERE id=?", (object_id or "",))
                path = _blob_path(settings, o["storage_key"]) if o else None
                if not path or not path.exists():
                    raise ApiError(409, "bytes_gone", "The uploaded bytes are no longer stored")
                data = path.read_bytes()
                step("validate", bytes=len(data))
            else:
                step("validate", url=job["url"])
                stage = "acquire"
                result = (fetcher or _default_fetcher(settings))(job["url"], settings.max_upload_bytes)
                data, origin_url = result.data, result.final_url
                stem = pathlib.PurePosixPath(result.final_url.split("?")[0]).stem or "page"
                filename = knowledge.safe_filename(stem + result.suffix)
                object_id = _put_object(conn, settings, owner, data, result.content_type, None)
                conn.execute("UPDATE ingestion_jobs SET object_id=?, filename=? WHERE id=?",
                             (object_id, filename, job_id))
                step("acquire", bytes=len(data), content_type=result.content_type, hops=len(result.hops))
            check_cancel()

            stage = "extract"
            from services import ocr
            suffix = pathlib.PurePosixPath(filename).suffix.lower()
            ocr_read: list = []
            if suffix in ocr.IMAGE_SUFFIXES:
                if not ocr.available():
                    raise ApiError(422, "ocr_missing", "Images need OCR, which is not installed on this server")
                sections = [("image (OCR)", ocr.read_image(data))]
                ocr_read = ["image"]
            else:
                sections = knowledge.extract_isolated(filename, data, settings.parser_timeout_seconds,
                                                      settings.enable_media)
            step("extract", sections=len(sections))
            if suffix == ".pdf" and ocr.available():
                scans = ocr.scanned_pages(sections)
                if scans:
                    stage = "ocr"
                    check_cancel()
                    texts = ocr.read_pdf_pages(data, scans)
                    ocr_read = [n for n in scans if (texts.get(n) or "").strip()]
                    sections = [(f"{loc} (OCR)", texts[int(loc[5:])]) if loc.startswith("page ") and loc[5:].isdigit()
                                and int(loc[5:]) in ocr_read else (loc, t) for loc, t in sections]
                    step("ocr", pages=len(scans), read=len(ocr_read), languages=ocr.lang_arg())
            stage = "chunk"
            chunks, coverage = knowledge.chunk(sections)
            coverage["ocr"] = (f"read {len(ocr_read)} scanned page(s) or image(s) by OCR ({ocr.lang_arg()}); "
                               "check that text against the book" if ocr_read else
                               "available, not needed" if ocr.available() else "not installed")
            step("chunk", **{k: coverage[k] for k in ("chunks", "characters_extracted", "sections_with_text")})
            check_cancel()

            stage = "index"
            keep = bool(job["retain_original"])
            stored = knowledge.store(
                conn, owner, title=job["title"], classification=job["classification"], filename=filename,
                digest=hashlib.sha256(data).hexdigest(), byte_length=len(data), chunks=chunks,
                coverage=coverage, target_source_id=job["target_source_id"], origin_url=origin_url,
                object_id=object_id if keep else None)
            step("index", duplicate=stored["duplicate"])

            stage = "publish"
            if keep and not stored["duplicate"]:
                conn.execute("UPDATE objects SET retention='retained' WHERE id=?", (object_id,))
            else:
                conn.execute("UPDATE ingestion_jobs SET object_id=NULL WHERE id=?", (job_id,))
                _drop_object(conn, settings, object_id)
            step("publish", raw_file_retained=keep and not stored["duplicate"])
            finish("succeeded", stage="published", source_id=stored["id"],
                   source_version_id=stored.get("version_id"), duplicate=int(stored["duplicate"]),
                   coverage=json.dumps(coverage))
        except _Cancelled:
            conn.rollback()
            step(stage, "skipped", reason="cancelled by owner")
            conn.execute("UPDATE ingestion_jobs SET object_id=NULL WHERE id=?", (job_id,))
            _drop_object(conn, settings, object_id)
            finish("cancelled")
        except (ApiError, safe_fetch.FetchError) as exc:
            conn.rollback()
            retryable = bool(getattr(exc, "retryable", False))
            step(stage, "failed", code=exc.code)
            if not retryable:  # permanent for this input: do not keep the bytes around
                conn.execute("UPDATE ingestion_jobs SET object_id=NULL WHERE id=?", (job_id,))
                _drop_object(conn, settings, object_id)
            finish("failed", error_code=exc.code, error_message=exc.message, retryable=int(retryable))
        except Exception as exc:  # unexpected: keep the bytes so a retry is possible
            conn.rollback()
            step(stage, "failed", code="internal_error")
            finish("failed", error_code="internal_error",
                   error_message=f"Unexpected {type(exc).__name__} during {stage}", retryable=1)
        return get(conn, owner, job_id)
    finally:
        conn.close()


def recover_interrupted(settings: Settings) -> int:
    """Jobs left 'running' by a stopped server go back to the queue (or fail at the retry limit)."""
    conn = db.connect(settings.db_path)
    try:
        ts = db.now()
        n = conn.execute("UPDATE ingestion_jobs SET status='queued', updated_at=? "
                         "WHERE status='running' AND attempts < max_attempts", (ts,)).rowcount
        conn.execute("UPDATE ingestion_jobs SET status='failed', error_code='interrupted', "
                     "error_message='Server stopped while this job was running', retryable=0, "
                     "finished_at=?, updated_at=? WHERE status='running'", (ts, ts))
        conn.commit()
        return n
    finally:
        conn.close()


def run_pending(settings: Settings, fetcher: Fetcher | None = None) -> int:
    """Run every queued job once, oldest first. Returns how many were run."""
    conn = db.connect(settings.db_path)
    try:
        ids = [r[0] for r in conn.execute(
            "SELECT id FROM ingestion_jobs WHERE status='queued' ORDER BY created_at")]
    finally:
        conn.close()
    for jid in ids:
        run_job(settings, jid, fetcher)
    return len(ids)


class Worker(threading.Thread):
    """One background thread that drains the queue. Started only when ENABLE_WORKER is on."""

    def __init__(self, settings: Settings, poll_seconds: float = 1.0) -> None:
        super().__init__(name="trikal-ingestion-worker", daemon=True)
        self.settings, self.poll_seconds = settings, poll_seconds
        self.stop_event = threading.Event()

    def run(self) -> None:
        # At start-up another process may still hold the database (a redeploy overlaps the old container); a
        # failed recovery used to end this thread, leaving every queued job waiting for ever.
        if not db.retry_locked(lambda: recover_interrupted(self.settings), self.stop_event):
            return
        while not self.stop_event.is_set():
            try:
                ran = run_pending(self.settings)
            except Exception:  # the worker must not die; the job itself records its failure
                ran = 0
            if not ran:
                self.stop_event.wait(self.poll_seconds)

    def stop(self) -> None:
        self.stop_event.set()
