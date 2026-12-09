-- Schema v11 (Phase 15 research lab): preregistered experiments and the forecasts enrolled in them.
-- Once registered, a protocol cannot be edited and the experiment cannot be deleted: what was
-- planned, and what it found, stays on record. Enrolments disappear with their forecast
-- (privacy deletion of a persona takes precedence over the research record).

CREATE TABLE experiments(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  protocol TEXT NOT NULL CHECK(json_valid(protocol)),
  protocol_sha256 TEXT,
  status TEXT NOT NULL CHECK(status IN ('draft','registered','concluded','abandoned')),
  created_at TEXT NOT NULL,
  registered_at TEXT,
  concluded_at TEXT,
  conclusion TEXT CHECK(conclusion IS NULL OR json_valid(conclusion)),
  CHECK(status = 'draft' OR (registered_at IS NOT NULL AND protocol_sha256 IS NOT NULL))
);
CREATE TRIGGER experiments_protocol_locked BEFORE UPDATE OF protocol, title, protocol_sha256, registered_at
  ON experiments WHEN old.status <> 'draft'
BEGIN SELECT RAISE(ABORT, 'a registered protocol cannot be changed'); END;
CREATE TRIGGER experiments_result_final BEFORE UPDATE OF status, conclusion, concluded_at ON experiments
  WHEN old.status IN ('concluded','abandoned')
BEGIN SELECT RAISE(ABORT, 'a finished experiment cannot be reopened or rewritten'); END;
CREATE TRIGGER experiments_keep_registered BEFORE DELETE ON experiments WHEN old.status <> 'draft'
BEGIN SELECT RAISE(ABORT, 'registered experiments stay on record'); END;

CREATE TABLE experiment_forecasts(
  experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
  forecast_id TEXT NOT NULL REFERENCES forecasts(id) ON DELETE CASCADE,
  arm TEXT NOT NULL,
  case_key TEXT NOT NULL,
  enrolled_at TEXT NOT NULL,
  PRIMARY KEY(experiment_id, forecast_id),
  UNIQUE(experiment_id, arm, case_key)
);
CREATE TRIGGER experiment_forecasts_immutable BEFORE UPDATE ON experiment_forecasts
BEGIN SELECT RAISE(ABORT, 'enrolments cannot be changed'); END;
