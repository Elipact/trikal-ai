-- Schema v8 (Phase 12 reporting): immutable report snapshots.
-- A report stores exactly what was assembled, with a hash of its content. Regenerating makes a
-- new row that points at the one it replaces; the old one is kept until the owner deletes it.

CREATE TABLE reports(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  persona_id TEXT REFERENCES personas(id) ON DELETE CASCADE,
  persona_version_id TEXT,
  depth TEXT NOT NULL CHECK(depth IN ('concise','standard','research')),
  language TEXT NOT NULL CHECK(language IN ('hinglish','hi','en')),
  manifest TEXT NOT NULL CHECK(json_valid(manifest)),
  content TEXT NOT NULL CHECK(json_valid(content)),
  content_sha256 TEXT NOT NULL,
  regenerated_from TEXT REFERENCES reports(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX reports_owner ON reports(owner_id, created_at);
CREATE TRIGGER reports_immutable BEFORE UPDATE OF content, manifest, content_sha256, depth, language,
  persona_id, persona_version_id, created_at ON reports
BEGIN SELECT RAISE(ABORT, 'reports are immutable; generate a new one'); END;
