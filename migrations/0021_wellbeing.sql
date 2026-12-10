-- Schema v21: Big Five self-assessments, if-then habit plans and daily habit reflections.
-- Personal data: owner-scoped, deleted with the owner, never sent anywhere.

CREATE TABLE big_five_results(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  label TEXT NOT NULL DEFAULT '',
  answers_json TEXT NOT NULL CHECK(json_valid(answers_json)),
  scores_json TEXT NOT NULL CHECK(json_valid(scores_json)),
  created_at TEXT NOT NULL
);
CREATE INDEX big_five_results_owner ON big_five_results(owner_id, created_at DESC);

CREATE TABLE habit_plans(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  cue TEXT NOT NULL,
  action TEXT NOT NULL,
  area TEXT NOT NULL DEFAULT '',
  active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX habit_plans_owner ON habit_plans(owner_id, created_at DESC);

CREATE TABLE habit_logs(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  plan_id TEXT NOT NULL REFERENCES habit_plans(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  done INTEGER NOT NULL CHECK(done IN (0,1)),
  reflection TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  UNIQUE(plan_id, day)
);
CREATE INDEX habit_logs_owner ON habit_logs(owner_id, day DESC);
