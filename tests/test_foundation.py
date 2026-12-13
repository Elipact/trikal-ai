"""Phase 01 foundation: configuration, migrations, access control, error contract."""
import pathlib
import shutil
import sqlite3

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from core import db
from core.config import ConfigError, Settings

TOKEN = "t" * 40
LATEST = len(list(db.MIGRATIONS_DIR.glob("[0-9][0-9][0-9][0-9]_*.sql")))


def test_production_requires_token(tmp_path):
    with pytest.raises(ConfigError):
        Settings(app_env="production", db_path=tmp_path / "x.sqlite3")
    with pytest.raises(ConfigError):
        Settings(app_env="local", db_path=tmp_path / "x.sqlite3", api_token="short")
    with pytest.raises(ConfigError):
        Settings(app_env="staging", db_path=tmp_path / "x.sqlite3")
    assert Settings(app_env="production", db_path=tmp_path / "x.sqlite3", api_token=TOKEN).api_token


def test_migrate_is_idempotent_and_creates_one_owner(tmp_path):
    path = tmp_path / "a" / "trikal.sqlite3"
    assert db.migrate(path) == LATEST
    assert db.migrate(path) == LATEST
    conn = db.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == LATEST
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    conn.close()


def test_pending_migration_backs_up_existing_database(tmp_path, monkeypatch):
    path = tmp_path / "trikal.sqlite3"
    db.migrate(path)
    conn = db.connect(path)
    conn.execute("INSERT INTO personas(id,owner_id,alias,created_at) VALUES('p1',?,?,?)",
                 (db.local_owner_id(conn), "Fictional", db.now()))
    conn.commit()
    conn.close()
    mig = tmp_path / "migrations"
    shutil.copytree(db.MIGRATIONS_DIR, mig)
    # a migration that changes existing data gets a full backup first
    (mig / "9998_test_only.sql").write_text("CREATE TABLE test_only(id INTEGER PRIMARY KEY);\n"
                                            "UPDATE personas SET alias=alias;")
    monkeypatch.setattr(db, "MIGRATIONS_DIR", mig)
    assert db.migrate(path) == 9998
    backup = tmp_path / f"trikal.sqlite3.bak-v{LATEST}"
    assert backup.exists()
    for p in (path, backup):  # data survives in both the migrated file and the backup
        c = sqlite3.connect(p)
        assert c.execute("SELECT alias FROM personas").fetchone()[0] == "Fictional"
        c.close()


def test_failed_migration_leaves_schema_untouched(tmp_path, monkeypatch):
    path = tmp_path / "trikal.sqlite3"
    db.migrate(path)
    mig = tmp_path / "migrations"
    shutil.copytree(db.MIGRATIONS_DIR, mig)
    (mig / "9999_broken.sql").write_text("CREATE TABLE half_done(id INTEGER); THIS IS NOT SQL;")
    monkeypatch.setattr(db, "MIGRATIONS_DIR", mig)
    with pytest.raises(sqlite3.Error):
        db.migrate(path)
    conn = db.connect(path)
    assert db.schema_version(conn) == LATEST
    assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='half_done'").fetchone()
    conn.close()


def test_immutable_tables_reject_update(client, settings):
    pid = client.post("/api/v1/personas", json={"alias": "Fictional", "consent_store_profile": True}).json()["id"]
    conn = db.connect(settings.db_path)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE persona_versions SET data='{}' WHERE persona_id=?", (pid,))
    conn.close()


def test_token_mode_requires_bearer(tmp_path):
    c = TestClient(create_app(Settings(app_env="test", db_path=tmp_path / "t.sqlite3", api_token=TOKEN)))
    assert c.get("/api/v1/health").status_code == 200
    r = c.get("/api/v1/personas")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
    assert c.get("/api/v1/personas", headers={"Authorization": "Bearer wrong" + "x" * 40}).status_code == 401
    assert c.post("/api/kundali", json={}).status_code == 401  # legacy routes are guarded too
    assert c.get("/api/v1/personas", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200


def test_no_token_mode_rejects_non_loopback_clients(tmp_path):
    app = create_app(Settings(app_env="test", db_path=tmp_path / "t.sqlite3"))
    remote = TestClient(app, client=("203.0.113.9", 50000))
    r = remote.get("/api/v1/personas")
    assert r.status_code == 403 and r.json()["error"]["code"] == "remote_access_denied"
    assert TestClient(app, client=("127.0.0.1", 50000)).get("/api/v1/personas").status_code == 200
    # Outside the test environment the "testclient" pseudo-host is not trusted either.
    local_app = create_app(Settings(app_env="local", db_path=tmp_path / "l.sqlite3"))
    assert TestClient(local_app, base_url="http://localhost").get("/api/v1/personas").status_code == 403


def test_unexpected_host_header_rejected(client):
    assert client.get("/api/v1/health", headers={"Host": "evil.example"}).status_code == 400


def test_structured_error_contract(client):
    r = client.post("/api/v1/personas", json={"alias": ""})
    err = r.json()["error"]
    assert r.status_code == 422
    assert set(err) == {"code", "message", "field", "request_id", "retryable"}
    assert err["code"] == "invalid_input" and err["field"] == "alias"
    assert err["request_id"] == r.headers["X-Request-ID"]
    r = client.get("/api/v1/personas/does-not-exist")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert client.post("/api/v1/personas", json={"alias": "A", "surprise": 1}).status_code == 422


def test_system_status_reports_real_counts(client):
    s = client.get("/api/v1/system/status").json()
    assert s["schema_version"] == LATEST and s["auth"].startswith("loopback-only")
    assert s["counts"]["personas"] == 0
    client.post("/api/v1/personas", json={"alias": "Fictional", "consent_store_profile": True})
    assert client.get("/api/v1/system/status").json()["counts"]["personas"] == 1


def test_index_has_security_headers(client):
    r = client.get("/")
    assert r.status_code == 200 and "default-src 'self'" in r.headers["Content-Security-Policy"]


def test_additive_migrations_need_no_backup_and_destructive_ones_do():
    assert not db.needs_backup("CREATE TABLE a(id INT);\nCREATE INDEX i ON a(id);\nALTER TABLE a ADD COLUMN b TEXT;\n"
                               "-- DROP TABLE a; is only a comment\nINSERT INTO a VALUES(1);")
    for sql in ("DROP TABLE a;", "DELETE FROM a;", "UPDATE a SET b=1;", "ALTER TABLE a RENAME TO b;",
                "INSERT OR REPLACE INTO a VALUES(1);", "drop index i;"):
        assert db.needs_backup(sql), sql
    real = {p.name: db.needs_backup(p.read_text(encoding="utf-8")) for _, p in db._available()}
    assert real["0014_ai_chart_purpose.sql"] and not real["0023_login_accounts.sql"]


def _add_migration(tmp_path, monkeypatch, sql):
    mig = tmp_path / "migrations"
    shutil.copytree(db.MIGRATIONS_DIR, mig)
    (mig / "9998_test_only.sql").write_text(sql)
    monkeypatch.setattr(db, "MIGRATIONS_DIR", mig)


def test_additive_migration_makes_no_copy(tmp_path, monkeypatch):
    path = tmp_path / "trikal.sqlite3"
    db.migrate(path)
    _add_migration(tmp_path, monkeypatch, "CREATE TABLE test_only(id INTEGER PRIMARY KEY);")
    assert db.migrate(path) == 9998
    assert not list(tmp_path.glob("*.bak-v*"))


def test_low_disk_refuses_before_changing_anything(tmp_path, monkeypatch):
    path = tmp_path / "trikal.sqlite3"
    db.migrate(path)
    _add_migration(tmp_path, monkeypatch, "DROP TABLE IF EXISTS nothing_here;")
    monkeypatch.setattr(db.shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10**9, 10**9, 1000))
    with pytest.raises(RuntimeError, match="Not enough free disk space"):
        db.migrate(path)
    assert db.schema_version(db.connect(path)) == LATEST and not list(tmp_path.glob("*.bak-v*"))


def test_half_written_backup_is_removed(tmp_path, monkeypatch):
    path = tmp_path / "trikal.sqlite3"
    db.migrate(path)
    _add_migration(tmp_path, monkeypatch, "DROP TABLE IF EXISTS nothing_here;")

    def full_disk(src, dst):
        pathlib.Path(dst).write_bytes(b"partial")
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(db.shutil, "copy2", full_disk)
    with pytest.raises(OSError):
        db.migrate(path)
    assert not list(tmp_path.glob("*.bak-v*")) and db.schema_version(db.connect(path)) == LATEST


def test_only_a_provably_incomplete_backup_is_removed(tmp_path):
    path = tmp_path / "trikal.sqlite3"
    db.migrate(path)
    data = path.read_bytes()
    cut = path.with_name(f"trikal.sqlite3.bak-v{LATEST}")
    cut.write_bytes(data[: len(data) // 2])                 # what a full disk leaves behind
    assert db.remove_incomplete_backup(path, LATEST) and not cut.exists()
    cut.write_bytes(data)                                     # a complete copy stays
    assert not db.remove_incomplete_backup(path, LATEST) and cut.exists()
    cut.write_bytes(b"not sqlite at all, keep it")            # unknown files are left alone too
    assert not db.remove_incomplete_backup(path, LATEST) and cut.exists()
    cut.write_bytes(data[: len(data) // 2])
    db.migrate(path)                                          # start-up does the same check
    assert not cut.exists()
