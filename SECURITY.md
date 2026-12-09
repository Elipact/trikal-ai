# Security

Status of the software as built (v0.2.0). **It is for private use on your own
computer. Do not expose it to a network or the internet.** No external
security review has been done.

## What is in place

Covered by automated tests, except the two items marked *(untested)*.

- API reachable only from loopback, or only with a bearer token of 32+
  characters when `TRIKAL_API_TOKEN` is set; token compared in constant time.
- `APP_ENV=production` refuses to start without a token.
- Ten wrong tokens from one address within a minute lock that address out for the rest of the minute.
- The application's own request log records method, path, status, duration and request ID only:
  no query strings and no bodies. Run uvicorn with `--no-access-log`, because its built-in log
  does record full URLs.
- Ten wrong tokens from one address within a minute lock that address out for the rest of the minute.
- The application's own request log records method, path, status, duration and request ID only:
  no query strings and no bodies. Run uvicorn with `--no-access-log`, because its built-in log
  does record full URLs.
- `Host` header allow-list (DNS-rebinding defence).
- Typed request bodies that reject unknown fields; parameterised SQL everywhere;
  search input reduced to quoted tokens.
- URL fetching (only when `ENABLE_URL_INGESTION=true`): http/https on ports 80/443 only, no
  credentials in URLs, every resolved address must be public (loopback, private, link-local and
  cloud-metadata ranges refused), the connection goes to the address that was checked, each
  redirect is re-checked (max 3), size and content-type limits, robots.txt respected, login
  walls not bypassed.
- Upload limits: size cap, extension allow-list, PDF signature check, DOCX
  expanded-size and entry-count cap, encrypted PDFs refused *(untested)*, stored file name
  stripped of any path. Uploaded files are parsed for text only and discarded.
- The web page writes all user and document text with `textContent` *(untested; by code inspection)*, and is
  served with a Content-Security-Policy that blocks external resources.
- Structured errors with a request ID and no stack traces.
- Database refuses edits to forecasts, outcomes, chart runs and persona versions.

## Known gaps (block any hosted or multi-user use)

| Gap | Risk |
|---|---|
| No user accounts, sessions, login throttling or rate limits | a leaked token gives full access |
| No TLS (plain HTTP on localhost) | traffic readable if ever bound to a network interface |
| Database and backups unencrypted | readable by anyone with disk access |
| PDF/DOCX parser runs in a child process with a time limit but no memory cap or OS sandbox | a crafted file could still use a lot of memory for up to the time limit |
| URL ingestion (off by default) has only been tested against a simulated network | behaviour against real hostile servers is unproven; keep it off unless you need it |
| Retained original files and queued uploads are stored unencrypted under `data/private/objects/` | readable by anyone with disk access |
| No malware scanning | — |
| CSP allows inline script/style (the page is a single file) | weaker XSS backstop |
| `/docs` (Swagger UI) loads assets from a CDN | one outbound request when that page is opened |
| Dependency audit done once by hand (clean on 2026-12-08); CI file written but never run | new advisories will not be noticed automatically |
| Backups are unencrypted folders | anyone who gets a backup has all the data, including records deleted later |
| No rate limit on ordinary requests | a local process could flood the API |
| Token kept in browser `sessionStorage` | readable by any script on the page |

## Running it safely

```powershell
.venv\Scripts\python -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8000
```

Never use `--host 0.0.0.0`. If something else on the machine must not reach
the API, set `TRIKAL_API_TOKEN`.

## Reporting

This is a private project; record issues in `DEVELOPMENT_LOG.md`.
