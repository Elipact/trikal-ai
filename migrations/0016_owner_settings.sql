-- Schema v16: decisions the owner records in the Setup tab (for example the licence decision).
-- Every change is also written to the audit trail.

CREATE TABLE owner_settings(
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  key TEXT NOT NULL,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY(owner_id, key)
);
