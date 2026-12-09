-- Schema v12 (Phase 20 continuous operation, first slice): recurring local tasks, their run
-- history, and in-app reminders for forecasts whose deadline has passed without an outcome.
-- Nothing here sends anything outside this computer.

CREATE TABLE scheduled_tasks(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK(kind IN ('outcome_reminders','backup')),
  interval_hours INTEGER NOT NULL CHECK(interval_hours BETWEEN 1 AND 8760),
  enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
  next_run_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(owner_id, kind)
);

CREATE TABLE task_runs(
  id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES scheduled_tasks(id) ON DELETE CASCADE,
  trigger TEXT NOT NULL CHECK(trigger IN ('schedule','manual')),
  started_at TEXT NOT NULL,
  finished_at TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('succeeded','failed')),
  detail TEXT NOT NULL
);
CREATE INDEX task_runs_task ON task_runs(task_id, started_at);
CREATE TRIGGER task_runs_immutable BEFORE UPDATE ON task_runs
BEGIN SELECT RAISE(ABORT, 'task_runs rows are immutable'); END;

CREATE TABLE reminders(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  forecast_id TEXT NOT NULL UNIQUE REFERENCES forecasts(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  dismissed_at TEXT
);
CREATE INDEX reminders_owner ON reminders(owner_id);
