# Privacy

How personal data is handled by the software as built (v0.2.0). This is a
description of behaviour, not a legal privacy policy.

## What is stored, and where

Everything is in one SQLite file on this computer (default
`data/private/trikal.sqlite3`, git-ignored). No analytics or telemetry is configured.

**AI provider (chosen by the owner on 2026-12-09: Anthropic Claude).** Nothing is sent to it until
the owner, in the AI policy, switches automated sending on, allows a purpose and sets a monthly
budget above 0 — all three start off. When allowed, only two kinds of text can leave this computer:
one passage of a source (e-mail addresses and long numbers masked), or a chart's calculated facts
(signs, houses, nakshatras, dignity, aspects — no name, birth date, time, place, degrees or dasha
dates). Those chart positions still narrow a birth down to about a day and a couple of hours, so
treat them as personal data. The exact text is stored, hashed and shown before it is sent. What
Anthropic does with requests is governed by Anthropic's own terms and retention policy, not by this
software. Persona records, life events, goals and forecasts are never sent.

**API key.** Entered in the Setup tab, it stays in the server's memory; with "remember" it is also written to `data/private/ai_keys.dat`, encrypted with Windows DPAPI so only your Windows account on this computer can read it. It is never returned by the API, logged, audited or copied into backups. "Remove key" deletes both.

| Data | Stored when | Table |
|---|---|---|
| Persona alias, free-form context, optional birth details | you save a persona version, after ticking consent | `personas`, `persona_versions` |
| Life events, facts and goals, including superseded and retracted versions | when you enter or correct them | `life_events`, `persona_facts`, `goals` |
| For a profile about someone else: your note on how they agreed | on persona creation | `personas.authorization_note` |
| Consent receipts (purpose, policy version, time) | on persona creation / grant / revoke | `consents` |
| Chart inputs and results | only when you choose "save" | `chart_runs` |
| Extracted text of uploaded files or fetched pages, file name, SHA-256, source URL | on upload / URL job | `sources`, `source_versions`, `chunks` |
| The original file itself | only while its job is unfinished, or permanently if you tick "original rakhein" and state your right to keep it | `objects` + a file under `data/private/objects/` |
| Job history: file name or URL, title, stages, error text | for every upload or URL job, until you delete the record | `ingestion_jobs`, `job_steps` |
| Graph edges, forecasts, outcomes | when you enter them | `graph_edges`, `forecasts`, `outcomes` |
| Audit events: action, record ID, time, counts | on every write | `audit_events` |

A Kundali calculated without "save" is computed in memory and not stored.
Audit events never contain names, birth data or document text.

## Your controls

- **Export**: Personas → Export JSON (`GET /api/v1/personas/{id}/export`).
- **Delete a persona**: removes the persona, all its versions, consent
  receipts, life events, facts, goals (with their history), saved charts,
  forecasts and outcomes in one transaction.
- **Correct vs. erase a life record**: "Sudhaarein" and "Wapas lein" keep the old
  version in history; "Mitayein" erases that record entirely.
- **Delete a source**: removes all its versions, their text, search-index entries, graph edges and any retained original file.
- **Delete a job record**: Knowledge Studio → Ingestion jobs → "Record hatayein".
- **URL ingestion** is off unless you switch it on. When on, the only thing sent out is an ordinary web request for the URL you typed (and its robots.txt), with a generic user agent.
- **Delete everything**: stop the server and delete the database file.

## Limits you should know

- The database is **not encrypted**. Anyone with access to this Windows
  account or disk can read it.
- Backups you make with `scripts.backup` are complete, unencrypted copies. Deleting a persona
  later does not remove it from earlier backups; delete those folders yourself.
- Backups you make with `scripts.backup` are complete, unencrypted copies. Deleting a persona
  later does not remove it from earlier backups; delete those folders yourself.
- Deleting rows does not securely erase disk blocks. Backups the migration
  runner made (`*.sqlite3.bak-v*`) and any backup or sync tool on your
  computer keep older copies until you remove them.
- Consent is recorded per purpose, but only `store_profile` currently gates a
  feature; the other purposes have no feature behind them yet.
- There is no retention schedule or automatic expiry.
- Use fictional or your own data. Do not store other people's birth details
  without their agreement.
