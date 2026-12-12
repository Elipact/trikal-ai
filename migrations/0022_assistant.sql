-- Schema v22: the chat assistant. Conversations, their messages (as exchanged with the AI provider, so a
-- conversation can continue), and persona changes the assistant proposed, which run only when the owner confirms.
-- Personal data: owner-scoped, deleted with the owner or the conversation.

CREATE TABLE assistant_chats(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT NOT NULL DEFAULT '',
  persona_id TEXT REFERENCES personas(id) ON DELETE SET NULL,
  language TEXT NOT NULL DEFAULT 'hinglish',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX assistant_chats_owner ON assistant_chats(owner_id, updated_at DESC);

CREATE TABLE assistant_messages(
  id TEXT PRIMARY KEY,
  chat_id TEXT NOT NULL REFERENCES assistant_chats(id) ON DELETE CASCADE,
  seq INTEGER NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('user','assistant')),
  api_content TEXT NOT NULL CHECK(json_valid(api_content)),
  display_text TEXT NOT NULL DEFAULT '',
  tool_log TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(tool_log)),
  cost REAL NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  UNIQUE(chat_id, seq)
);

CREATE TABLE assistant_actions(
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  chat_id TEXT NOT NULL REFERENCES assistant_chats(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK(kind IN ('create_persona','add_event','add_fact','add_goal','new_birth_details')),
  persona_id TEXT REFERENCES personas(id) ON DELETE CASCADE,
  payload TEXT NOT NULL CHECK(json_valid(payload)),
  summary TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','done','rejected','failed')),
  result TEXT,
  created_at TEXT NOT NULL,
  decided_at TEXT
);
CREATE INDEX assistant_actions_chat ON assistant_actions(chat_id, created_at);
