# Release checklist

Status on 2026-12-08, version 0.11.0. **The software is not releasable.** It is fit for one
person's private use on their own computer. Each line is either done (with where it is proven),
not done, or needs the owner.

## Gates that block ANY distribution or hosting

| Gate | Status |
|---|---|
| Swiss Ephemeris licence decided (AGPL source release, or paid professional licence) | **Needs the owner.** Not decided. |
| This project's own licence chosen | **Needs the owner.** None chosen. |
| User accounts, sessions, password or OIDC login | Not done. One shared token only (ADR 0003). |
| Encryption of the database, backups and retained files at rest | Not done. |
| TLS | Not done. Plain HTTP on loopback. |
| External security review | Not done. |
| Privacy/consumer-law review for the intended region | **Needs the owner** and qualified advice. |

## Engineering readiness

| Item | Status | Evidence |
|---|---|---|
| Automated tests pass in a real environment | Done | `SYSTEM_STATE.json` → `last_test_run` |
| Requirements matrix current | Done | `REQUIREMENTS_MATRIX.md` |
| Schema migrations with pre-upgrade backup; failed migration leaves schema untouched | Done | `test_foundation` |
| Backup, verification and restore, rehearsed | Done | `test_operations::test_backup_restore_rehearsal_brings_everything_back`; real run recorded in `DEVELOPMENT_LOG.md` |
| Restore of an older-schema backup | Done | `test_backup_from_an_older_schema_is_upgraded_on_restore` |
| Health and readiness endpoints | Done | `test_ready_reports_real_problems` |
| Dependency vulnerability audit | Done once, by hand | `docs/security/dependency_audit.md` |
| Bill of materials and licence notices | Done | `docs/security/sbom.json`, `LICENSES.md` |
| Locked dependency versions | Done | `requirements.lock.txt` |
| Token-guess throttling; access log without private text | Done | `test_repeated_wrong_tokens_*`, `test_access_log_*` |
| CI pipeline | **Written, never run** | `.github/workflows/ci.yml` (project is not in a GitHub repository) |
| Container image and compose file | **Written, never built** | `deploy/` (Docker is not installed here) |
| Rate limiting of ordinary requests | Not done | — |
| Parser memory limit / OS sandbox; malware scanning | Not done | — |
| Load test with a stated workload | Not done | — |
| Monitoring and alerting | Not done (nothing to monitor until hosted) | — |
| Automated browser end-to-end tests | Not done | — |
| Screen-reader test | Not done | — |
| Clean install from README on a second machine | Not done | Only this machine has been used |
| Rollback procedure for app versions | Partly: database backups exist; no packaged releases to roll back to | — |

## Functional completeness against the specification

See `ROADMAP.md`. Phases 00–05, 09 and 13 are complete; 07, 08, 12, 17 and 18 are partial;
06, 10, 11, 14, 15, 16, 19 and 20 are not started or blocked. There is no interpretation engine,
no AI model, no forecasting model, and no evidence that any traditional method predicts anything.

## Before the first hosted or shared use, in order

1. Owner decisions in the first table.
2. Accounts and sessions; encryption at rest; TLS termination.
3. Run the CI workflow and build the container; fix what the first runs show.
4. Security review of upload parsing, URL fetching and the token model.
5. Load test, monitoring, a second-machine install from the README.
