-- Schema v7 (Phase 13 prediction registry): ways to close a forecast other than yes/no,
-- reviews of recorded outcomes, and a frozen description of the system at registration time.

ALTER TABLE forecasts ADD COLUMN registration_context TEXT;

CREATE TABLE forecast_voids(
  forecast_id TEXT PRIMARY KEY REFERENCES forecasts(id) ON DELETE CASCADE,
  state TEXT NOT NULL CHECK(state IN ('invalid','unverifiable','cancelled')),
  reason TEXT NOT NULL CHECK(length(reason) >= 1),
  created_at TEXT NOT NULL
);
CREATE TRIGGER forecast_voids_immutable BEFORE UPDATE ON forecast_voids
BEGIN SELECT RAISE(ABORT, 'forecast_voids rows are immutable'); END;

CREATE TABLE outcome_reviews(
  id TEXT PRIMARY KEY,
  forecast_id TEXT NOT NULL REFERENCES outcomes(forecast_id) ON DELETE CASCADE,
  verdict TEXT NOT NULL CHECK(verdict IN ('confirms','disputes')),
  basis TEXT NOT NULL CHECK(length(basis) >= 1),
  adjudicator TEXT NOT NULL CHECK(length(adjudicator) >= 1),
  evidence_source_id TEXT REFERENCES sources(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX outcome_reviews_forecast ON outcome_reviews(forecast_id);
CREATE TRIGGER outcome_reviews_immutable BEFORE UPDATE OF verdict, basis, adjudicator, forecast_id, created_at
  ON outcome_reviews
BEGIN SELECT RAISE(ABORT, 'outcome_reviews rows are immutable'); END;
