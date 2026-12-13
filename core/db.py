"""SQLite persistence: connections, versioned migrations, small helpers.

The relational records are canonical. Migrations are numbered SQL files in
`migrations/`, applied once each and recorded in `schema_migrations`. Before a
pending migration touches an existing database, the file is copied to a
timestamp-free `.bak-v<current>` backup next to it. Nothing here ever drops or
resets a database.
"""
from __future__ import annotations

import json
import logging
import pathlib
import re
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone

MIGRATIONS_DIR = pathlib.Path(__file__).resolve().parents[1] / "migrations"
LOCAL_OWNER_NAME = "local-owner"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


def connect(path: pathlib.Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def rows(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, args)]


def one(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> dict | None:
    r = conn.execute(sql, args).fetchone()
    return dict(r) if r else None


def _available() -> list[tuple[int, pathlib.Path]]:
    out = []
    for p in sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9][0-9]_*.sql")):
        out.append((int(p.name[:4]), p))
    return out


def schema_version(conn: sqlite3.Connection) -> int:
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'").fetchone()
    if not exists:
        return 0
    return conn.execute("SELECT COALESCE(MAX(version),0) FROM schema_migrations").fetchone()[0]


_DESTRUCTIVE = re.compile(r"\b(DROP\s|DELETE\s+FROM\b|UPDATE\s+\w+\s+SET\b|RENAME\s|REPLACE\s+INTO\b)", re.I)
BACKUP_SPACE_MARGIN = 50_000_000


def needs_backup(sql: str) -> bool:
    """A migration that can drop, delete, rewrite or rename existing data gets a full copy of the database first.
    Purely additive ones (new tables, indexes, triggers, added columns, inserts) do not: they cannot lose data,
    and a full copy of a large library before each of them is what filled the live volume."""
    code = "\n".join(line.split("--", 1)[0] for line in sql.splitlines())
    return bool(_DESTRUCTIVE.search(code))


def remove_incomplete_backup(path: pathlib.Path, version: int) -> bool:
    """A copy that was cut off (disk full, crash) is shorter than the page count its own SQLite header declares, so
    it cannot be a usable backup. Only such a provably incomplete <name>.bak-v<version> is removed; a complete copy is
    never touched. Returns True when a file was removed."""
    target = path.with_name(f"{path.name}.bak-v{version}")
    try:
        with open(target, "rb") as fh:
            header = fh.read(100)
        size = target.stat().st_size
    except OSError:
        return False
    if len(header) < 100 or not header.startswith(b"SQLite format 3\x00"):
        return False
    page_size = int.from_bytes(header[16:18], "big")
    page_size = 65536 if page_size == 1 else page_size
    pages = int.from_bytes(header[28:32], "big")
    if pages and page_size and size < pages * page_size:
        target.unlink()
        logging.getLogger("trikal").warning("Removed incomplete backup %s (%d of %d bytes)", target.name, size,
                                            pages * page_size)
        return True
    return False


def backup_before_migration(path: pathlib.Path, version: int) -> pathlib.Path:
    """Copy the database next to itself as <name>.bak-v<version>. Refuses (and changes nothing) when the disk
    has not enough free space; a copy that fails half-way is removed so it cannot fill the disk."""
    target = path.with_name(f"{path.name}.bak-v{version}")
    size = path.stat().st_size
    free = shutil.disk_usage(path.parent).free
    if free < size + BACKUP_SPACE_MARGIN:
        raise RuntimeError(f"Not enough free disk space to back up the database before a migration that changes "
                           f"existing data: {size // 1_000_000} MB needed, {free // 1_000_000} MB free in "
                           f"{path.parent}. Free some space (old *.bak-v* copies there can be removed once the "
                           f"current database is known to be good) and start again.")
    try:
        shutil.copy2(path, target)
    except OSError:
        target.unlink(missing_ok=True)
        raise
    return target


def migrate(path: pathlib.Path | str) -> int:
    """Apply pending migrations; return the resulting schema version."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    existed = path.exists()
    conn = connect(path)
    try:
        current = schema_version(conn)
        pending = [(v, p) for v, p in _available() if v > current]
        if existed and current > 0:
            remove_incomplete_backup(path, current)     # a cut-off copy from an earlier failed start
        if pending and existed and current > 0 and any(needs_backup(f.read_text(encoding="utf-8")) for _, f in pending):
            conn.close()
            backup_before_migration(path, current)
            conn = connect(path)
        for version, file in pending:
            sql = file.read_text(encoding="utf-8")
            try:
                conn.executescript(
                    "BEGIN;\n" + sql +
                    "\nCREATE TABLE IF NOT EXISTS schema_migrations("
                    "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL);\n"
                    f"INSERT INTO schema_migrations VALUES({version}, '{file.name}', '{now()}');\n"
                    "COMMIT;")
            except sqlite3.Error:
                conn.execute("ROLLBACK") if conn.in_transaction else None
                raise
        if not conn.execute("SELECT 1 FROM users WHERE role='owner'").fetchone():
            conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES(?,?,?,?,?)",
                         (new_id(), LOCAL_OWNER_NAME, "owner", "active", now()))
            conn.commit()
        return schema_version(conn)
    finally:
        conn.close()


def local_owner_id(conn: sqlite3.Connection) -> str:
    return conn.execute(
        "SELECT id FROM users WHERE role='owner' AND status='active' ORDER BY created_at LIMIT 1"
    ).fetchone()[0]


def audit(conn: sqlite3.Connection, actor_id: str, action: str, target_type: str,
          target_id: str | None, details: dict | None = None) -> None:
    """Append an audit event. `details` must never contain personal content or secrets."""
    conn.execute(
        "INSERT INTO audit_events(id,actor_id,action,target_type,target_id,at,details) "
        "VALUES(?,?,?,?,?,?,?)",
        (new_id(), actor_id, action, target_type, target_id, now(),
         json.dumps(details or {}, sort_keys=True)))


def retry_locked(fn, stop_event, first_wait: float = 1.0, max_wait: float = 30.0) -> bool:
    """Call ``fn()`` until it stops failing with "database is locked" (another process, such as the previous
    container during a redeploy, may hold the file for a while). Waits double up to ``max_wait``. Returns False
    if ``stop_event`` was set before ``fn`` succeeded. Other errors are raised."""
    wait = first_wait
    while not stop_event.is_set():
        try:
            fn()
            return True
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) and "busy" not in str(exc):
                raise
            stop_event.wait(wait)
            wait = min(wait * 2, max_wait)
    return False
