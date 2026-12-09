"""Migration of a prototype v0.1 package database into the current schema.

The legacy schema below is copied from the v0.1 package's `app.py`
(kept for reference in docs/legacy_v0.1_package/). All rows are fictional.
"""
import hashlib
import sqlite3

import pytest

from core import db
from services import evaluation, forecasting, knowledge, persona
from services.legacy_import import LegacyImportError, import_v01

LEGACY_SCHEMA = '''
CREATE TABLE persona(id INTEGER PRIMARY KEY, alias TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE persona_version(id INTEGER PRIMARY KEY, persona_id INTEGER REFERENCES persona(id) ON DELETE CASCADE, data TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE source(id INTEGER PRIMARY KEY, title TEXT, filename TEXT, hash TEXT UNIQUE, classification TEXT, created TEXT);
CREATE TABLE chunk(id INTEGER PRIMARY KEY, source_id INTEGER REFERENCES source(id) ON DELETE CASCADE, locator TEXT, body TEXT);
CREATE VIRTUAL TABLE chunk_fts USING fts5(body, content='chunk', content_rowid='id');
CREATE TRIGGER chunk_insert AFTER INSERT ON chunk BEGIN INSERT INTO chunk_fts(rowid,body) VALUES(new.id,new.body); END;
CREATE TABLE edge(id INTEGER PRIMARY KEY, source_id INTEGER REFERENCES source(id) ON DELETE CASCADE, subject TEXT, predicate TEXT, object TEXT, locator TEXT, status TEXT, created TEXT);
CREATE TABLE forecast(id INTEGER PRIMARY KEY, persona_id INTEGER REFERENCES persona(id) ON DELETE CASCADE, persona_version INTEGER REFERENCES persona_version(id) ON DELETE CASCADE, question TEXT, criteria TEXT, deadline TEXT, probability REAL, baseline REAL, category TEXT, basis TEXT, created TEXT);
CREATE TABLE outcome(forecast_id INTEGER PRIMARY KEY REFERENCES forecast(id) ON DELETE CASCADE, occurred INTEGER, evidence TEXT, created TEXT);
'''
T = "2026-12-01T10:00:00+00:00"


@pytest.fixture()
def legacy(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    c = sqlite3.connect(path)
    c.executescript(LEGACY_SCHEMA)
    c.execute("INSERT INTO persona VALUES(1,'Demo',?)", (T,))
    c.execute("INSERT INTO persona_version VALUES(1,1,'{\"goal\":\"A\"}',?)", (T,))
    c.execute("INSERT INTO persona_version VALUES(2,1,'{\"goal\":\"B\"}',?)", (T,))
    c.execute("INSERT INTO source VALUES(1,'Old note','n.txt','abc123','user note',?)", (T,))
    c.execute("INSERT INTO chunk VALUES(1,1,'text; chars 1-30','Fictional legacy passage shukra')")
    c.execute("INSERT INTO edge VALUES(1,1,'Shukra','mentioned with','Kala','text','user-entered, unverified',?)", (T,))
    c.execute("INSERT INTO forecast VALUES(1,1,2,'Q?','Crit','2026-12-05T00:00:00+00:00',0.7,0.5,'experimental','basis',?)", (T,))
    c.execute("INSERT INTO forecast VALUES(2,1,1,'Q2?','Crit','2026-12-05T00:00:00+00:00',NULL,NULL,'traditional','basis',?)", (T,))
    c.execute("INSERT INTO outcome VALUES(1,1,'fictional evidence',?)", (T,))
    c.commit()
    c.close()
    return path


@pytest.fixture()
def conn(settings):
    db.migrate(settings.db_path)
    c = db.connect(settings.db_path)
    yield c
    c.close()


def test_import_preserves_data_and_leaves_legacy_untouched(conn, legacy):
    before = hashlib.sha256(legacy.read_bytes()).hexdigest()
    owner = db.local_owner_id(conn)
    report = import_v01(conn, owner, legacy)
    conn.commit()
    assert report["imported"] == {"persona": 1, "persona_version": 2, "source": 1, "chunk": 1,
                                  "edge": 1, "forecast": 2, "outcome": 1}
    assert report["skipped"] == []
    assert hashlib.sha256(legacy.read_bytes()).hexdigest() == before

    p = persona.list_all(conn, owner)[0]
    full = persona.get(conn, owner, p["id"])
    assert (p["alias"], p["created_at"], p["latest_version"]) == ("Demo", T, 2)
    assert [v["data"]["context"] for v in full["versions"]] == [{"goal": "B"}, {"goal": "A"}]
    assert full["consents"][0]["policy_version"] == "v0.1-import"

    hit = knowledge.search(conn, owner, "shukra")[0]
    assert hit["title"] == "Old note" and hit["locator"] == "text; chars 1-30"
    assert conn.execute("SELECT status FROM graph_edges").fetchone()[0] == "candidate"

    forecasts = {f["question"]: f for f in forecasting.list_all(conn, owner)}
    assert forecasts["Q?"]["status"] == "occurred" and forecasts["Q?"]["persona_version_no"] == 2
    assert forecasts["Q?"]["created_at"] == T
    assert forecasts["Q2?"]["status"] == "unresolved" and forecasts["Q2?"]["persona_version_no"] == 1
    assert evaluation.metrics(conn, owner)["brier_latest_revision"] == pytest.approx(0.09)


def test_same_file_cannot_be_imported_twice(conn, legacy):
    owner = db.local_owner_id(conn)
    import_v01(conn, owner, legacy)
    conn.commit()
    with pytest.raises(LegacyImportError, match="already been imported"):
        import_v01(conn, owner, legacy)
    assert len(persona.list_all(conn, owner)) == 1


def test_non_legacy_database_is_refused(conn, tmp_path):
    other = tmp_path / "other.sqlite3"
    sqlite3.connect(other).executescript("CREATE TABLE x(id INTEGER);")
    with pytest.raises(LegacyImportError, match="Not a v0.1 database"):
        import_v01(conn, db.local_owner_id(conn), other)
    with pytest.raises(LegacyImportError, match="not found"):
        import_v01(conn, db.local_owner_id(conn), tmp_path / "missing.sqlite3")


def test_real_v01_package_database_imports(conn, tmp_path, monkeypatch):
    """End-to-end: build a database with the actual v0.1 package code, then import it."""
    import importlib.util
    import pathlib
    import sys

    from fastapi.testclient import TestClient
    pkg = pathlib.Path(__file__).resolve().parents[1] / "docs" / "legacy_v0.1_package"
    legacy_db = tmp_path / "pkg.sqlite3"
    monkeypatch.setenv("TRIKAL_DB", str(legacy_db))
    monkeypatch.syspath_prepend(str(pkg))
    for name in ("engine", "app"):
        sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location("app", pkg / "app.py")
    legacy_app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(legacy_app)
    c = TestClient(legacy_app.app)
    pid = c.post("/api/personas", json={"alias": "Pkg", "consent": True, "context": {"k": 1}}).json()["id"]
    sid = c.post("/api/knowledge", files={"file": ("p.txt", b"Fictional package passage about budha")},
                 data={"title": "Pkg note"}).json()["id"]
    c.post("/api/graph", json={"source_id": sid, "subject": "Budha", "predicate": "p", "object": "o", "locator": "text"})
    fid = c.post("/api/forecasts", json={"persona_id": pid, "question": "Q", "criteria": "C",
                                         "deadline": "2099-01-01T00:00:00+00:00", "probability": 0.8,
                                         "basis": "b"}).json()["id"]
    c.post(f"/api/forecasts/{fid}/outcome", json={"occurred": True, "evidence": "fictional"})
    for name in ("engine", "app"):
        sys.modules.pop(name, None)

    owner = db.local_owner_id(conn)
    report = import_v01(conn, owner, legacy_db)
    assert report["imported"]["forecast"] == 1 and report["skipped"] == []
    assert knowledge.search(conn, owner, "budha")[0]["title"] == "Pkg note"
    assert evaluation.metrics(conn, owner)["brier_latest_revision"] == pytest.approx(0.04)
