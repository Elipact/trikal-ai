"""E-mail and password sign-in for the owner (spec F-12), alongside the API token.

- The first admin account is created at start-up from TRIKAL_ADMIN_EMAIL and TRIKAL_ADMIN_TEMP_PASSWORD, only when
  no account with that e-mail exists, so the variables can stay set without ever resetting a changed password.
- A temporary password must be changed at the first sign-in: until then the session may only read who is signed in,
  change the password, or sign out.
- Passwords: scrypt (N=2^14, r=8, p=1, 16-byte salt). Sessions: a random token in an HttpOnly, SameSite=Strict cookie;
  only its SHA-256 is stored. Requests that change data with a session cookie must send the session's CSRF token.
- Five wrong passwords lock the account for 15 minutes. Wrong e-mail and wrong password give the same answer.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from core import db
from core.errors import ApiError, invalid

COOKIE = "trikal_session"
SESSION_HOURS = 24
MAX_FAILED = 5
LOCK_MINUTES = 15
MIN_PASSWORD, MAX_PASSWORD = 10, 200
_N, _R, _P = 2 ** 14, 8, 1
# a fixed hash to verify against when the e-mail is unknown, so both cases take the same time
_DUMMY = None


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    b = lambda x: base64.b64encode(x).decode("ascii")  # noqa: E731
    return f"scrypt${_N}${_R}${_P}${b(salt)}${b(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        want = base64.b64decode(digest)
        got = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(want))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, want)


def _dummy() -> str:
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password(secrets.token_urlsafe(16))
    return _DUMMY


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _token_id(token: str) -> str:
    return hashlib.sha256(token.encode("ascii", "replace")).hexdigest()


def check_new_password(password: str, email: str = "") -> None:
    if not isinstance(password, str) or not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise invalid(f"The password must be {MIN_PASSWORD} to {MAX_PASSWORD} characters", "new_password")
    if password.strip() != password:
        raise invalid("The password must not start or end with a space", "new_password")
    if email and password.casefold() in (email.casefold(), email.split("@")[0].casefold()):
        raise invalid("The password must not be your e-mail address", "new_password")
    if len(set(password)) < 5:
        raise invalid("The password is too simple; use more different characters", "new_password")


def bootstrap_admin(conn: sqlite3.Connection, email: str | None, temp_password: str | None) -> bool:
    """Create the admin account if it does not exist yet. Returns True when it was created."""
    if not email or not temp_password:
        return False
    if db.one(conn, "SELECT 1 AS x FROM login_accounts WHERE email=?", (email,)):
        return False
    ts = db.now()
    aid = db.new_id()
    conn.execute("INSERT INTO login_accounts(id,user_id,email,password_hash,must_change_password,created_at,updated_at) "
                 "VALUES(?,?,?,?,1,?,?)", (aid, db.local_owner_id(conn), email.strip(), hash_password(temp_password),
                                           ts, ts))
    db.audit(conn, db.local_owner_id(conn), "account.bootstrap", "login_account", aid, {})
    return True


def _new_session(conn: sqlite3.Connection, account_id: str) -> dict:
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    now = _now()
    conn.execute("INSERT INTO login_sessions(id,account_id,csrf_token,created_at,expires_at,last_seen_at) "
                 "VALUES(?,?,?,?,?,?)", (_token_id(token), account_id, csrf, now.isoformat(),
                                         (now + timedelta(hours=SESSION_HOURS)).isoformat(), now.isoformat()))
    return {"token": token, "csrf_token": csrf}


def _public(acc: dict) -> dict:
    return {"email": acc["email"], "must_change_password": bool(acc["must_change_password"]),
            "last_login_at": acc.get("last_login_at"), "password_changed_at": acc.get("password_changed_at")}


def login(conn: sqlite3.Connection, email: str, password: str) -> dict:
    """Returns {"token", "csrf_token", "account"}; raises 401 for any wrong detail, 429 while locked."""
    acc = db.one(conn, "SELECT * FROM login_accounts WHERE email=?", ((email or "").strip(),))
    if acc and acc["locked_until"] and acc["locked_until"] > _now().isoformat():
        raise ApiError(429, "account_locked", f"Too many wrong passwords. Try again after {LOCK_MINUTES} minutes",
                       retryable=True)
    ok = verify_password(password or "", acc["password_hash"] if acc else _dummy())
    if not acc or not ok:
        if acc:
            fails = acc["failed_attempts"] + 1
            locked = (_now() + timedelta(minutes=LOCK_MINUTES)).isoformat() if fails >= MAX_FAILED else None
            conn.execute("UPDATE login_accounts SET failed_attempts=?, locked_until=? WHERE id=?",
                         (0 if locked else fails, locked, acc["id"]))
            db.audit(conn, acc["user_id"], "account.login_failed", "login_account", acc["id"],
                     {"locked": bool(locked)})
            conn.commit()                       # keep the count even though the request fails
        raise ApiError(401, "wrong_login", "Wrong e-mail or password")
    ts = db.now()
    conn.execute("UPDATE login_accounts SET failed_attempts=0, locked_until=NULL, last_login_at=? WHERE id=?",
                 (ts, acc["id"]))
    conn.execute("DELETE FROM login_sessions WHERE expires_at < ?", (ts,))
    session = _new_session(conn, acc["id"])
    db.audit(conn, acc["user_id"], "account.login", "login_account", acc["id"], {})
    acc["last_login_at"] = ts
    return session | {"account": _public(acc)}


def session(conn: sqlite3.Connection, token: str | None) -> dict | None:
    """The signed-in account for a session token, or None if missing, unknown or expired."""
    if not token or len(token) > 200:
        return None
    row = db.one(conn, "SELECT s.id AS session_id, s.csrf_token, s.expires_at, a.* FROM login_sessions s "
                       "JOIN login_accounts a ON a.id=s.account_id WHERE s.id=?", (_token_id(token),))
    if not row or row["expires_at"] <= _now().isoformat():
        return None
    return row


def me(row: dict) -> dict:
    return _public(row) | {"csrf_token": row["csrf_token"]}


def change_password(conn: sqlite3.Connection, row: dict, current: str, new: str) -> dict:
    """Checks the current password, stores the new one, signs out every other session and starts a fresh one."""
    if not verify_password(current or "", row["password_hash"]):
        raise ApiError(401, "wrong_password", "The current password is wrong", field="current_password")
    check_new_password(new, row["email"])
    if hmac.compare_digest(current.encode(), new.encode()):
        raise invalid("The new password must be different from the current one", "new_password")
    ts = db.now()
    conn.execute("UPDATE login_accounts SET password_hash=?, must_change_password=0, password_changed_at=?, "
                 "updated_at=? WHERE id=?", (hash_password(new), ts, ts, row["id"]))
    conn.execute("DELETE FROM login_sessions WHERE account_id=?", (row["id"],))
    fresh = _new_session(conn, row["id"])
    db.audit(conn, row["user_id"], "account.password_changed", "login_account", row["id"], {})
    acc = db.one(conn, "SELECT * FROM login_accounts WHERE id=?", (row["id"],))
    return fresh | {"account": _public(acc)}


def logout(conn: sqlite3.Connection, token: str | None) -> None:
    if token:
        conn.execute("DELETE FROM login_sessions WHERE id=?", (_token_id(token),))
