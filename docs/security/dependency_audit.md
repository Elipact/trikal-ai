# Dependency audit

| Date | Tool | Input | Result |
|---|---|---|---|
| 2026-12-08 | `pip-audit` (run from a separate throwaway environment) | `requirements.lock.txt` (35 pinned packages) | No known vulnerabilities found |
| 2026-12-09 | `pip-audit` (throwaway environment) | `requirements.lock.txt` (42 pinned packages, after adding `anthropic` and its six dependencies) | No known vulnerabilities found |

What this covers: published advisories for the exact pinned versions on the audit date.
What it does not cover: vulnerabilities not yet published, the Swiss Ephemeris C code inside
`pyswisseph`, this project's own code, or anything about how the packages are used.

Re-run after changing dependencies:

```powershell
python -m venv audit-env
audit-env\Scripts\python -m pip install pip-audit
audit-env\Scripts\python -m pip_audit -r requirements.lock.txt
```

The bill of materials with declared licences is `docs/security/sbom.json`
(`.venv\Scripts\python -m scripts.sbom` regenerates it).
