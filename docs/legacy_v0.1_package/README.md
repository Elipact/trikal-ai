# TRIKAL AI ∞ — Research Foundation v0.1.0

A runnable local foundation for the full Vedic Artificial Intelligence Research & Prediction Platform. This is not the complete production platform and is not a validated astrology forecasting model.

## Start on macOS, Linux or Windows

Requires Python 3.11 or 3.12, pip and internet access to install dependencies. No AI API key is needed for this release.

```sh
python -m venv .venv
```

Activate on macOS/Linux: `source .venv/bin/activate`  
Activate on Windows PowerShell: `.venv\Scripts\Activate.ps1`

```sh
python -m pip install -r requirements.txt
python -m pytest -q
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 in your browser. API docs: http://127.0.0.1:8000/docs.

Do not bind to 0.0.0.0 or publish this prototype. It has no authentication, encryption or multi-user isolation. Use fictional or authorized non-sensitive test data only. Use trusted files only; production sandboxing and malware scanning are not implemented.

## Working components

- Deterministic Swiss Ephemeris/Moshier Lahiri sidereal chart, whole-sign houses, mean Rahu/Ketu, D1 placements, D9 sign placements, 27 nakshatras and padas, Vimshottari initial balance and nine successive Mahadasha periods (365.25-day convention). Exact local time, coordinates and IANA time zone needed; DST ambiguity is checked. Date/latitude limited to 1800–2200 and ±66°. No independent cross-engine benchmark yet.
- Knowledge upload: UTF-8 TXT, Markdown, CSV, TSV, JSON, SRT, VTT, text PDFs and DOCX. Extracts and chunks text, indexes SQLite FTS5/BM25, attaches source and locator, deduplicates by SHA-256. Raw files are not retained; this is not yet semantic RAG or OCR.
- Source-linked graph: manually enter candidate triples, view network and records. Not automatic graph extraction or GraphRAG.
- Versioned persona snapshots with consent flag. SQLite persistence, API deletion of persona and linked records. Not secure storage for production personal data.
- Timestamped manual experimental forecasts; criteria, deadline, probability (optional), baseline, assumptions, persona snapshot reference; outcomes and Brier scores. No trained forecast model; outcome evidence is user-reported. Forecast rows have no edit endpoint, but SQLite is not tamper-proof.
- Browser dashboard and OpenAPI endpoints.

## Example workflow (fictional)

1. Enter birth date 2000-01-01, time 12:00, Asia/Kolkata, latitude 28.61, longitude 77.21. Inspect the calculation and its settings.
2. Upload a short TXT containing a traditional rule or research note you own. Search for a word from it.
3. Add a candidate graph edge linked to the source ID and passage. It is marked unverified.
4. Create a test persona with alias `Demo` and context `{"goal":"Complete a certification"}`. Save another complete snapshot if facts change.
5. Register a measurable future event with criteria and a future offset-aware ISO deadline. An optional probability is a manual experimental estimate, not an AI forecast.
6. Record a user-reported outcome and inspect Brier score. A negative outcome cannot be entered before the deadline.

## Tests and limitations

Five automated tests passed in the creation environment (calculation invariants, ambiguous/nonexistent DST, upload/search/graph, persona/forecast/outcome/score, home page). Browser UI interactions, all formats, external calculation agreement, security, production load and predictive accuracy are not independently validated. No actual personal data or example prediction is stored in the distribution. `trikal.sqlite3` is created on startup. `TRIKAL_DB` overrides its path. Delete the local test database when no longer needed; database deletion is not secure erasure of backups or disk blocks.

## Licensing

The prototype source is provided for evaluation. Swiss Ephemeris uses a dual AGPL/professional licensing model. Before redistribution, commercial deployment or public service, review https://www.astro.com/swisseph/swephinfo_e.htm and ensure the entire combined project complies with the applicable terms, or obtain a professional license. No professional license is included. Verify all dependency licenses.

## Continue development with Claude Code

Open this folder in Claude Code; read `CLAUDE.md`. Keep the previously generated TRIKAL AI INFINITY v3 master prompt as `MASTER_SPEC.md` in the repository for full historical requirements. The implementation roadmap in `CLAUDE.md` is included. Do not allow generated code to replace working modules with mock data.
