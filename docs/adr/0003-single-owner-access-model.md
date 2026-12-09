# ADR 0003 — Single-owner access model until production readiness

Date: 2026-12-07 · Status: accepted

## Decision
One `users` row with role `owner` is created with the database. The API
accepts requests only from loopback clients, or — when `TRIKAL_API_TOKEN` is
set — only with that bearer token. `APP_ENV=production` refuses to start
without a token. Every private table carries `owner_id` and every service
query filters on it.

## Why not real accounts now
The spec's default mode is a private single-user local deployment.
Password/session handling done hastily is a liability, and nothing may be
hosted before the Phase 18 security review anyway.

## Consequences
A shared static token is not user authentication: there is no login page, no
session expiry, no rate limiting and no per-user audit identity. These are
Phase 18 requirements (matrix row F-12) and block any hosted use. The UI asks
for the token only after a 401 and keeps it in `sessionStorage`.
