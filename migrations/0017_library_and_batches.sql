-- Schema v17: book details on sources, and AI batches that process every passage of a source.

ALTER TABLE sources ADD COLUMN metadata TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(metadata));
ALTER TABLE ai_requests ADD COLUMN batch_id TEXT;
CREATE INDEX ai_requests_batch ON ai_requests(batch_id);

CREATE TABLE ai_batches(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  source_version_id TEXT NOT NULL,
  purpose TEXT NOT NULL,
  provider TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('queued','running','stopping','stopped','paused','done')),
  total INTEGER NOT NULL CHECK(total >= 0),
  stop_reason TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX ai_batches_owner ON ai_batches(owner_id, created_at);
