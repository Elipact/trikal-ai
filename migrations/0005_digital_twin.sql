-- Schema v5 (Phase 09 human digital twin): typed life events, goals and temporal facts.
-- Each record has two clocks: the dates it describes, and when this system recorded it.
-- A correction adds a new row and marks the old one superseded; history is kept until the
-- owner deletes it. Everything here cascades away when the persona is deleted.

ALTER TABLE personas ADD COLUMN profile_of TEXT NOT NULL DEFAULT 'self' CHECK(profile_of IN ('self','other'));
ALTER TABLE personas ADD COLUMN authorization_note TEXT;

CREATE TABLE life_events(
  id TEXT PRIMARY KEY,
  persona_id TEXT NOT NULL REFERENCES personas(id) ON DELETE CASCADE,
  title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 300),
  domain TEXT NOT NULL,
  description TEXT,
  date_start TEXT,
  date_end TEXT,
  date_precision TEXT NOT NULL CHECK(date_precision IN ('day','month','year','range','approximate','unknown')),
  evidence_state TEXT NOT NULL CHECK(evidence_state IN ('self-reported','verified','disputed','unknown')),
  evidence_note TEXT,
  recorded_at TEXT NOT NULL,
  superseded_at TEXT,
  superseded_by TEXT REFERENCES life_events(id) ON DELETE SET NULL,
  retraction_reason TEXT
);
CREATE INDEX life_events_persona ON life_events(persona_id);

CREATE TABLE goals(
  id TEXT PRIMARY KEY,
  persona_id TEXT NOT NULL REFERENCES personas(id) ON DELETE CASCADE,
  title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 300),
  domain TEXT NOT NULL,
  description TEXT,
  target_date TEXT,
  status TEXT NOT NULL CHECK(status IN ('active','paused','achieved','dropped')),
  recorded_at TEXT NOT NULL,
  superseded_at TEXT,
  superseded_by TEXT REFERENCES goals(id) ON DELETE SET NULL,
  retraction_reason TEXT
);
CREATE INDEX goals_persona ON goals(persona_id);

CREATE TABLE persona_facts(
  id TEXT PRIMARY KEY,
  persona_id TEXT NOT NULL REFERENCES personas(id) ON DELETE CASCADE,
  key TEXT NOT NULL CHECK(length(key) BETWEEN 1 AND 100),
  value TEXT NOT NULL CHECK(length(value) BETWEEN 1 AND 1000),
  valid_from TEXT,
  valid_to TEXT,
  evidence_state TEXT NOT NULL CHECK(evidence_state IN ('self-reported','verified','disputed','unknown')),
  evidence_note TEXT,
  recorded_at TEXT NOT NULL,
  superseded_at TEXT,
  superseded_by TEXT REFERENCES persona_facts(id) ON DELETE SET NULL,
  retraction_reason TEXT,
  CHECK(valid_from IS NULL OR valid_to IS NULL OR valid_from <= valid_to)
);
CREATE INDEX persona_facts_persona ON persona_facts(persona_id);
