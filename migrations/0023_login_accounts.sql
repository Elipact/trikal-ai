-- Schema v23: e-mail and password sign-in for the owner, next to the API token.
-- Passwords are stored only as scrypt hashes. Sessions are stored only as SHA-256 hashes of their tokens,
-- so a copy of the database does not let anyone sign in. Personal data: the e-mail address; deleted with the owner.

CREATE TABLE login_accounts(
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  email TEXT NOT NULL COLLATE NOCASE UNIQUE,
  password_hash TEXT NOT NULL,
  must_change_password INTEGER NOT NULL DEFAULT 1 CHECK(must_change_password IN (0,1)),
  failed_attempts INTEGER NOT NULL DEFAULT 0,
  locked_until TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  password_changed_at TEXT,
  last_login_at TEXT
);

CREATE TABLE login_sessions(
  id TEXT PRIMARY KEY,                 -- SHA-256 of the session token; the token itself is never stored
  account_id TEXT NOT NULL REFERENCES login_accounts(id) ON DELETE CASCADE,
  csrf_token TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL
);
CREATE INDEX login_sessions_account ON login_sessions(account_id);
