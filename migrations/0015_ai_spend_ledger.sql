-- Schema v15: money spent on AI calls gets its own append-only ledger. Before this, the spend was
-- read from ai_requests, so deleting a request (or the source it came from) made earlier spending
-- disappear and the monthly limit could be overrun. The month is the month of the call, not of
-- the preparation.

CREATE TABLE ai_spend(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id),
  request_id TEXT NOT NULL,          -- no foreign key on purpose: the record outlives the request
  provider TEXT NOT NULL,
  cost REAL NOT NULL CHECK(cost >= 0),
  currency TEXT NOT NULL,
  at TEXT NOT NULL
);
CREATE INDEX ai_spend_owner_at ON ai_spend(owner_id, at);
CREATE TRIGGER ai_spend_no_update BEFORE UPDATE ON ai_spend
BEGIN SELECT RAISE(ABORT, 'ai_spend rows are permanent'); END;
CREATE TRIGGER ai_spend_no_delete BEFORE DELETE ON ai_spend
BEGIN SELECT RAISE(ABORT, 'ai_spend rows are permanent'); END;

INSERT INTO ai_spend(id, owner_id, request_id, provider, cost, currency, at)
SELECT lower(hex(randomblob(16))), owner_id, id, provider, cost, 'USD', COALESCE(answered_at, created_at)
FROM ai_requests WHERE cost > 0;
