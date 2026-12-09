-- Schema v3 (Phase 04 retrieval): one sparse vector per chunk, tagged with the model that made it.
-- Vectors are a derived index: they can always be rebuilt from `chunks`.

CREATE TABLE embeddings(
  chunk_id INTEGER PRIMARY KEY REFERENCES chunks(id) ON DELETE CASCADE,
  model TEXT NOT NULL,
  dimension INTEGER NOT NULL,
  indices BLOB NOT NULL,
  weights BLOB NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX embeddings_model ON embeddings(model);
