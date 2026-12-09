# TRIKAL AI — Architecture (as built, v0.28.0)

This describes what exists in the repository today. Target components that
are not built are listed at the end and tracked in `ROADMAP.md`.

## Shape

A modular monolith: one Python process, one SQLite file, one static web page.
No external service is called and no data leaves the machine.

```text
Browser (apps/web/index.html, static, no build step)
   │  fetch /api/v1/*
   ▼
FastAPI app (apps/api/main.py)
   ├─ TrustedHost middleware        Host header allow-list
   ├─ guard middleware              request ID + access check (core/security.py)
   ├─ /api/v1 router (apps/api/v1.py, typed bodies in apps/api/schemas.py)
   └─ legacy /api/kundali, /api/cities, /api/status (prototype v0.1, unchanged contract)
   ▼
services/                           one module per domain; plain functions (conn, owner_id, ...)
   charts · persona · knowledge · graph · forecasting · evaluation · legacy_import
   ▼                                   ▼
astrology_engine/  astronomy_engine/   core/db.py → SQLite (migrations/NNNN_*.sql)
(pure calculation, no I/O)            canonical relational records + FTS5 index
```

## Modules

| Path | Responsibility | Spec folder it stands in for |
|---|---|---|
| `astronomy_engine/` | Local time → UTC → Julian Day; Swiss Ephemeris adapter (the only file that imports `swisseph` for positions is `ephemeris.py`) | `services/astronomy/` |
| `astrology_engine/` | D1, D9, nakshatra/pada, sign dignity, Vimshottari, birth-time sensitivity | `services/jyotish/` |
| `core/config.py` | Environment settings, validated at startup; production fails closed without a token | — |
| `core/db.py` | Connections, migration runner with pre-migration backup, audit helper | `migrations/` runner |
| `core/security.py` | Loopback-only or bearer-token access check | auth scaffolding |
| `core/errors.py` | `ApiError` → `{error:{code,message,field,request_id,retryable}}` | §26 error contract |
| `services/charts.py` | Calculate; optionally persist an immutable chart run with a SHA-256 calculation hash | `chart_runs` |
| `services/persona.py` | Personas, numbered immutable snapshots, consent receipts, export, hard delete | `services/persona/` |
| `astrology_engine/rule_engine.py` | Rule language: validation, chart facts with stability, three-valued evaluation, traces (pure, no I/O) | rule evaluator |
| `services/rules.py` | Rule catalogue: versions, review gates, references, conflicts; birth-time uncertainty walk | `services/jyotish/` rule engine |
| `services/chart_svg.py` | The four chart layouts as SVG; the only chart drawing code, used by the page (through `/charts/render`) and by reports | visualisation |
| `services/ai_gateway.py` | The only path by which text may reach an AI model: prepare, mask, policy, budget, ledger, reply checks | model gateway |
| `services/media.py` | Audio/video containers through ffmpeg (description, tags, embedded subtitles) | multimedia ingestion |
| `services/scheduler.py` | Owner-enabled recurring tasks, run history, outcome reminders; one background thread | scheduler / continuous operation |
| `services/research.py` | Preregistered experiments, enrolment rules, computed paired analysis, findings register | `services/evaluation/` research lab |
| `services/learning.py` | Feedback records and reviewed proposals for change; applies nothing | `services/learning/` |
| `services/simulation.py` | Deterministic what-if calculators and their saved runs; takes no chart input | `services/simulation/` |
| `services/backup.py` | Consistent backup folder with manifest, verification, non-destructive restore | operations |
| `services/reporting.py` | Assembles the 30-section report from the other services, stores it immutably, renders printable HTML (server-side, no script) | `services/reporting/` |
| `services/twin.py` | Life events, temporal facts, goals; corrections with history; as-of snapshots; timeline; missing-data report; minors gate | `services/persona/` |
| `services/knowledge.py` | Text extraction (13 formats), chunking, versioned storage, FTS5/BM25 search | `services/retrieval/` |
| `services/embedding.py` | `Embedder` interface and the built-in character n-gram hashing model | embeddings |
| `services/retrieval.py` | Strategy router (keyword / vector / hybrid), vector index maintenance, evaluation metrics | `services/retrieval/` |
| `services/ingestion.py` | Job records and the staged pipeline; object storage on disk; background worker thread | `services/ingestion/`, `workers/` |
| `services/extract_worker.py` | Child process that parses PDF/DOCX | parser isolation |
| `services/safe_fetch.py` | SSRF-safe HTTP fetch for URL jobs | URL adapter |
| `services/ontology.py` | Versioned vocabulary of entity types, relations and claim types | ontology |
| `services/graph.py` | Entities and aliases, reified claims with provenance and two time axes, review, conflicts, traversal, export | `services/knowledge_graph/` |
| `services/forecasting.py` | Manual forecast registry, immutable revisions, outcome rules | `services/forecasting/` |
| `services/evaluation.py` | Brier scoring over every forecast chain | `services/evaluation/` |
| `services/book_hunter/` | Book Hunter. `providers.py`: one adapter per catalogue (Internet Archive, Open Library, Google Books: live metadata calls; DOAB: local). `catalogue.py`: downloads DOAB's public CC0 list on request and keeps it as a separate SQLite search index (`catalogues/doab.sqlite3`, outside backups). `rights.py`: the download-rights gate and the per-provider host allow-list. `search.py`: bounded query variants, per-host spacing, retries, cache, de-duplication. `files.py`: PDF/EPUB/TXT checks. `jobs.py`: persisted searches, results and downloads, files supplied by the owner (`attach_file`), one worker thread, restart recovery. Calls no AI code. Details in `docs/BOOK_HUNTER.md` | — |
| `services/safe_fetch.py` | SSRF-safe fetching. `fetch` for web pages; `fetch_file` for book files: https only, provider host allow-list, every redirect re-checked, streamed with progress and cancel | — |
| `services/retrieval.py` | Keyword, vector and hybrid search. With numpy installed an inverted index (n-gram id -> passages that contain it) is held in memory per database and owner, built at start-up and rebuilt when stored vectors change; a question reads only the lists of its own n-grams. Scoring is identical to the plain-Python path | — |
| `services/library_qa.py` | Ask your books: the question, its topic words and AI search terms are searched; the AI answers from numbered passages; citations and quotations are checked against the passages | — |
| `services/legacy_import.py` | One-time import of a v0.1 package database | migration from prototype |

The existing `astronomy_engine/` and `astrology_engine/` package names were
kept rather than moved under `services/` (ADR 0001).

## Data model (schema v1, `migrations/0001_initial.sql`)

`users` · `personas` → `persona_versions`, `consents` · `sources` →
`source_versions` → `chunks` (+ `chunk_fts`) · `graph_edges` · `chart_runs` ·
`forecasts` (self-link `prior_forecast_id`) → `outcomes` · `audit_events` ·
`schema_migrations`.

Rules enforced by the database itself:

- UUID text keys, UTC ISO-8601 timestamps, foreign keys on, `ON DELETE CASCADE`
  from persona and source so deletion propagates.
- `persona_versions`, `chart_runs`, `forecasts`, `outcomes` reject every
  `UPDATE` through triggers. Deletion remains possible for privacy.
- A forecast may carry a probability only when its category is `experimental`.
- One successor per forecast (`prior_forecast_id` is unique).
- Each owner's uploads are deduplicated by SHA-256; another owner uploading
  the same bytes gets a separate record and is not told it already exists.

Every service query filters by `owner_id`. There is one owner today; the
filters exist so multi-user mode does not need a schema change, and are
tested with a second owner row.

## Request path

1. `TrustedHostMiddleware` rejects unexpected `Host` headers (DNS-rebinding defence).
2. `guard` assigns a request ID and, for `/api/*` except `/api/v1/health`,
   requires either a loopback client or the configured bearer token.
3. The route validates a typed body (`extra="forbid"`), then calls
   `tx(request, fn)`: one connection, one transaction, commit on success,
   rollback on any exception.
4. Services raise `ApiError`; the handler renders the structured error.

## Evidence categories

Output is labelled with the spec §1 categories where it is produced:
chart results `CALCULATED FACT`; persona snapshots `SELF-REPORTED FACT`;
forecasts `experimental` / `traditional` / `scenario` (never `empirical`,
which the API refuses because no validated model exists); outcomes
`user-reported`; sources and edges `candidate` until a review workflow exists.

## Book Hunter data flow

Search request -> `book_hunt_searches` row (queued) -> the Book Hunter worker runs the catalogue
adapters -> normalised, de-duplicated rows in `book_hunt_results`, each with a rights state.
Download request -> `book_hunt_downloads` row -> rights and address re-checked -> `safe_fetch.fetch_file`
-> file checks -> `services.ingestion.create_upload_job` + `run_job` (object store, isolated parser, OCR,
chunks, keyword and vector index) -> the new source id is saved on the download row. From there the
book is an ordinary library source for `/api/v1/knowledge/search` and `/api/v1/ask`.

DOAB differs in two places: its results come from the local list (no request leaves the machine), and
its files are never fetched (the sites refuse programs). The owner saves a file in a browser and
attaches it to the result; from the file checks onward the path is the same.

## Not built (target topology items)

PostgreSQL/pgvector, vector embeddings, graph store, object storage, job
queue/workers, LLM gateway and agents, OCR/audio/video, scheduler, multi-user
auth, encryption at rest, containers/CI. See `ROADMAP.md` for order and gates.
