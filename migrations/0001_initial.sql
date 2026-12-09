-- TRIKAL AI schema v1 (Phase 01 engineering foundation).
-- IDs are UUID text; timestamps are UTC ISO-8601 text; every private row has an owner.
-- Immutable tables refuse UPDATE; DELETE stays possible so privacy deletion can cascade.

CREATE TABLE users(
  id TEXT PRIMARY KEY,
  display_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('owner')),
  status TEXT NOT NULL CHECK(status IN ('active','disabled')),
  created_at TEXT NOT NULL
);

CREATE TABLE personas(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  alias TEXT NOT NULL CHECK(length(alias) BETWEEN 1 AND 100),
  created_at TEXT NOT NULL
);
CREATE INDEX personas_owner ON personas(owner_id);

CREATE TABLE persona_versions(
  id TEXT PRIMARY KEY,
  persona_id TEXT NOT NULL REFERENCES personas(id) ON DELETE CASCADE,
  version_no INTEGER NOT NULL CHECK(version_no >= 1),
  data TEXT NOT NULL CHECK(json_valid(data)),
  schema_version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  UNIQUE(persona_id, version_no)
);
CREATE TRIGGER persona_versions_immutable BEFORE UPDATE ON persona_versions
BEGIN SELECT RAISE(ABORT, 'persona_versions rows are immutable'); END;

CREATE TABLE consents(
  id TEXT PRIMARY KEY,
  persona_id TEXT NOT NULL REFERENCES personas(id) ON DELETE CASCADE,
  purpose TEXT NOT NULL CHECK(purpose IN ('store_profile','image_processing','external_providers',
                                          'research_participation','anonymized_dataset','reminders')),
  policy_version TEXT NOT NULL,
  granted_at TEXT NOT NULL,
  revoked_at TEXT
);
CREATE INDEX consents_persona ON consents(persona_id);

CREATE TABLE sources(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 300),
  source_type TEXT NOT NULL,
  classification TEXT NOT NULL,
  review_state TEXT NOT NULL DEFAULT 'candidate' CHECK(review_state IN ('candidate','reviewed','rejected')),
  created_at TEXT NOT NULL
);
CREATE INDEX sources_owner ON sources(owner_id);

CREATE TABLE source_versions(
  id TEXT PRIMARY KEY,
  source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  version_no INTEGER NOT NULL CHECK(version_no >= 1),
  sha256 TEXT NOT NULL,
  filename TEXT,
  byte_length INTEGER,
  coverage TEXT NOT NULL CHECK(json_valid(coverage)),
  raw_object_retained INTEGER NOT NULL DEFAULT 0 CHECK(raw_object_retained IN (0,1)),
  created_at TEXT NOT NULL,
  UNIQUE(source_id, version_no),
  UNIQUE(owner_id, sha256)
);

CREATE TABLE chunks(
  id INTEGER PRIMARY KEY,
  source_version_id TEXT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
  locator TEXT NOT NULL,
  body TEXT NOT NULL
);
CREATE INDEX chunks_version ON chunks(source_version_id);
CREATE VIRTUAL TABLE chunk_fts USING fts5(body, content='chunks', content_rowid='id');
CREATE TRIGGER chunks_ai AFTER INSERT ON chunks
BEGIN INSERT INTO chunk_fts(rowid, body) VALUES(new.id, new.body); END;
CREATE TRIGGER chunks_ad AFTER DELETE ON chunks
BEGIN INSERT INTO chunk_fts(chunk_fts, rowid, body) VALUES('delete', old.id, old.body); END;

CREATE TABLE graph_edges(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  subject TEXT NOT NULL CHECK(length(subject) >= 1),
  predicate TEXT NOT NULL CHECK(length(predicate) >= 1),
  object TEXT NOT NULL CHECK(length(object) >= 1),
  locator TEXT NOT NULL CHECK(length(locator) >= 1),
  status TEXT NOT NULL DEFAULT 'candidate' CHECK(status IN ('candidate','reviewed','rejected')),
  recorded_at TEXT NOT NULL
);
CREATE INDEX graph_edges_owner ON graph_edges(owner_id);

CREATE TABLE chart_runs(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  persona_id TEXT REFERENCES personas(id) ON DELETE CASCADE,
  input TEXT NOT NULL CHECK(json_valid(input)),
  settings TEXT NOT NULL CHECK(json_valid(settings)),
  result TEXT NOT NULL CHECK(json_valid(result)),
  calculation_hash TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TRIGGER chart_runs_immutable BEFORE UPDATE ON chart_runs
BEGIN SELECT RAISE(ABORT, 'chart_runs rows are immutable'); END;

CREATE TABLE forecasts(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  persona_id TEXT NOT NULL REFERENCES personas(id) ON DELETE CASCADE,
  persona_version_id TEXT NOT NULL REFERENCES persona_versions(id) ON DELETE CASCADE,
  prior_forecast_id TEXT UNIQUE REFERENCES forecasts(id) ON DELETE CASCADE,
  question TEXT NOT NULL CHECK(length(question) >= 1),
  criteria TEXT NOT NULL CHECK(length(criteria) >= 1),
  window_start TEXT,
  deadline TEXT NOT NULL,
  category TEXT NOT NULL CHECK(category IN ('traditional','experimental','scenario')),
  probability REAL CHECK(probability IS NULL OR (probability >= 0 AND probability <= 1)),
  baseline REAL CHECK(baseline IS NULL OR (baseline >= 0 AND baseline <= 1)),
  basis TEXT NOT NULL CHECK(length(basis) >= 1),
  created_at TEXT NOT NULL,
  CHECK(probability IS NULL OR category = 'experimental')
);
CREATE INDEX forecasts_owner ON forecasts(owner_id);
CREATE TRIGGER forecasts_immutable BEFORE UPDATE ON forecasts
BEGIN SELECT RAISE(ABORT, 'forecasts rows are immutable; register a revision instead'); END;

CREATE TABLE outcomes(
  forecast_id TEXT PRIMARY KEY REFERENCES forecasts(id) ON DELETE CASCADE,
  occurred INTEGER NOT NULL CHECK(occurred IN (0,1)),
  evidence TEXT NOT NULL CHECK(length(evidence) >= 1),
  verification_class TEXT NOT NULL CHECK(verification_class IN ('user-reported','independently-verified')),
  actual_date TEXT,
  created_at TEXT NOT NULL
);
CREATE TRIGGER outcomes_immutable BEFORE UPDATE ON outcomes
BEGIN SELECT RAISE(ABORT, 'outcomes rows are immutable'); END;

CREATE TABLE audit_events(
  id TEXT PRIMARY KEY,
  actor_id TEXT NOT NULL,
  action TEXT NOT NULL,
  target_type TEXT NOT NULL,
  target_id TEXT,
  at TEXT NOT NULL,
  details TEXT NOT NULL CHECK(json_valid(details))
);
CREATE INDEX audit_events_at ON audit_events(at);
