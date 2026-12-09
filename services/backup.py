"""Backup, verification and restore of the local data (database + retained original files).

A backup is a folder:
    trikal-backup-<UTC timestamp>/
        trikal.sqlite3      consistent copy made with SQLite's online backup API
        objects/...         retained originals and uploads still waiting for a job
        manifest.json       schema version, row counts, SHA-256 and size of every file

Restore never deletes anything: if the target database already exists it is moved aside
(with its objects folder) to "<name>.pre-restore-<timestamp>" first. A backup whose files do
not match its manifest, or whose database fails SQLite's integrity check, is refused.

Backups are NOT encrypted and contain everything the database contains, including
personas that were deleted after the backup was made. Keep them somewhere private and
delete old ones yourself.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import shutil
import sqlite3
from datetime import datetime, timezone

from core import db
from core.config import Settings

DB_NAME, MANIFEST, PREFIX = "trikal.sqlite3", "manifest.json", "trikal-backup-"
COUNTED = ("personas", "persona_versions", "life_events", "goals", "persona_facts", "chart_runs", "sources",
           "source_versions", "chunks", "entities", "claims", "rules", "rule_versions", "forecasts", "outcomes",
           "reports", "simulation_runs", "feedback", "learning_candidates", "experiments", "audit_events")


class BackupError(RuntimeError):
    pass


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def _sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _files(root: pathlib.Path) -> dict[str, dict]:
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.name != MANIFEST:
            out[p.relative_to(root).as_posix()] = {"sha256": _sha256(p), "bytes": p.stat().st_size}
    return out


def _counts(path: pathlib.Path) -> dict[str, int]:
    conn = sqlite3.connect(str(path))
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in COUNTED if t in tables}
    finally:
        conn.close()


def default_root(settings: Settings) -> pathlib.Path:
    return settings.db_path.parent / "backups"


def create(settings: Settings, root: pathlib.Path | None = None) -> dict:
    """Make a new backup folder and return its manifest (plus its path)."""
    if not settings.db_path.exists():
        raise BackupError(f"No database at {settings.db_path}")
    root = pathlib.Path(root) if root else default_root(settings)
    target = root / (PREFIX + _stamp())
    target.mkdir(parents=True, exist_ok=False)
    src = sqlite3.connect(str(settings.db_path))
    dst = sqlite3.connect(str(target / DB_NAME))
    try:
        src.backup(dst)  # consistent even if the server is writing
    finally:
        dst.close()
        src.close()
    objects = settings.db_path.parent / "objects"
    if objects.is_dir():
        shutil.copytree(objects, target / "objects")
    check = sqlite3.connect(str(target / DB_NAME))
    try:
        schema = db.schema_version(check)
    finally:
        check.close()
    manifest = {
        "format": 1, "created_at": datetime.now(timezone.utc).isoformat(), "schema_version": schema,
        "counts": _counts(target / DB_NAME), "files": _files(target),
        "encrypted": False,
        "warning": "Contains everything in the database at this moment, unencrypted, including records "
                   "you may delete later.",
    }
    (target / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {**manifest, "path": str(target)}


def list_backups(root: pathlib.Path) -> list[dict]:
    out = []
    root = pathlib.Path(root)
    if not root.is_dir():
        return out
    for d in sorted(root.iterdir(), reverse=True):
        m = d / MANIFEST
        if d.is_dir() and d.name.startswith(PREFIX) and m.is_file():
            try:
                data = json.loads(m.read_text(encoding="utf-8"))
                out.append({"path": str(d), "created_at": data["created_at"], "schema_version": data["schema_version"],
                            "files": len(data["files"]), "bytes": sum(f["bytes"] for f in data["files"].values())})
            except (ValueError, KeyError):
                out.append({"path": str(d), "unreadable_manifest": True})
    return out


def verify(backup_dir: pathlib.Path) -> dict:
    """Compare every file with the manifest and run SQLite's integrity check on the copy."""
    backup_dir = pathlib.Path(backup_dir)
    problems: list[str] = []
    try:
        manifest = json.loads((backup_dir / MANIFEST).read_text(encoding="utf-8"))
        expected = manifest["files"]
    except (OSError, ValueError, KeyError) as exc:
        return {"ok": False, "problems": [f"manifest unreadable: {type(exc).__name__}"], "manifest": None}
    actual = _files(backup_dir)
    for name, meta in expected.items():
        if name not in actual:
            problems.append(f"missing file: {name}")
        elif actual[name]["sha256"] != meta["sha256"]:
            problems.append(f"changed file: {name}")
    problems += [f"unexpected file: {name}" for name in actual if name not in expected]
    if DB_NAME not in expected:
        problems.append("manifest lists no database")
    elif DB_NAME in actual and not any(DB_NAME in p for p in problems):
        conn = sqlite3.connect(str(backup_dir / DB_NAME))
        try:
            result = conn.execute("PRAGMA integrity_check").fetchone()[0]
            if result != "ok":
                problems.append(f"database integrity check: {result}")
            if conn.execute("PRAGMA foreign_key_check").fetchone():
                problems.append("database has dangling foreign keys")
        except sqlite3.Error as exc:
            problems.append(f"database unreadable: {type(exc).__name__}")
        finally:
            conn.close()
    return {"ok": not problems, "problems": problems, "manifest": manifest}


def restore(backup_dir: pathlib.Path, target_db: pathlib.Path) -> dict:
    """Put a verified backup in place at ``target_db``. Stop the server first.

    Existing data at the target is moved aside, never deleted. After copying, pending schema
    migrations are applied (a backup from an older version is upgraded) and the search index is
    completed if the backup predates it.
    """
    backup_dir, target_db = pathlib.Path(backup_dir), pathlib.Path(target_db)
    checked = verify(backup_dir)
    if not checked["ok"]:
        raise BackupError("Backup failed verification and was not restored: " + "; ".join(checked["problems"]))
    target_db.parent.mkdir(parents=True, exist_ok=True)
    target_objects = target_db.parent / "objects"
    moved = []
    if target_db.exists() or target_objects.exists():
        aside = target_db.parent / f"{target_db.name}.pre-restore-{_stamp()}"
        aside.mkdir()
        for item in (target_db, target_objects, target_db.with_name(target_db.name + "-wal"),
                     target_db.with_name(target_db.name + "-shm")):
            if item.exists():
                shutil.move(str(item), str(aside / item.name))
                moved.append(item.name)
    shutil.copy2(backup_dir / DB_NAME, target_db)
    if (backup_dir / "objects").is_dir():
        shutil.copytree(backup_dir / "objects", target_objects)
    before = checked["manifest"]["schema_version"]
    after = db.migrate(target_db)
    from . import graph, retrieval  # local import: these need the migrated schema
    conn = db.connect(target_db)
    try:
        vectors = retrieval.ensure_index(conn)
        graph.migrate_legacy_edges(conn)
        conn.commit()
    finally:
        conn.close()
    return {"restored_to": str(target_db), "from": str(backup_dir), "schema_version_in_backup": before,
            "schema_version_now": after, "counts": _counts(target_db), "vectors_created": vectors,
            "previous_data_moved_to": str(aside) if moved else None, "previous_items": moved}
