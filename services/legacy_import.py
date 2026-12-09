"""Import a prototype v0.1 package database (`trikal.sqlite3`) into the current schema.

The legacy file is opened read-only and is never modified. Integer IDs become
UUIDs; original timestamps are preserved. The same legacy file (by SHA-256)
cannot be imported twice. Legacy forecasts are inserted as stored, including
ones whose deadline has already passed.

Mapping: persona -> personas (+ a `store_profile` consent receipt dated at the
persona's creation, because v0.1 required consent to create one);
persona_version -> persona_versions; source -> sources + source_versions v1;
chunk -> chunks (re-indexed); edge -> graph_edges (status `candidate`);
forecast -> forecasts; outcome -> outcomes (`user-reported`).
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sqlite3

from core import db

LEGACY_TABLES = ("persona", "persona_version", "source", "chunk", "edge", "forecast", "outcome")


class LegacyImportError(RuntimeError):
    pass


def import_v01(conn: sqlite3.Connection, owner_id: str, legacy_path: pathlib.Path | str) -> dict:
    legacy_path = pathlib.Path(legacy_path)
    if not legacy_path.is_file():
        raise LegacyImportError(f"Legacy database not found: {legacy_path}")
    digest = hashlib.sha256(legacy_path.read_bytes()).hexdigest()
    for row in conn.execute("SELECT details FROM audit_events WHERE action='import.v01'"):
        if json.loads(row[0]).get("legacy_sha256") == digest:
            raise LegacyImportError("This legacy database has already been imported")

    old = sqlite3.connect(f"{legacy_path.as_uri()}?mode=ro", uri=True)
    old.row_factory = sqlite3.Row
    try:
        present = {r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        missing = [t for t in LEGACY_TABLES if t not in present]
        if missing:
            raise LegacyImportError(f"Not a v0.1 database; missing tables: {missing}")

        pid, vid, sid, svid, fid = {}, {}, {}, {}, {}
        counts = dict.fromkeys(LEGACY_TABLES, 0)
        skipped: list[str] = []

        for p in old.execute("SELECT * FROM persona ORDER BY id"):
            pid[p["id"]] = db.new_id()
            conn.execute("INSERT INTO personas(id,owner_id,alias,created_at) VALUES(?,?,?,?)",
                         (pid[p["id"]], owner_id, p["alias"], p["created"]))
            conn.execute("INSERT INTO consents(id,persona_id,purpose,policy_version,granted_at) "
                         "VALUES(?,?,?,?,?)",
                         (db.new_id(), pid[p["id"]], "store_profile", "v0.1-import", p["created"]))
            counts["persona"] += 1

        alias = {p["id"]: p["alias"] for p in old.execute("SELECT id, alias FROM persona")}
        version_no: dict[int, int] = {}
        for v in old.execute("SELECT * FROM persona_version ORDER BY id"):
            if v["persona_id"] not in pid:
                skipped.append(f"persona_version {v['id']}: persona missing")
                continue
            n = version_no[v["persona_id"]] = version_no.get(v["persona_id"], 0) + 1
            vid[v["id"]] = db.new_id()
            data = {"alias": alias[v["persona_id"]], "context": json.loads(v["data"]), "birth": None}
            conn.execute("INSERT INTO persona_versions(id,persona_id,version_no,data,created_at) "
                         "VALUES(?,?,?,?,?)",
                         (vid[v["id"]], pid[v["persona_id"]], n,
                          json.dumps(data, ensure_ascii=False, sort_keys=True), v["created"]))
            counts["persona_version"] += 1

        for s in old.execute("SELECT * FROM source ORDER BY id"):
            if conn.execute("SELECT 1 FROM source_versions WHERE owner_id=? AND sha256=?",
                            (owner_id, s["hash"])).fetchone():
                skipped.append(f"source {s['id']}: identical file already present")
                continue
            sid[s["id"]], svid[s["id"]] = db.new_id(), db.new_id()
            suffix = pathlib.PurePath(s["filename"] or "").suffix.lower().lstrip(".") or "unknown"
            conn.execute("INSERT INTO sources(id,owner_id,title,source_type,classification,created_at) "
                         "VALUES(?,?,?,?,?,?)",
                         (sid[s["id"]], owner_id, s["title"] or "(untitled)", suffix,
                          s["classification"] or "unreviewed", s["created"]))
            n_chunks = old.execute("SELECT COUNT(*) FROM chunk WHERE source_id=?", (s["id"],)).fetchone()[0]
            coverage = {"imported_from": "v0.1", "chunks": n_chunks,
                        "note": "extraction coverage was not recorded by v0.1"}
            conn.execute("INSERT INTO source_versions(id,source_id,owner_id,version_no,sha256,filename,"
                         "byte_length,coverage,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                         (svid[s["id"]], sid[s["id"]], owner_id, 1, s["hash"], s["filename"], None,
                          json.dumps(coverage), s["created"]))
            counts["source"] += 1

        for c in old.execute("SELECT * FROM chunk ORDER BY id"):
            if c["source_id"] in svid:
                conn.execute("INSERT INTO chunks(source_version_id,locator,body) VALUES(?,?,?)",
                             (svid[c["source_id"]], c["locator"] or "unknown", c["body"] or ""))
                counts["chunk"] += 1

        for e in old.execute("SELECT * FROM edge ORDER BY id"):
            if e["source_id"] not in sid:
                skipped.append(f"edge {e['id']}: source not imported")
                continue
            conn.execute("INSERT INTO graph_edges(id,owner_id,source_id,subject,predicate,object,locator,"
                         "status,recorded_at) VALUES(?,?,?,?,?,?,?,?,?)",
                         (db.new_id(), owner_id, sid[e["source_id"]], e["subject"], e["predicate"],
                          e["object"], e["locator"], "candidate", e["created"]))
            counts["edge"] += 1

        for f in old.execute("SELECT * FROM forecast ORDER BY id"):
            if f["persona_id"] not in pid or f["persona_version"] not in vid:
                skipped.append(f"forecast {f['id']}: persona or version missing")
                continue
            category = f["category"] if f["category"] in ("traditional", "experimental", "scenario") \
                else "experimental"
            probability = f["probability"] if category == "experimental" else None
            fid[f["id"]] = db.new_id()
            conn.execute(
                "INSERT INTO forecasts(id,owner_id,persona_id,persona_version_id,question,criteria,"
                "deadline,category,probability,baseline,basis,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (fid[f["id"]], owner_id, pid[f["persona_id"]], vid[f["persona_version"]], f["question"],
                 f["criteria"], f["deadline"], category, probability, f["baseline"], f["basis"],
                 f["created"]))
            counts["forecast"] += 1

        for o in old.execute("SELECT * FROM outcome ORDER BY forecast_id"):
            if o["forecast_id"] not in fid:
                skipped.append(f"outcome for forecast {o['forecast_id']}: forecast not imported")
                continue
            conn.execute("INSERT INTO outcomes(forecast_id,occurred,evidence,verification_class,created_at) "
                         "VALUES(?,?,?,?,?)",
                         (fid[o["forecast_id"]], o["occurred"], o["evidence"], "user-reported", o["created"]))
            counts["outcome"] += 1
    finally:
        old.close()

    from . import graph, retrieval
    retrieval.ensure_index(conn)
    graph.migrate_legacy_edges(conn)
    db.audit(conn, owner_id, "import.v01", "database", None,
             {"legacy_sha256": digest, "imported": counts, "skipped": len(skipped)})
    return {"imported": counts, "skipped": skipped, "legacy_sha256": digest}
