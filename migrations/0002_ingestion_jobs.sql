-- Schema v2 (Phase 03 Knowledge Studio): stored objects, ingestion jobs with steps,
-- source origin URL and link from a source version to its retained original.

CREATE TABLE objects(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  sha256 TEXT NOT NULL,
  byte_length INTEGER NOT NULL CHECK(byte_length >= 0),
  media_type TEXT,
  storage_key TEXT NOT NULL,
  retention TEXT NOT NULL CHECK(retention IN ('temporary','retained')),
  rights_note TEXT,
  created_at TEXT NOT NULL,
  UNIQUE(owner_id, sha256)
);

ALTER TABLE sources ADD COLUMN origin_url TEXT;
ALTER TABLE source_versions ADD COLUMN object_id TEXT REFERENCES objects(id) ON DELETE SET NULL;

CREATE TABLE ingestion_jobs(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK(kind IN ('upload','url')),
  status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed','cancelled')),
  stage TEXT NOT NULL DEFAULT 'received',
  title TEXT NOT NULL,
  classification TEXT NOT NULL,
  filename TEXT,
  url TEXT,
  target_source_id TEXT REFERENCES sources(id) ON DELETE SET NULL,
  object_id TEXT REFERENCES objects(id) ON DELETE SET NULL,
  retain_original INTEGER NOT NULL DEFAULT 0 CHECK(retain_original IN (0,1)),
  rights_note TEXT,
  source_id TEXT REFERENCES sources(id) ON DELETE SET NULL,
  source_version_id TEXT,
  duplicate INTEGER NOT NULL DEFAULT 0 CHECK(duplicate IN (0,1)),
  attempts INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 3,
  cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0,1)),
  error_code TEXT,
  error_message TEXT,
  retryable INTEGER CHECK(retryable IN (0,1)),
  coverage TEXT CHECK(coverage IS NULL OR json_valid(coverage)),
  idempotency_key TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  finished_at TEXT,
  UNIQUE(owner_id, idempotency_key)
);
CREATE INDEX ingestion_jobs_status ON ingestion_jobs(status, created_at);

CREATE TABLE job_steps(
  id INTEGER PRIMARY KEY,
  job_id TEXT NOT NULL REFERENCES ingestion_jobs(id) ON DELETE CASCADE,
  attempt INTEGER NOT NULL,
  stage TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('ok','failed','skipped')),
  detail TEXT NOT NULL CHECK(json_valid(detail)),
  at TEXT NOT NULL
);
CREATE INDEX job_steps_job ON job_steps(job_id);
