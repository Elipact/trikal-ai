"""Phase 18 operations: backup/restore rehearsal, readiness, token-guess throttling, access log."""
import json
import logging
import shutil
import sqlite3

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from core import db
from core.config import Settings
from core.security import FailedAuthLimiter
from services import backup

BIRTH = {"birth_date": "2000-01-01", "birth_time": "12:00:00", "timezone": "Asia/Kolkata",
         "latitude": 28.6139, "longitude": 77.2090}
TOKEN = "t" * 40


def populate(client) -> dict:
    """A little of everything, all fictional. Returns what should survive a restore."""
    pid = client.post("/api/v1/personas", json={"alias": "Fictional backup", "consent_store_profile": True, "birth": BIRTH}).json()["id"]
    client.post(f"/api/v1/personas/{pid}/events", json={"title": "Fictional event", "domain": "career", "date_start": "2020-01-01"})
    sid = client.post("/api/v1/sources", files={"file": ("keep.txt", b"Fictional retained note about ashwini.")},
                      data={"title": "Kept", "retain_original": "true", "rights_note": "my own notes"}).json()["id"]
    client.post("/api/v1/graph/claims", json={"subject": {"type": "Concept", "name": "A"}, "predicate": "DEPENDS_ON",
                                              "object": {"type": "Concept", "name": "B"}, "claim_type": "hypothesis",
                                              "source_id": sid, "locator": "text"})
    client.post("/api/v1/rules", json={"rule_key": "fixture", "title": "Fixture", "school": "invented", "kind": "general",
                                       "condition": {"pred": "lagna_in_sign", "signs": ["Meena"]}})
    rid = client.post("/api/v1/reports", json={"persona_id": pid, "depth": "concise", "transit_date": "2024-01-01"}).json()
    return {"persona": pid, "source": sid, "report": rid["id"], "report_hash": rid["content_sha256"]}


# ---- backup and restore ---------------------------------------------------

def test_backup_restore_rehearsal_brings_everything_back(client, settings, tmp_path):
    ids = populate(client)
    made = backup.create(settings, tmp_path / "backups")
    assert made["schema_version"] == db.migrate(settings.db_path) and made["encrypted"] is False
    assert made["counts"]["personas"] == 1 and made["counts"]["reports"] == 1
    assert any(name.startswith("objects/") for name in made["files"]) and "trikal.sqlite3" in made["files"]
    assert backup.verify(made["path"])["ok"] is True

    # Lose data after the backup.
    client.delete(f"/api/v1/personas/{ids['persona']}")
    client.delete(f"/api/v1/sources/{ids['source']}")
    assert client.get("/api/v1/personas").json() == []

    # Restore into a completely separate place, as on a new machine.
    fresh = Settings(app_env="test", db_path=tmp_path / "restored" / "trikal.sqlite3")
    out = backup.restore(made["path"], fresh.db_path)
    assert out["previous_data_moved_to"] is None and out["counts"]["personas"] == 1
    c2 = TestClient(create_app(fresh))
    assert [p["alias"] for p in c2.get("/api/v1/personas").json()] == ["Fictional backup"]
    assert c2.get(f"/api/v1/personas/{ids['persona']}/events").json()[0]["title"] == "Fictional event"
    assert c2.get("/api/v1/knowledge/search", params={"q": "ashwini"}).json()["results"][0]["title"] == "Kept"
    assert c2.get(f"/api/v1/sources/{ids['source']}/original").content == b"Fictional retained note about ashwini."
    assert len(c2.get("/api/v1/graph/claims").json()) == 1 and len(c2.get("/api/v1/rules").json()) == 1
    report = c2.get(f"/api/v1/reports/{ids['report']}").json()
    assert report["integrity_ok"] is True and report["content_sha256"] == ids["report_hash"]
    assert c2.get("/api/v1/ready").json()["ready"] is True
    # The restored copy is a working system: it accepts new writes.
    assert c2.post("/api/v1/personas", json={"alias": "After restore", "consent_store_profile": True}).status_code == 201


def test_restore_moves_existing_data_aside_and_never_deletes_it(client, settings, tmp_path):
    populate(client)
    made = backup.create(settings, tmp_path / "backups")
    client.post("/api/v1/personas", json={"alias": "Created after backup", "consent_store_profile": True})
    out = backup.restore(made["path"], settings.db_path)
    aside = out["previous_data_moved_to"]
    assert aside and "trikal.sqlite3" in out["previous_items"] and "objects" in out["previous_items"]
    old = sqlite3.connect(str(__import__("pathlib").Path(aside) / "trikal.sqlite3"))
    assert old.execute("SELECT COUNT(*) FROM personas").fetchone()[0] == 2        # the newer data is still there
    old.close()
    assert [p["alias"] for p in client.get("/api/v1/personas").json()] == ["Fictional backup"]


def test_tampered_or_incomplete_backups_are_refused(client, settings, tmp_path):
    populate(client)
    import pathlib
    def fresh_copy(name):
        made = backup.create(settings, tmp_path / name)
        return pathlib.Path(made["path"])
    target = tmp_path / "t" / "trikal.sqlite3"

    b = fresh_copy("a")
    with (b / "trikal.sqlite3").open("r+b") as f:
        f.seek(4096)
        f.write(b"\x00" * 64)
    assert any("changed file" in p for p in backup.verify(b)["problems"])
    with pytest.raises(backup.BackupError, match="failed verification"):
        backup.restore(b, target)
    assert not target.exists()                                                    # nothing was written

    b = fresh_copy("b")
    shutil.rmtree(b / "objects")
    assert any("missing file" in p for p in backup.verify(b)["problems"])

    b = fresh_copy("c")
    (b / "extra.txt").write_text("planted")
    assert backup.verify(b)["problems"] == ["unexpected file: extra.txt"]

    b = fresh_copy("d")
    (b / "manifest.json").write_text("{not json")
    assert backup.verify(b)["ok"] is False
    assert backup.verify(tmp_path / "does-not-exist")["ok"] is False


def test_backup_from_an_older_schema_is_upgraded_on_restore(tmp_path, monkeypatch):
    old_migrations = tmp_path / "old_migrations"
    old_migrations.mkdir()
    for f in sorted(db.MIGRATIONS_DIR.glob("000[1-3]_*.sql")):
        shutil.copy(f, old_migrations / f.name)
    old = Settings(app_env="test", db_path=tmp_path / "old" / "trikal.sqlite3")
    with monkeypatch.context() as m:
        m.setattr(db, "MIGRATIONS_DIR", old_migrations)
        assert db.migrate(old.db_path) == 3
        conn = db.connect(old.db_path)
        owner = db.local_owner_id(conn)
        conn.execute("INSERT INTO personas(id,owner_id,alias,created_at) VALUES('p-old',?,?,?)", (owner, "From v3", db.now()))
        conn.execute("INSERT INTO persona_versions(id,persona_id,version_no,data,created_at) "
                     "VALUES('v-old','p-old',1,?,?)",
                     ('{"alias": "From v3", "context": {}, "birth": null}', db.now()))
        conn.commit()
        conn.close()
        made = backup.create(old, tmp_path / "backups")
    assert made["schema_version"] == 3
    target = tmp_path / "new" / "trikal.sqlite3"
    out = backup.restore(made["path"], target)
    assert out["schema_version_in_backup"] == 3 and out["schema_version_now"] > 3
    c = TestClient(create_app(Settings(app_env="test", db_path=target)))
    assert c.get("/api/v1/personas").json()[0]["alias"] == "From v3"
    assert c.get("/api/v1/personas/p-old").json()["profile_of"] == "self"         # column added by a later migration


def test_backup_listing_and_cli(client, settings, tmp_path, monkeypatch, capsys):
    populate(client)
    root = tmp_path / "backups"
    assert backup.list_backups(root) == []
    first = backup.create(settings, root)
    second = backup.create(settings, root)
    listed = backup.list_backups(root)
    assert [b["path"] for b in listed] == [second["path"], first["path"]] and listed[0]["files"] >= 2
    from scripts import backup as cli
    monkeypatch.setenv("TRIKAL_DB", str(settings.db_path))
    assert cli.main(["backup", "verify", first["path"]]) == 0 and "OK" in capsys.readouterr().out
    assert cli.main(["backup", "create", str(tmp_path / "cli")]) == 0
    assert "NOT encrypted" in capsys.readouterr().out
    assert cli.main(["backup"]) == 2
    from scripts import restore as rcli
    assert rcli.main(["restore"]) == 2
    capsys.readouterr()
    assert rcli.main(["restore", first["path"], "--to", str(tmp_path / "cli-restore" / "x.sqlite3")]) == 0
    assert json.loads(capsys.readouterr().out)["counts"]["personas"] == 1
    assert rcli.main(["restore", str(tmp_path / "nope")]) == 1


# ---- readiness ------------------------------------------------------------

def test_ready_reports_real_problems(client, settings):
    r = client.get("/api/v1/ready")
    assert r.status_code == 200 and r.json()["ready"] is True and all(r.json()["checks"].values())
    client.post("/api/v1/sources", files={"file": ("n.txt", b"A fictional note.")}, data={"title": "N"})
    conn = db.connect(settings.db_path)
    conn.execute("DELETE FROM embeddings")
    conn.commit()
    conn.close()
    r = client.get("/api/v1/ready")
    assert r.status_code == 503 and r.json()["checks"]["search_index_consistent"] is False
    assert r.json()["checks"]["database_reachable"] is True
    client.post("/api/v1/knowledge/reindex")
    assert client.get("/api/v1/ready").status_code == 200


def test_ready_and_health_need_no_token_and_reveal_nothing_private(tmp_path):
    c = TestClient(create_app(Settings(app_env="test", db_path=tmp_path / "t.sqlite3", api_token=TOKEN)))
    c.post("/api/v1/personas", json={"alias": "Secret alias", "consent_store_profile": True},
           headers={"Authorization": f"Bearer {TOKEN}"})
    for path in ("/api/v1/health", "/api/v1/ready"):
        r = c.get(path)
        assert r.status_code == 200 and "Secret" not in r.text and "counts" not in r.text
    assert c.get("/api/v1/system/status").status_code == 401


# ---- token guessing -------------------------------------------------------

def test_limiter_window_logic():
    now = [0.0]
    lim = FailedAuthLimiter(limit=3, window=60, clock=lambda: now[0])
    for _ in range(3):
        assert not lim.blocked("a")
        lim.record_failure("a")
    assert lim.blocked("a") and not lim.blocked("b")
    now[0] = 59.9
    assert lim.blocked("a")
    now[0] = 60.1
    assert not lim.blocked("a")


def test_repeated_wrong_tokens_are_throttled_per_address(tmp_path):
    app = create_app(Settings(app_env="test", db_path=tmp_path / "t.sqlite3", api_token=TOKEN))
    attacker = TestClient(app, client=("203.0.113.9", 5000))
    good = {"Authorization": f"Bearer {TOKEN}"}
    for _ in range(3):
        assert attacker.get("/api/v1/personas").status_code == 401                 # no header: not counted
    for i in range(10):
        assert attacker.get("/api/v1/personas", headers={"Authorization": f"Bearer wrong-{i}"}).status_code == 401
    r = attacker.get("/api/v1/personas", headers=good)
    assert r.status_code == 429 and r.json()["error"]["code"] == "too_many_attempts" and r.json()["error"]["retryable"]
    owner = TestClient(app, client=("198.51.100.7", 5000))
    assert owner.get("/api/v1/personas", headers=good).status_code == 200          # other addresses unaffected
    assert attacker.get("/api/v1/health").status_code == 200


# ---- access log -----------------------------------------------------------

def test_access_log_has_request_id_but_no_query_text_or_bodies(client, caplog):
    caplog.set_level(logging.INFO, logger="trikal.access")
    r = client.get("/api/v1/knowledge/search", params={"q": "very-private-search-words"})
    client.post("/api/v1/personas", json={"alias": "Private Alias Name", "consent_store_profile": True})
    lines = [rec.getMessage() for rec in caplog.records if rec.name == "trikal.access"]
    assert any(line.startswith("GET /api/v1/knowledge/search 200") and r.headers["X-Request-ID"] in line for line in lines)
    assert any(line.startswith("POST /api/v1/personas 201") for line in lines)
    joined = " ".join(lines)
    assert "very-private-search-words" not in joined and "Private Alias Name" not in joined and "?" not in joined


# ---- general request rate limit ---------------------------------------------------------------

def test_rate_limiter_window_arithmetic():
    from core.security import RequestRateLimiter
    t = [0.0]
    lim = RequestRateLimiter(limit=3, window=60.0, clock=lambda: t[0])
    assert [lim.allow("a")[0] for _ in range(3)] == [True, True, True]
    ok, wait = lim.allow("a")
    assert ok is False and 60 <= wait <= 61
    assert lim.allow("b") == (True, 0)                 # another address is unaffected
    t[0] = 59.9
    assert lim.allow("a")[0] is False
    t[0] = 60.1                                        # the oldest three have left the window
    assert [lim.allow("a")[0] for _ in range(3)] == [True, True, True]
    assert lim.allow("a")[0] is False
    off = RequestRateLimiter(limit=0)
    assert all(off.allow("a")[0] for _ in range(1000))


def test_general_rate_limit_answers_429_with_retry_after(tmp_path):
    from fastapi.testclient import TestClient
    from apps.api.main import create_app
    from core.config import ConfigError, Settings
    c = TestClient(create_app(Settings(app_env="test", db_path=tmp_path / "t.sqlite3", rate_limit_per_minute=5)))
    codes = [c.get("/api/v1/system/status").status_code for _ in range(7)]
    assert codes == [200] * 5 + [429] * 2
    r = c.get("/api/v1/system/status")
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1 and r.headers["X-Request-ID"]
    body = r.json()["error"]
    assert body["code"] == "rate_limited" and body["retryable"] is True
    assert c.get("/").status_code == 200               # the page itself is not rate limited
    with pytest.raises(ConfigError):
        Settings(app_env="test", db_path=tmp_path / "x.sqlite3", rate_limit_per_minute=-1)
