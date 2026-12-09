-- Schema v10 (Phase 16 controlled learning): feedback and proposals for change.
-- Nothing in these tables changes behaviour; they record what was noticed, proposed, checked
-- and decided. Rejected proposals are kept on purpose.

CREATE TABLE feedback(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  type TEXT NOT NULL,
  target_type TEXT NOT NULL,
  target_id TEXT,
  text TEXT NOT NULL CHECK(length(text) >= 1),
  details TEXT NOT NULL CHECK(json_valid(details)),
  status TEXT NOT NULL CHECK(status IN ('open','triaged','resolved','rejected')),
  resolution TEXT,
  created_at TEXT NOT NULL,
  resolved_at TEXT
);
CREATE INDEX feedback_owner ON feedback(owner_id, status);
CREATE TRIGGER feedback_content_immutable BEFORE UPDATE OF type, target_type, target_id, text, details, created_at
  ON feedback
BEGIN SELECT RAISE(ABORT, 'feedback content is immutable; only its status can change'); END;

CREATE TABLE learning_candidates(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  rationale TEXT NOT NULL,
  proposed_change TEXT NOT NULL CHECK(json_valid(proposed_change)),
  proposed_by TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('candidate','evaluated','approved','rejected')),
  evaluation TEXT CHECK(evaluation IS NULL OR json_valid(evaluation)),
  decision_note TEXT,
  decided_at TEXT,
  overrode_evaluation INTEGER NOT NULL DEFAULT 0 CHECK(overrode_evaluation IN (0,1)),
  applied_reference TEXT,
  applied_at TEXT,
  created_at TEXT NOT NULL,
  CHECK(status <> 'approved' OR evaluation IS NOT NULL)
);
CREATE INDEX learning_candidates_owner ON learning_candidates(owner_id, status);
CREATE TRIGGER learning_candidates_content_immutable BEFORE UPDATE OF kind, title, rationale, proposed_change,
  proposed_by, created_at ON learning_candidates
BEGIN SELECT RAISE(ABORT, 'a proposal cannot be rewritten; propose a new one'); END;
CREATE TRIGGER learning_candidates_decision_final BEFORE UPDATE OF status ON learning_candidates
  WHEN old.status IN ('approved','rejected')
BEGIN SELECT RAISE(ABORT, 'a decided proposal cannot change status'); END;

CREATE TABLE candidate_feedback(
  candidate_id TEXT NOT NULL REFERENCES learning_candidates(id) ON DELETE CASCADE,
  feedback_id TEXT NOT NULL REFERENCES feedback(id) ON DELETE CASCADE,
  PRIMARY KEY(candidate_id, feedback_id)
);
