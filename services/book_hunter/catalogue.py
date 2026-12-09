"""DOAB's public book list, kept on this machine and searched locally.

DOAB (Directory of Open Access Books) refuses programs on its search API and website, but it
publishes its whole list as a CC0 metadata file. That file is downloaded on the owner's request,
turned into a small SQLite search index next to the main database, and searched from there. The
index is public reference data: it is not part of backups and can be rebuilt at any time.

The file gives each book's licence and where its file lives. The files themselves sit behind a
"not a bot" check on OAPEN and publisher sites, so this app never fetches them; the owner saves a
file in their browser and attaches it to the result (see jobs.attach_file).
"""
from __future__ import annotations

import csv
import os
import pathlib
import re
import sqlite3
import threading
import time
from typing import Any, Callable

from core import db
from core.config import Settings
from core.errors import ApiError, conflict
from services import runtime, safe_fetch

NAME = "doab"
SOURCE_URL = "https://memo.doabooks.org/file/oapen/DOAB.csv"
HOSTS = frozenset({"memo.doabooks.org"})
TERMINAL = ("succeeded", "failed", "cancelled")
NEEDED = ("id", "BITSTREAM_Download_URL", "BITSTREAM_License", "dc.contributor.author", "dc.date.issued",
          "dc.identifier.uri", "dc.language", "dc.subject.other", "dc.title", "dc.type")
MIN_FREE_BYTES = 500_000_000
HOOKS: dict[str, Any] = {"fetcher": None}
_thread: threading.Thread | None = None
_thread_lock = threading.Lock()

csv.field_size_limit(20_000_000)  # abstracts are long

SCHEMA = """
CREATE TABLE books(
  rowid INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, title TEXT NOT NULL, authors TEXT NOT NULL, publisher TEXT,
  year TEXT, year_num INTEGER, language TEXT, subjects TEXT NOT NULL, isbns TEXT NOT NULL, licence TEXT,
  file_urls TEXT, landing_url TEXT, abstract TEXT, doi TEXT);
CREATE VIRTUAL TABLE books_fts USING fts5(title, authors, subjects, publisher, abstract, content='books',
  content_rowid='rowid', tokenize='unicode61 remove_diacritics 2');
CREATE INDEX books_year ON books(year_num);
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class Missing(Exception):
    """The list has not been downloaded yet."""


class BadFile(Exception):
    pass


class _Cancel(Exception):
    pass


def folder(settings: Settings) -> pathlib.Path:
    return settings.db_path.parent / "catalogues"


def db_file(settings: Settings) -> pathlib.Path:
    return folder(settings) / "doab.sqlite3"


# ---- building the index ---------------------------------------------------------------------------

def _clean(v: str | None, n: int) -> str:
    """One line of plain text: DOAB titles and abstracts sometimes carry <i>…</i> style tags."""
    return re.sub(r"\s+", " ", re.sub(r"</?[A-Za-z][^<>]{0,40}>", "", v or "")).strip()[:n]


def build(csv_path: pathlib.Path, out_path: pathlib.Path, *, fetched_at: str,
          on_rows: Callable[[int], None] | None = None) -> dict:
    """Read DOAB's CSV and write the search index. The old index is replaced only at the very end."""
    tmp = out_path.with_name(out_path.name + ".new")
    tmp.unlink(missing_ok=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(tmp)
    books = chapters = rows = 0
    try:
        con.executescript(SCHEMA)
        with open(csv_path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if not set(NEEDED) <= set(reader.fieldnames or []):
                raise BadFile("The file does not have DOAB's columns")
            batch: list[tuple] = []

            def flush() -> None:
                con.executemany("INSERT OR IGNORE INTO books(id,title,authors,publisher,year,year_num,language,subjects,"
                                "isbns,licence,file_urls,landing_url,abstract,doi) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", batch)
                batch.clear()
            for rows, row in enumerate(reader, 1):
                if (row.get("dc.type") or "").strip().lower() != "book":
                    chapters += 1
                else:
                    title = _clean(row.get("dc.title"), 400)
                    bid = _clean(row.get("id"), 100)
                    if title and bid:
                        sub = _clean(row.get("dc.title.alternative"), 200)
                        year = _clean(row.get("dc.date.issued"), 20)
                        m = re.search(r"(1[0-9]{3}|20[0-9]{2})", year)
                        isbns = ";".join(x for x in re.split(r"[;|,\s]+", (row.get("oapen.relation.isbn") or "") + ";" +
                                                             (row.get("BITSTREAM_ISBN") or "")) if x)
                        batch.append((bid, title + (" : " + sub if sub else ""),
                                      _clean(row.get("dc.contributor.author") or row.get("dc.contributor.editor"), 600),
                                      _clean(row.get("oapen.relation.isPublishedBy_publisher.name") or row.get("oapen.imprint"), 200),
                                      year, int(m.group(1)) if m else None, _clean(row.get("dc.language"), 60),
                                      _clean(row.get("dc.subject.other"), 1000), isbns[:400],
                                      _clean(row.get("BITSTREAM_License"), 300), _clean(row.get("BITSTREAM_Download_URL"), 1500),
                                      _clean(row.get("dc.identifier.uri"), 300), _clean(row.get("dc.description.abstract"), 700),
                                      _clean(row.get("oapen.identifier.doi"), 200)))
                        books += 1
                if len(batch) >= 2000:
                    flush()
                    if on_rows:
                        on_rows(rows)
            flush()
        if not books:
            raise BadFile("The file lists no books")
        con.execute("INSERT INTO books_fts(books_fts) VALUES('rebuild')")
        stored = con.execute("SELECT COUNT(*) FROM books").fetchone()[0]
        con.executemany("INSERT INTO meta VALUES(?,?)", [("fetched_at", fetched_at), ("source_url", SOURCE_URL),
                                                         ("books", str(stored)), ("chapters_skipped", str(chapters)),
                                                         ("rows", str(rows))])
        con.commit()
    except BaseException:
        con.close()
        tmp.unlink(missing_ok=True)
        raise
    con.close()
    for attempt in range(20):  # on Windows a search may hold the old file open for a moment
        try:
            os.replace(tmp, out_path)
            break
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.25)
    return {"books": stored, "chapters_skipped": chapters, "rows": rows}


def _open(path: pathlib.Path) -> sqlite3.Connection:
    if not path.exists():
        raise Missing()
    con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def info(settings: Settings) -> dict:
    path = db_file(settings)
    try:
        con = _open(path)
    except Missing:
        return {"name": NAME, "available": False, "books": 0, "fetched_at": None, "source_url": SOURCE_URL,
                "licence": "CC0 (metadata)"}
    try:
        meta = {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM meta")}
    except sqlite3.Error:
        meta = {}
    finally:
        con.close()
    return {"name": NAME, "available": bool(meta), "books": int(meta.get("books", 0)), "fetched_at": meta.get("fetched_at"),
            "chapters_skipped": int(meta.get("chapters_skipped", 0)), "source_url": SOURCE_URL,
            "licence": "CC0 (metadata)", "file_bytes": path.stat().st_size}


# ---- searching ------------------------------------------------------------------------------------

def _tokens(text: str | None) -> list[str]:
    return [t for t in re.findall(r"[^\W_]+", (text or "").lower(), flags=re.UNICODE) if len(t) > 1][:10]


def _expression(q, loose: bool = False) -> str | None:
    """An FTS5 expression from the owner's words. Every word is a quoted token, never syntax.
    Strict: every word must occur. Loose (three or more free words): any two of them must occur."""
    parts = []
    for column, value in (("title", q.title), ("authors", q.author), ("subjects", q.subject), ("publisher", q.publisher)):
        toks = _tokens(value)
        if toks:
            parts.append(column + ": (" + " AND ".join(f'"{t}"' for t in toks) + ")")
    toks = _tokens(q.text)
    if loose:
        if len(toks) < 3:
            return None
        parts.append("(" + " OR ".join(f'("{x}" AND "{y}")' for i, x in enumerate(toks) for y in toks[i + 1:]) + ")")
    elif toks:
        parts.append("(" + " AND ".join(f'"{t}"' for t in toks) + ")")
    return " AND ".join(parts) or None


def search(path: pathlib.Path, q, limit: int, language_code: str | None = None) -> list[dict]:
    """Books matching the query, best first. Raises Missing if the list was never downloaded."""
    con = _open(path)
    try:
        filters, args = [], []
        if language_code:
            filters.append("b.language LIKE ?")
            args.append(f"%{language_code}%")
        if q.year_from:
            filters.append("b.year_num >= ?")
            args.append(q.year_from)
        if q.year_to:
            filters.append("b.year_num <= ?")
            args.append(q.year_to)
        isbn = re.sub(r"[^0-9Xx]", "", q.isbn or "")
        if isbn:
            filters.append("b.isbns LIKE ?")
            args.append(f"%{isbn}%")
        extra = "".join(" AND " + f for f in filters)
        strict = _expression(q)
        if not strict:
            if not isbn:
                return []
            return [dict(r) for r in con.execute("SELECT b.* FROM books b WHERE 1=1" + extra + " LIMIT ?", (*args, limit))]
        sql = ("SELECT b.*, bm25(books_fts, 10.0, 5.0, 3.0, 1.0, 1.0) AS score FROM books_fts JOIN books b "
               "ON b.rowid = books_fts.rowid WHERE books_fts MATCH ?" + extra + " ORDER BY score LIMIT ?")
        out = [dict(r) for r in con.execute(sql, (strict, *args, limit))]
        loose = _expression(q, loose=True)
        if len(out) < min(limit, 5) and loose:  # few exact matches: add books that share at least two of the words
            seen = {r["id"] for r in out}
            out += [dict(r) for r in con.execute(sql, (loose, *args, limit)) if r["id"] not in seen][: limit - len(out)]
        return out
    finally:
        con.close()


# ---- refresh jobs -----------------------------------------------------------------------------------

def _public(row: dict) -> dict:
    total = row["bytes_total"]
    pct = (100 if row["status"] == "succeeded" else
           round(70 * row["bytes_received"] / total) if total and row["stage"] == "fetching" else None)
    return {k: row[k] for k in ("id", "catalogue", "status", "stage", "bytes_received", "bytes_total", "rows_read", "books",
                                "error_code", "error_message", "created_at", "updated_at", "finished_at")} | {
        "progress_percent": pct, "cancel_requested": bool(row["cancel_requested"])}


def latest(conn: sqlite3.Connection, owner_id: str) -> dict | None:
    row = db.one(conn, "SELECT * FROM book_catalogue_refreshes WHERE owner_id=? AND catalogue=? ORDER BY created_at DESC "
                       "LIMIT 1", (owner_id, NAME))
    return _public(row) if row else None


def status(conn: sqlite3.Connection, owner_id: str, settings: Settings) -> dict:
    return info(settings) | {"refresh": latest(conn, owner_id),
                             "files": "OAPEN and publisher sites give book files to people in a browser, not to "
                                      "programs. Save the file yourself and attach it to the result."}


def request_refresh(conn: sqlite3.Connection, owner_id: str) -> dict:
    active = db.one(conn, "SELECT * FROM book_catalogue_refreshes WHERE owner_id=? AND catalogue=? AND status IN "
                          "('queued','running')", (owner_id, NAME))
    if active:
        return _public(active) | {"already_running": True}
    rid, ts = db.new_id(), db.now()
    conn.execute("INSERT INTO book_catalogue_refreshes(id,owner_id,catalogue,status,stage,created_at,updated_at) "
                 "VALUES(?,?,?,?,?,?,?)", (rid, owner_id, NAME, "queued", "queued", ts, ts))
    db.audit(conn, owner_id, "book_hunter.catalogue.refresh", "book_catalogue", NAME, {"source": SOURCE_URL})
    return latest(conn, owner_id)


def cancel_refresh(conn: sqlite3.Connection, owner_id: str) -> dict:
    row = db.one(conn, "SELECT * FROM book_catalogue_refreshes WHERE owner_id=? AND catalogue=? AND status IN "
                       "('queued','running')", (owner_id, NAME))
    if not row:
        raise conflict("No list download is running", "not_running")
    ts = db.now()
    if row["status"] == "queued":
        conn.execute("UPDATE book_catalogue_refreshes SET status='cancelled', stage='cancelled', finished_at=?, "
                     "updated_at=? WHERE id=?", (ts, ts, row["id"]))
    else:
        conn.execute("UPDATE book_catalogue_refreshes SET cancel_requested=1, updated_at=? WHERE id=?", (ts, row["id"]))
    return latest(conn, owner_id)


Fetcher = Callable[[str, int, frozenset, Callable[[bytes], None], Callable[[int, int | None], None]], str]


def _default_fetcher(url: str, max_bytes: int, hosts: frozenset, sink, on_progress) -> str:
    return safe_fetch.fetch_file(url, max_bytes, hosts, sink=sink, on_progress=on_progress, timeout=60.0).content_type


def run_refresh(settings: Settings, rid: str, fetcher: Fetcher | None = None) -> dict | None:
    """Download the list and rebuild the index. The previous index stays in use until the new one is complete."""
    conn = db.connect(settings.db_path)
    part = folder(settings) / "doab.csv.part"
    try:
        n = conn.execute("UPDATE book_catalogue_refreshes SET status='running', stage='fetching', updated_at=? "
                         "WHERE id=? AND status='queued'", (db.now(), rid)).rowcount
        conn.commit()
        if not n:
            return None
        row = db.one(conn, "SELECT * FROM book_catalogue_refreshes WHERE id=?", (rid,))
        owner = row["owner_id"]
        eff = runtime.effective(conn, settings, owner)

        def update(**cols: Any) -> None:
            cols["updated_at"] = db.now()
            conn.execute(f"UPDATE book_catalogue_refreshes SET {', '.join(k + '=?' for k in cols)} WHERE id=?",
                         (*cols.values(), rid))
            conn.commit()

        def finish(state: str, **cols: Any) -> dict:
            update(status=state, stage=state, finished_at=db.now(), **cols)
            return latest(conn, owner)

        def cancelled() -> bool:
            return bool(conn.execute("SELECT cancel_requested FROM book_catalogue_refreshes WHERE id=?", (rid,)).fetchone()[0])

        try:
            folder(settings).mkdir(parents=True, exist_ok=True)
            import shutil
            if shutil.disk_usage(folder(settings)).free < MIN_FREE_BYTES:
                return finish("failed", error_code="disk_full", error_message="Not enough free space for the book list")
            last = [0.0]
            with open(part, "wb") as out:
                def progress(got: int, total: int | None) -> None:
                    now = time.monotonic()
                    if now - last[0] >= 0.5:
                        last[0] = now
                        update(bytes_received=got, bytes_total=total)
                        if cancelled():
                            raise _Cancel()
                ctype = (fetcher or HOOKS["fetcher"] or _default_fetcher)(
                    SOURCE_URL, eff.book_hunter_catalogue_max_bytes, HOSTS, out.write, progress)
            size = part.stat().st_size
            if ctype and ctype not in ("text/csv", "text/plain", "application/octet-stream", "application/csv"):
                return finish("failed", error_code="content_type_mismatch",
                              error_message=f"The server sent {ctype}, not the list (often a block or error page)")
            update(stage="building", bytes_received=size, bytes_total=size)

            def on_rows(n: int) -> None:
                update(rows_read=n)
                if cancelled():
                    raise _Cancel()
            counts = build(part, db_file(settings), fetched_at=db.now(), on_rows=on_rows)
            from . import search as S
            S.clear_cache()
            db.audit(conn, owner, "book_hunter.catalogue.done", "book_catalogue", NAME, {"books": counts["books"]})
            conn.commit()
            return finish("succeeded", books=counts["books"], rows_read=counts["rows"])
        except _Cancel:
            return finish("cancelled")
        except BadFile as exc:
            return finish("failed", error_code="bad_file", error_message=str(exc))
        except safe_fetch.FetchError as exc:
            return finish("failed", error_code=exc.code, error_message=exc.message)
        except (OSError, sqlite3.Error, csv.Error, UnicodeDecodeError, ApiError) as exc:
            return finish("failed", error_code="internal_error", error_message=f"The list could not be built ({type(exc).__name__})")
    finally:
        conn.close()
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass


def recover(settings: Settings) -> int:
    """A list download cut off by a restart is marked failed; the previous index is untouched."""
    conn = db.connect(settings.db_path)
    try:
        ts = db.now()
        n = conn.execute("UPDATE book_catalogue_refreshes SET status='failed', stage='failed', error_code='interrupted', "
                         "error_message='The server restarted during the download; start it again', finished_at=?, "
                         "updated_at=? WHERE status='running'", (ts, ts)).rowcount
        conn.commit()
        return n
    finally:
        conn.close()


def start_pending(settings: Settings, *, inline: bool = False) -> int:
    """Start the oldest queued list download, in its own thread so searches are not held up. Only one
    runs at a time. ``inline`` runs it in the caller (tests)."""
    global _thread
    conn = db.connect(settings.db_path)
    try:
        row = conn.execute("SELECT id FROM book_catalogue_refreshes WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
    finally:
        conn.close()
    if not row:
        return 0
    if inline:
        run_refresh(settings, row[0])
        return 1
    with _thread_lock:
        if _thread is not None and _thread.is_alive():
            return 0
        _thread = threading.Thread(target=run_refresh, args=(settings, row[0]), name="trikal-book-catalogue", daemon=True)
        _thread.start()
    return 1
