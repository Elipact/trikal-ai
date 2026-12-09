-- Schema v4 (Phase 05 knowledge graph): typed entities with aliases, reified claims with
-- provenance and two time axes, and links between claims (supports / contradicts / derived-from).
-- The older free-text `graph_edges` table is kept; its rows are copied into claims at startup.

CREATE TABLE entities(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  type TEXT NOT NULL,
  name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 200),
  canonical_key TEXT NOT NULL,
  merged_into TEXT REFERENCES entities(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  UNIQUE(owner_id, type, canonical_key)
);
CREATE INDEX entities_owner ON entities(owner_id, type);

CREATE TABLE entity_aliases(
  id TEXT PRIMARY KEY,
  entity_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  alias TEXT NOT NULL CHECK(length(alias) BETWEEN 1 AND 200),
  alias_key TEXT NOT NULL,
  note TEXT,
  created_at TEXT NOT NULL,
  UNIQUE(entity_id, alias_key)
);
CREATE INDEX entity_aliases_key ON entity_aliases(alias_key);

CREATE TABLE claims(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  subject_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  predicate TEXT NOT NULL,
  predicate_label TEXT,
  object_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  claim_type TEXT NOT NULL CHECK(claim_type IN ('calculation-definition','traditional-interpretation',
                                               'commentary','empirical-finding','hypothesis')),
  school TEXT,
  statement TEXT,
  source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  source_version_id TEXT NOT NULL,
  locator TEXT NOT NULL CHECK(length(locator) >= 1),
  status TEXT NOT NULL DEFAULT 'candidate' CHECK(status IN ('candidate','reviewed','rejected','superseded')),
  valid_from TEXT,
  valid_to TEXT,
  recorded_at TEXT NOT NULL,
  superseded_at TEXT,
  superseded_by TEXT REFERENCES claims(id) ON DELETE SET NULL,
  extractor TEXT NOT NULL DEFAULT 'user',
  reviewed_at TEXT,
  review_note TEXT,
  ontology_version INTEGER NOT NULL,
  legacy_edge_id TEXT UNIQUE,
  CHECK(valid_from IS NULL OR valid_to IS NULL OR valid_from <= valid_to)
);
CREATE INDEX claims_owner ON claims(owner_id, status);
CREATE INDEX claims_subject ON claims(subject_id);
CREATE INDEX claims_object ON claims(object_id);
CREATE INDEX claims_source ON claims(source_id);

CREATE TABLE claim_links(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  from_claim_id TEXT NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
  to_claim_id TEXT NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
  relation TEXT NOT NULL CHECK(relation IN ('supports','contradicts','derived-from')),
  note TEXT,
  created_at TEXT NOT NULL,
  UNIQUE(from_claim_id, to_claim_id, relation),
  CHECK(from_claim_id <> to_claim_id)
);
