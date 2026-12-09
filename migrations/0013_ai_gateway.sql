-- Schema v13 (Phase 11 groundwork): one gate for anything that would go to an AI model.
-- No automated provider is configured by this migration or by the code that ships with it.

CREATE TABLE ai_policy(
  owner_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  allow_automated INTEGER NOT NULL DEFAULT 0 CHECK(allow_automated IN (0,1)),
  allowed_purposes TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(allowed_purposes)),
  monthly_budget REAL NOT NULL DEFAULT 0 CHECK(monthly_budget >= 0),
  currency TEXT NOT NULL DEFAULT 'USD',
  updated_at TEXT NOT NULL
);

CREATE TABLE ai_requests(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  purpose TEXT NOT NULL,
  provider TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('prepared','answered','cancelled','failed')),
  source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  chunk_id INTEGER NOT NULL,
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
  answered_at TEXT
);
CREATE INDEX ai_requests_owner ON ai_requests(owner_id, created_at);
CREATE TRIGGER ai_requests_prompt_immutable
BEFORE UPDATE OF prompt, prompt_sha256, passage_sent, purpose, provider, source_id, chunk_id, created_at ON ai_requests
BEGIN SELECT RAISE(ABORT, 'what was prepared for sending cannot be changed afterwards'); END;
