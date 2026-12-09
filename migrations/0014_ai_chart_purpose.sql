-- Schema v14: an AI request no longer has to be about a source passage. The owner allowed a second
-- purpose: plain-language explanation of a chart's calculated facts (no name, no birth date, time or place).
-- The table is rebuilt because SQLite cannot relax NOT NULL in place; rows and rules are kept.

CREATE TABLE ai_requests_v14(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  purpose TEXT NOT NULL,
  provider TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('prepared','answered','cancelled','failed')),
  source_id TEXT REFERENCES sources(id) ON DELETE CASCADE,
  chunk_id INTEGER,
  locator TEXT NOT NULL,
  passage_sent TEXT NOT NULL,
  prompt TEXT NOT NULL,
  prompt_sha256 TEXT NOT NULL,
  redactions INTEGER NOT NULL DEFAULT 0,
  response TEXT,
  failure TEXT,
  cost REAL NOT NULL DEFAULT 0 CHECK(cost >= 0),
  accepted TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(accepted)),
  created_at TEXT NOT NULL,
  answered_at TEXT,
  CHECK(purpose <> 'claim_extraction' OR (source_id IS NOT NULL AND chunk_id IS NOT NULL))
);
INSERT INTO ai_requests_v14 SELECT id, owner_id, purpose, provider, status, source_id, chunk_id, locator, passage_sent,
  prompt, prompt_sha256, redactions, response, failure, cost, accepted, created_at, answered_at FROM ai_requests;
DROP TABLE ai_requests;
ALTER TABLE ai_requests_v14 RENAME TO ai_requests;
CREATE INDEX ai_requests_owner ON ai_requests(owner_id, created_at);
CREATE TRIGGER ai_requests_prompt_immutable
BEFORE UPDATE OF prompt, prompt_sha256, passage_sent, purpose, provider, source_id, chunk_id, created_at ON ai_requests
BEGIN SELECT RAISE(ABORT, 'what was prepared for sending cannot be changed afterwards'); END;
