-- Schema v9 (Phase 14): saved what-if calculations. Deterministic arithmetic only: there is no
-- random seed to store because nothing is sampled.

CREATE TABLE simulation_runs(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  persona_id TEXT REFERENCES personas(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK(kind IN ('savings','milestone')),
  label TEXT,
  inputs TEXT NOT NULL CHECK(json_valid(inputs)),
  result TEXT NOT NULL CHECK(json_valid(result)),
  result_sha256 TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX simulation_runs_owner ON simulation_runs(owner_id, created_at);
CREATE TRIGGER simulation_runs_immutable BEFORE UPDATE ON simulation_runs
BEGIN SELECT RAISE(ABORT, 'simulation_runs rows are immutable'); END;
