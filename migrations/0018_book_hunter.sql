-- Schema v18: Book Hunter. Catalogue searches, their normalised results, and rights-checked
-- downloads that feed the existing ingestion pipeline. New tables only; nothing existing changes.

CREATE TABLE book_hunt_searches(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  query_json TEXT NOT NULL CHECK(json_valid(query_json)),
  status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','partial','failed','cancelled')),
  stage TEXT NOT NULL DEFAULT 'queued',
  steps_total INTEGER NOT NULL DEFAULT 0 CHECK(steps_total >= 0),
  steps_done INTEGER NOT NULL DEFAULT 0 CHECK(steps_done >= 0),
  provider_status_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(provider_status_json)),
  result_count INTEGER NOT NULL DEFAULT 0 CHECK(result_count >= 0),
  merged_count INTEGER NOT NULL DEFAULT 0 CHECK(merged_count >= 0),
  cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0,1)),
  error_code TEXT,
  error_message TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE INDEX book_hunt_searches_owner ON book_hunt_searches(owner_id, created_at DESC);
CREATE INDEX book_hunt_searches_status ON book_hunt_searches(status);

CREATE TABLE book_hunt_results(
  id TEXT PRIMARY KEY,
  search_id TEXT NOT NULL REFERENCES book_hunt_searches(id) ON DELETE CASCADE,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  rank INTEGER NOT NULL,
  provider TEXT NOT NULL,
  external_id TEXT NOT NULL,
  title TEXT NOT NULL,
  authors_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(authors_json)),
  publisher TEXT,
  year TEXT,
  year_num INTEGER,
  language TEXT,
  subjects_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(subjects_json)),
  isbns_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(isbns_json)),
  description TEXT,
  landing_url TEXT NOT NULL,
  download_url TEXT,
  file_format TEXT,
  file_size INTEGER,
  license_name TEXT,
  license_url TEXT,
  rights_evidence TEXT,
  availability TEXT NOT NULL DEFAULT 'unknown',
  download_eligibility TEXT NOT NULL
    CHECK(download_eligibility IN ('eligible','review_required','not_available','restricted')),
  eligibility_reason TEXT NOT NULL,
  also_found_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(also_found_json)),
  raw_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(raw_json)),
  created_at TEXT NOT NULL,
  UNIQUE(search_id, provider, external_id)
);
CREATE INDEX book_hunt_results_search ON book_hunt_results(owner_id, search_id, rank);
CREATE INDEX book_hunt_results_eligible ON book_hunt_results(owner_id, search_id, download_eligibility);

CREATE TABLE book_hunt_downloads(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  search_id TEXT NOT NULL REFERENCES book_hunt_searches(id) ON DELETE CASCADE,
  result_id TEXT NOT NULL REFERENCES book_hunt_results(id) ON DELETE CASCADE,
  provider TEXT NOT NULL,
  external_id TEXT NOT NULL,
  file_format TEXT,
  status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed','skipped','cancelled')),
  stage TEXT NOT NULL DEFAULT 'queued',
  bytes_total INTEGER,
  bytes_received INTEGER NOT NULL DEFAULT 0 CHECK(bytes_received >= 0),
  sha256 TEXT,
  attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts >= 0),
  retryable INTEGER CHECK(retryable IN (0,1)),
  cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0,1)),
  ingestion_job_id TEXT REFERENCES ingestion_jobs(id) ON DELETE SET NULL,
  source_id TEXT REFERENCES sources(id) ON DELETE SET NULL,
  rights_note TEXT,
  error_code TEXT,
  error_message TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  finished_at TEXT,
  UNIQUE(owner_id, provider, external_id)
);
CREATE INDEX book_hunt_downloads_owner ON book_hunt_downloads(owner_id, created_at DESC);
CREATE INDEX book_hunt_downloads_status ON book_hunt_downloads(status, created_at);
