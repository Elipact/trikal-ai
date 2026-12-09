# ADR 0002 — SQLite with numbered SQL migrations for the local phase

Date: 2026-12-07 · Status: accepted (revisit at Phase 04/18)

## Decision
Use the standard-library `sqlite3` driver, one database file, and numbered
`.sql` files applied by a small runner in `core/db.py` that records applied
versions and copies the database to `<file>.bak-v<N>` before upgrading it.

## Alternatives considered
- PostgreSQL + SQLAlchemy + Alembic now: needs a database server (Docker is
  not installed on this machine) and adds three dependencies before any
  feature needs them.
- SQLAlchemy/Alembic on SQLite: workable, but the schema is small and the
  FTS5 virtual table and triggers are written in raw SQL either way.

## Consequences
Services contain SQLite-flavoured SQL. Moving to PostgreSQL (needed for
pgvector and multi-user row-level security) means rewriting queries in
`services/` and replacing FTS5; the service function signatures are the
boundary that should stay stable. Concurrency is limited to one writer.
