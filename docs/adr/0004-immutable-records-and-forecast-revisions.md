# ADR 0004 — Immutability by trigger; forecast revisions as linked rows

Date: 2026-12-07 · Status: accepted

## Decision
`persona_versions`, `chart_runs`, `forecasts` and `outcomes` reject `UPDATE`
through database triggers; there are no PUT/PATCH routes. A forecast is
changed by registering a new row whose `prior_forecast_id` points at the one
it replaces. Only the latest row in a chain can be resolved or revised.
Scoring reports the Brier score of the latest revision and, separately, of
the chain's original registration, both against the same outcome.

## Why
Reporting the original alongside the latest removes the incentive to revise
an estimate shortly before the outcome is known and be scored only on that.
`DELETE` is still allowed so a persona's deletion can remove its forecasts;
privacy deletion takes precedence over audit retention, as the spec requires.

## Limits
SQLite triggers stop accidental and API-level edits. Someone with file access
can drop the triggers; this is not tamper-proof storage and `created_at` is
the server clock, not a trusted timestamp.
