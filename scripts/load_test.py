"""Small local load test: one server process, a temporary empty database, fictional requests.

    python scripts/load_test.py [--requests 600] [--concurrency 8] [--out docs/operations/load_test.md]

It starts the real server (uvicorn) on a free loopback port with a database in a temporary
folder, sends a fixed mix of requests from several threads, and reports latency percentiles and
errors. It measures this machine only; it says nothing about another computer or about many
users, and the server is a single process by design.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import platform
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone

import httpx

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIRTH = {"birth_date": "2000-01-01", "birth_time": "12:00:00", "timezone": "Asia/Kolkata",
         "latitude": 28.6139, "longitude": 77.2090}
MIX = [
    ("status", "GET", "/api/v1/system/status", None, 3),
    ("ready", "GET", "/api/v1/ready", None, 2),
    ("page", "GET", "/", None, 1),
    ("chart", "POST", "/api/v1/charts/calculate", BIRTH, 2),
    ("panchang", "POST", "/api/v1/panchang", {"date": "2024-01-25", "time": "12:00:00", "timezone": "Asia/Kolkata",
                                              "latitude": 28.6139, "longitude": 77.2090}, 1),
    ("transits", "POST", "/api/v1/transits", {"birth": BIRTH, "transit_date": "2024-01-01", "horizon_years": 1}, 1),
    ("search", "GET", "/api/v1/knowledge/search?q=fictional", None, 2),
]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def pct(values: list[float], q: float) -> float:
    values = sorted(values)
    return values[min(int(len(values) * q), len(values) - 1)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--requests", type=int, default=600)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    plan = [m for m in MIX for _ in range(m[4])]
    jobs = [plan[i % len(plan)] for i in range(args.requests)]
    port = free_port()
    with tempfile.TemporaryDirectory(prefix="trikal-load-") as tmp:
        env = {**os.environ, "APP_ENV": "local", "TRIKAL_DB": str(pathlib.Path(tmp) / "load.sqlite3"),
               "RATE_LIMIT_PER_MINUTE": "0", "ENABLE_SCHEDULER": "false", "ENABLE_WORKER": "false"}
        env.pop("TRIKAL_API_TOKEN", None)
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1",
                                   "--port", str(port), "--no-access-log", "--log-level", "warning"],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(100):
                try:
                    if httpx.get(base + "/api/v1/ready", timeout=2).status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.2)
            else:
                print("server did not start:", server.stderr.read().decode(errors="replace")[-500:])
                return 2
            results: dict[str, list[float]] = {m[0]: [] for m in MIX}
            errors: list[str] = []
            lock, cursor = threading.Lock(), iter(jobs)

            def worker() -> None:
                with httpx.Client(base_url=base, timeout=60) as c:
                    while True:
                        with lock:
                            job = next(cursor, None)
                        if job is None:
                            return
                        name, method, path, body, _ = job
                        t0 = time.perf_counter()
                        try:
                            r = c.request(method, path, json=body)
                            ok = r.status_code == 200
                        except httpx.HTTPError as exc:
                            ok, r = False, type(exc).__name__
                        dt = (time.perf_counter() - t0) * 1000
                        with lock:
                            results[name].append(dt)
                            if not ok:
                                errors.append(f"{name}: {getattr(r, 'status_code', r)}")

            started = time.perf_counter()
            threads = [threading.Thread(target=worker) for _ in range(args.concurrency)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            wall = time.perf_counter() - started
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()

    every = [v for vs in results.values() for v in vs]
    lines = [
        "# Local load test",
        "",
        f"Run {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} on {platform.system()} {platform.release()}, "
        f"Python {platform.python_version()}, {os.cpu_count()} logical CPUs.",
        f"One server process, empty temporary database, {args.requests} requests from {args.concurrency} threads, "
        "fictional birth data. Rate limit, scheduler and worker switched off for the run.",
        "",
        f"- Wall time: {wall:.1f} s — {args.requests / wall:.0f} requests per second overall",
        f"- Errors: {len(errors)}" + (" — " + ", ".join(sorted(set(errors))[:10]) if errors else ""),
        f"- All requests: median {statistics.median(every):.0f} ms, p95 {pct(every, 0.95):.0f} ms, max {max(every):.0f} ms",
        "",
        "| Request | Count | Median ms | p95 ms | Max ms |",
        "|---|---|---|---|---|",
    ]
    for name, vs in results.items():
        lines.append(f"| {name} | {len(vs)} | {statistics.median(vs):.0f} | {pct(vs, 0.95):.0f} | {max(vs):.0f} |")
    lines += ["", "What this does not show: behaviour with a large database, with uploads or reports in progress, "
                  "on other hardware, or with real network latency. It is one run, not a benchmark.", ""]
    text = "\n".join(lines)
    print(text)
    if args.out:
        out = ROOT / args.out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
