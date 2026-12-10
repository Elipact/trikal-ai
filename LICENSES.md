# Licences

Licences below are read from the installed packages' own metadata on
2026-12-07 (versions in `requirements.lock.txt`). This is an inventory, not
legal advice, and transitive dependencies have not been reviewed one by one.

| Package | Version | Licence (declared) | Used for |
|---|---|---|---|
| pyswisseph (Swiss Ephemeris) | 2.10.3.2 | **AGPL-3.0** (dual: paid professional licence from Astrodienst) | planetary positions, ascendant |
| fastapi | 0.165.2 | MIT | HTTP API |
| starlette | 1.10.0 | BSD-3-Clause | HTTP layer |
| uvicorn | 0.56.0 | BSD-3-Clause | server |
| pydantic | 2.14.4 | MIT | request validation |
| python-multipart | 0.0.34 | Apache-2.0 | file upload parsing |
| pypdf | 6.21.4 | BSD-3-Clause | PDF text extraction |
| python-docx | 1.2.0 | MIT | DOCX text extraction |
| lxml | 6.2.1 | BSD-3-Clause | used by python-docx |
| tzdata | 2026.6 | Apache-2.0 | IANA time zones on Windows |
| anthropic (Anthropic Python SDK) | 1.17.0 | MIT | Claude provider chosen by the owner (added 2026-12-09) |
| httpx2, httpcore2, jiter, sniffio, truststore, docstring_parser | 2.18.1, 2.18.1, 0.19.0, 1.3.1, 0.10.5, 0.18.0 | BSD-3-Clause, BSD-3-Clause, MIT, MIT/Apache-2.0, MIT, MIT | used by anthropic |
| numpy | 2.5.5 | BSD-3-Clause | in-memory vector index for retrieval (added 2026-12-10) |
| GeoNames place data (`core/places.tsv`) | dump of 2026-12-10 | CC BY 4.0 | place search: name to latitude, longitude, time zone; credited on the page |
| pytest, httpx | 9.2.0, 0.29.0 | MIT, BSD-3-Clause | tests only |

## Release blocker: Swiss Ephemeris

AGPL applies to the combined program. Private use on your own machine is
fine. Before giving the software to anyone else or offering it as a network
service you must either publish the complete source under AGPL-compatible
terms or buy the professional licence. No professional licence is held.
Terms: https://www.astro.com/swisseph/swephinfo_e.htm — read the current
text yourself before deciding. The ephemeris calls are isolated in
`astronomy_engine/` so the library can be replaced.

## This project's own licence

Not chosen yet. Until one is added, no licence is granted to third parties.

## Reference data

`tests/fixtures/horizons_reference.json` holds values retrieved from NASA JPL
Horizons (US Government work; see JPL's usage policy). `docs/legacy_v0.1_package/`
is the earlier prototype kept for reference and import testing.
