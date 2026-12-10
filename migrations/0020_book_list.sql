-- Schema v20: the owner's book list. Every title the owner wants, with where it stands (in the
-- library, an older public-domain edition standing in, to buy, status unclear, ...), a note, and
-- links to the library sources that cover it. New tables only.

CREATE TABLE book_list_items(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  category TEXT NOT NULL,
  position INTEGER NOT NULL,
  title TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('in_library','stand_in','available','to_buy','unclear','not_found')),
  note TEXT NOT NULL DEFAULT '',
  buy_from TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(owner_id, category, title)
);
CREATE INDEX book_list_items_owner ON book_list_items(owner_id, position);

CREATE TABLE book_list_sources(
  item_id TEXT NOT NULL REFERENCES book_list_items(id) ON DELETE CASCADE,
  source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  PRIMARY KEY(item_id, source_id)
);
CREATE INDEX book_list_sources_source ON book_list_sources(source_id);
