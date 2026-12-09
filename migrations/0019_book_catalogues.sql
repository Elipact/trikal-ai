-- Schema v19: Book Hunter additions.
--  * book_catalogue_refreshes: downloads of DOAB's public (CC0) book list, which is searched locally.
--  * manual_file: a result whose licence is accepted but whose file only a person in a browser can
--    fetch (the publisher's site refuses programs); the owner supplies the file.
--  * manual: a download record that was created from a file the owner supplied.
-- The two ALTERs touch only Book Hunter's own tables from v18.

ALTER TABLE book_hunt_results ADD COLUMN manual_file INTEGER NOT NULL DEFAULT 0 CHECK(manual_file IN (0,1));
ALTER TABLE book_hunt_downloads ADD COLUMN manual INTEGER NOT NULL DEFAULT 0 CHECK(manual IN (0,1));

CREATE TABLE book_catalogue_refreshes(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  catalogue TEXT NOT NULL CHECK(catalogue IN ('doab')),
  status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed','cancelled')),
  stage TEXT NOT NULL DEFAULT 'queued',
  bytes_received INTEGER NOT NULL DEFAULT 0 CHECK(bytes_received >= 0),
  bytes_total INTEGER,
  rows_read INTEGER NOT NULL DEFAULT 0 CHECK(rows_read >= 0),
  books INTEGER NOT NULL DEFAULT 0 CHECK(books >= 0),
  cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0,1)),
  error_code TEXT,
  error_message TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE INDEX book_catalogue_refreshes_owner ON book_catalogue_refreshes(owner_id, catalogue, created_at DESC);
CREATE INDEX book_catalogue_refreshes_status ON book_catalogue_refreshes(status);
