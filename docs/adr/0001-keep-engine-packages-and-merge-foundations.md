# ADR 0001 — Merge the two v0.1 foundations into the existing repository

Date: 2026-12-07 · Status: accepted

## Context
Two v0.1 code bases existed. (A) This repository: modular astronomy and
astrology engines, verified against JPL Horizons, with a Kundali UI but no
persistence. (B) The "TRIKAL_AI_INFINITY" package: a single `app.py` with
SQLite persistence for knowledge, graph, personas and forecasts, and a simpler
chart engine without an independent check.

## Decision
Keep (A) as the base and port (B)'s capabilities into it as `services/`
modules behind `/api/v1`. Keep the package names `astronomy_engine/` and
`astrology_engine/` instead of moving them to `services/astronomy` and
`services/jyotish` as the spec's suggested tree shows. Keep (B)'s source
read-only under `docs/legacy_v0.1_package/` and provide an importer for its
database.

## Update, same day
The owner named the package folder `TRIKAL_AI_INFINITY` as the project root. The merged
code was copied there; the package's `app.py`, `engine.py`, `static/` and
`tests/test_core.py` were left in place and its 5 tests still pass alongside the new ones.
The earlier working copy at `C:/Users/hp/TRIKAL_AI` is no longer the project.

## Why
(A)'s engine has more settings, exact boundary handling and an independent
benchmark. Renaming working packages would churn imports and tests for no
functional gain; the spec says to adapt to existing files.

## Consequences
(B)'s unversioned routes (`/api/chart`, `/api/personas`, …) are not served;
their behaviour lives under `/api/v1`. (A)'s `/api/kundali`, `/api/cities`
and `/api/status` still work. (B)'s chart engine is not used.
