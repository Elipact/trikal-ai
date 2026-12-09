-- Schema v6 (Phase 08 rule intelligence): rules and their immutable versions.
-- A rule version holds a condition tree in a small whitelisted JSON language; nothing in it is code.
-- Only a version a person has reviewed against its cited source is evaluated by default.

CREATE TABLE rules(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  rule_key TEXT NOT NULL CHECK(length(rule_key) BETWEEN 1 AND 80),
  title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 200),
  school TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('yoga','dosha','strength','general')),
  created_at TEXT NOT NULL,
  UNIQUE(owner_id, rule_key)
);

CREATE TABLE rule_versions(
  id TEXT PRIMARY KEY,
  rule_id TEXT NOT NULL REFERENCES rules(id) ON DELETE CASCADE,
  version_no INTEGER NOT NULL CHECK(version_no >= 1),
  condition_ast TEXT NOT NULL CHECK(json_valid(condition_ast)),
  exceptions TEXT NOT NULL CHECK(json_valid(exceptions)),
  interpretation TEXT,
  source_id TEXT REFERENCES sources(id) ON DELETE SET NULL,
  source_version_id TEXT,
  locator TEXT,
  status TEXT NOT NULL DEFAULT 'candidate' CHECK(status IN ('candidate','reviewed','rejected','superseded')),
  empirical_status TEXT NOT NULL DEFAULT 'untested' CHECK(empirical_status IN ('untested')),
  extractor TEXT NOT NULL DEFAULT 'user',
  review_note TEXT,
  reviewed_at TEXT,
  created_at TEXT NOT NULL,
  UNIQUE(rule_id, version_no)
);
CREATE TRIGGER rule_versions_content_immutable BEFORE UPDATE OF condition_ast, exceptions, interpretation,
  locator, version_no, rule_id ON rule_versions
BEGIN SELECT RAISE(ABORT, 'rule version content is immutable; add a new version'); END;
