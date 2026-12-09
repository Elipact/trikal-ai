# Local load test

Run 2026-12-07 22:43 UTC on Windows 11, Python 3.14.6, 12 logical CPUs.
One server process, empty temporary database, 600 requests from 8 threads, fictional birth data. Rate limit, scheduler and worker switched off for the run.

- Wall time: 5.5 s — 110 requests per second overall
- Errors: 0
- All requests: median 63 ms, p95 150 ms, max 259 ms

| Request | Count | Median ms | p95 ms | Max ms |
|---|---|---|---|---|
| status | 150 | 106 | 206 | 259 |
| ready | 100 | 98 | 179 | 245 |
| page | 50 | 75 | 188 | 233 |
| chart | 100 | 27 | 64 | 114 |
| panchang | 50 | 47 | 92 | 135 |
| transits | 50 | 49 | 110 | 176 |
| search | 100 | 25 | 64 | 121 |

What this does not show: behaviour with a large database, with uploads or reports in progress, on other hardware, or with real network latency. It is one run, not a benchmark.
