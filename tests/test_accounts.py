"""E-mail and password sign-in: the admin is created from settings with a temporary password, must change it at the
first sign-in before anything else works, sessions need the CSRF token to change data, wrong passwords lock the
account, the API token keeps working, and nothing secret is stored or returned in plain form. All data fictional."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from core.config import ConfigError, Settings
from services import accounts as A

TOKEN = "t" * 40
EMAIL = "owner@example.test"
TEMP = "Temp-Pass-2026-abc"
NEW = "My own secret 42!"


@pytest.fixture()
def app_settings(tmp_path):
    return Settings(app_env="test", db_path=tmp_path / "a.sqlite3", api_token=TOKEN,
                    admin_email=EMAIL, admin_temp_password=TEMP)


@pytest.fixture()
def web(app_settings):
    return TestClient(create_app(app_settings))


def login(web, password=TEMP, email=EMAIL):
    return web.post("/api/v1/auth/login", json={"email": email, "password": password})


def test_password_hashing():
    h = A.hash_password("correct horse")
    assert h.startswith("scrypt$16384$8$1$") and "correct horse" not in h
    assert A.verify_password("correct horse", h) and not A.verify_password("wrong horse", h)
    assert A.hash_password("correct horse") != h                    # salted
    assert not A.verify_password("x", "garbage") and not A.verify_password("x", "md5$1$2$3$4$5")


def test_admin_is_created_once_with_only_a_hash_stored(web, app_settings):
    conn = sqlite3.connect(app_settings.db_path)
    rows = conn.execute("SELECT email, password_hash, must_change_password FROM login_accounts").fetchall()
    assert len(rows) == 1 and rows[0][0] == EMAIL and rows[0][2] == 1 and TEMP not in rows[0][1]
    conn.close()
    # starting again with the same settings does not reset the account
    create_app(app_settings)
    conn = sqlite3.connect(app_settings.db_path)
    assert conn.execute("SELECT count(*) FROM login_accounts").fetchone()[0] == 1
    conn.close()


def test_first_sign_in_forces_a_password_change(web, app_settings):
    assert web.get("/api/v1/personas").status_code == 401           # no token, no cookie
    r = login(web)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["must_change_password"] is True and body["email"] == EMAIL and body["csrf_token"]
    assert "token" not in body and A.COOKIE in r.cookies
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    # with the temporary password only the account routes work
    r = web.get("/api/v1/personas")
    assert r.status_code == 403 and r.json()["error"]["code"] == "password_change_required"
    assert web.get("/api/v1/auth/me").json()["must_change_password"] is True
    csrf = body["csrf_token"]
    # wrong current password, too-short and same-as-email passwords are refused
    bad = [({"current_password": "nope-nope-1", "new_password": NEW}, 401),
           ({"current_password": TEMP, "new_password": "short"}, 422),
           ({"current_password": TEMP, "new_password": EMAIL}, 422),
           ({"current_password": TEMP, "new_password": TEMP}, 422),
           ({"current_password": TEMP, "new_password": "aaaaaaaaaaaa"}, 422)]
    for payload, code in bad:
        assert web.post("/api/v1/auth/change-password", json=payload, headers={"X-CSRF-Token": csrf}).status_code == code
    r = web.post("/api/v1/auth/change-password", json={"current_password": TEMP, "new_password": NEW},
                 headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    assert r.json()["must_change_password"] is False
    new_csrf = r.json()["csrf_token"]
    assert new_csrf != csrf
    # now the whole app works with the session
    assert web.get("/api/v1/personas").status_code == 200
    # the temporary password no longer works; the new one does
    web.cookies.clear()
    assert login(web).status_code == 401
    assert login(web, NEW).json()["must_change_password"] is False


def test_csrf_is_required_for_changes_with_a_session(web):
    csrf = login(web).json()["csrf_token"]
    csrf = web.post("/api/v1/auth/change-password", json={"current_password": TEMP, "new_password": NEW},
                    headers={"X-CSRF-Token": csrf}).json()["csrf_token"]
    r = web.post("/api/v1/assistant/chats", json={})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    assert web.post("/api/v1/assistant/chats", json={}, headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert web.post("/api/v1/assistant/chats", json={}, headers={"X-CSRF-Token": csrf}).status_code == 201


def test_password_change_signs_out_other_sessions(app_settings):
    a, b = TestClient(create_app(app_settings)), TestClient(create_app(app_settings))
    csrf = login(a).json()["csrf_token"]
    login(b)
    a.post("/api/v1/auth/change-password", json={"current_password": TEMP, "new_password": NEW},
           headers={"X-CSRF-Token": csrf})
    r = b.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_expired"


def test_wrong_passwords_lock_the_account_and_unknown_email_looks_the_same(web, app_settings, monkeypatch):
    unknown = login(web, email="nobody@example.test")
    wrong = login(web, password="not-the-password")
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["error"]["message"] == wrong.json()["error"]["message"] == "Wrong e-mail or password"
    # a fresh limiter per address would stop us first; lift it to reach the account lock
    web.app.state.auth_limiter.limit = 1000
    for _ in range(A.MAX_FAILED - 1):
        login(web, password="still-wrong-pass")
    r = login(web)                                                 # right password, but locked now
    assert r.status_code == 429 and r.json()["error"]["code"] == "account_locked"


def test_logout_and_token_access_still_work(web):
    csrf = login(web).json()["csrf_token"]
    assert web.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf}).json() == {"signed_out": True}
    assert web.get("/api/v1/auth/me").status_code == 401
    web.cookies.clear()
    h = {"Authorization": "Bearer " + TOKEN}
    assert web.get("/api/v1/personas", headers=h).status_code == 200
    assert web.get("/api/v1/auth/me", headers=h).json() == {"signed_in_with": "token"}
    r = web.post("/api/v1/auth/change-password", headers=h, json={"current_password": TEMP, "new_password": NEW})
    assert r.status_code == 400


def test_settings_validation(tmp_path):
    with pytest.raises(ConfigError):
        Settings(app_env="test", db_path=tmp_path / "x.sqlite3", admin_email="not-an-email")
    with pytest.raises(ConfigError):
        Settings(app_env="test", db_path=tmp_path / "x.sqlite3", admin_email=EMAIL, admin_temp_password="short")
    s = Settings(app_env="test", db_path=tmp_path / "x.sqlite3", admin_email=EMAIL, admin_temp_password=TEMP)
    assert TEMP not in repr(s)
