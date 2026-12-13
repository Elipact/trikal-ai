"""TRIKAL AI API.

Run from the project root (bind to loopback only):
    .venv/Scripts/python -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8000

`/api/v1/*` is the current API. The unversioned `/api/kundali`, `/api/cities`
and `/api/status` routes from prototype v0.1 are kept working unchanged.
"""
from __future__ import annotations

import contextlib
import hmac
import logging
import pathlib
import threading
import time
import uuid
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from astrology_engine.kundali import build_kundali
from astronomy_engine.time_conversion import TimeConversionError
from core import db, security
from core.config import Settings
from core.errors import ApiError
from services import graph, ingestion, retrieval
from services import accounts, ai_batches, keystore
from services import scheduler
from services.book_hunter import jobs as book_jobs

from . import v1
from .schemas import BirthInput

WEB_DIR = pathlib.Path(__file__).resolve().parents[1] / "web"
ACCESS_LOG = logging.getLogger("trikal.access")
OPEN_PATHS = ("/api/v1/health", "/api/v1/ready", "/api/v1/auth/login")
# a session that still has its temporary password may only use these
PASSWORD_CHANGE_PATHS = ("/api/v1/auth/me", "/api/v1/auth/change-password", "/api/v1/auth/logout")
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
VERSION = "0.47.1"
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")

# Approximate city-centre coordinates, for convenience only.
CITIES = [
    {"name": "Ahmedabad", "lat": 23.0225, "lon": 72.5714},
    {"name": "Bengaluru", "lat": 12.9716, "lon": 77.5946},
    {"name": "Bhopal", "lat": 23.2599, "lon": 77.4126},
    {"name": "Chandigarh", "lat": 30.7333, "lon": 76.7794},
    {"name": "Chennai", "lat": 13.0827, "lon": 80.2707},
    {"name": "Delhi", "lat": 28.6139, "lon": 77.2090},
    {"name": "Hyderabad", "lat": 17.3850, "lon": 78.4867},
    {"name": "Jaipur", "lat": 26.9124, "lon": 75.7873},
    {"name": "Kolkata", "lat": 22.5726, "lon": 88.3639},
    {"name": "Lucknow", "lat": 26.8467, "lon": 80.9462},
    {"name": "Mumbai", "lat": 19.0760, "lon": 72.8777},
    {"name": "Patna", "lat": 25.5941, "lon": 85.1376},
    {"name": "Pune", "lat": 18.5204, "lon": 73.8567},
    {"name": "Ujjain", "lat": 23.1765, "lon": 75.7885},
    {"name": "Varanasi", "lat": 25.3176, "lon": 82.9739},
]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    db.migrate(settings.db_path)
    conn = db.connect(settings.db_path)
    try:
        retrieval.ensure_index(conn)  # passages stored before vectors existed get theirs now
        graph.migrate_legacy_edges(conn)  # free-text edges from v0.2 become claims, once
        accounts.bootstrap_admin(conn, settings.admin_email, settings.admin_temp_password)
        ai_batches.recover(conn)  # batches cut off by a restart wait to be resumed
        conn.commit()
    finally:
        conn.close()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        worker = books = None
        if settings.enable_worker:
            worker = ingestion.Worker(settings)
            worker.start()
            books = book_jobs.Worker(settings)  # Book Hunter searches and downloads (one at a time)
            books.start()
            # Build the search index in the background so the first search after a restart is not slow.
            threading.Thread(target=retrieval.warm, args=(settings.db_path,), name="trikal-index-warm",
                             daemon=True).start()
        app.state.worker = worker
        app.state.book_worker = books
        sched = None
        if settings.enable_scheduler:
            sched = scheduler.Scheduler(settings)
            sched.start()
        app.state.scheduler = sched
        try:
            yield
        finally:
            if worker:
                worker.stop()
            if books:
                books.stop()
            if sched:
                sched.stop()

    app = FastAPI(title="TRIKAL AI", version=VERSION, lifespan=lifespan)
    app.state.settings = settings
    keystore.install(settings.db_path.parent)
    app.state.worker = None
    app.state.scheduler = None
    app.state.auth_limiter = security.FailedAuthLimiter()
    app.state.rate_limiter = security.RequestRateLimiter(settings.rate_limit_per_minute)

    def session_access(request: Request, cookie: str) -> ApiError | None:
        """Sign-in by session cookie: valid and unexpired, password already changed (except on the few routes that
        change it), and the CSRF token on every request that changes data."""
        conn = db.connect(settings.db_path)
        try:
            row = accounts.session(conn, cookie)
        finally:
            conn.close()
        if not row:
            return ApiError(401, "session_expired", "Please sign in again")
        if row["must_change_password"] and request.url.path not in PASSWORD_CHANGE_PATHS:
            return ApiError(403, "password_change_required", "Set your own password first")
        if request.method not in SAFE_METHODS and not hmac.compare_digest(
                request.headers.get("x-csrf-token", "").encode(), row["csrf_token"].encode()):
            return ApiError(403, "csrf_failed", "The page is out of date; reload it and try again")
        request.state.account = row
        return None

    @app.middleware("http")
    async def guard(request: Request, call_next):
        rid = uuid.uuid4().hex
        request.state.request_id = rid
        path, started = request.url.path, time.perf_counter()

        def log(status: int) -> None:
            # Path only: query strings can hold search text, and bodies are never logged.
            ACCESS_LOG.info("%s %s %d %.0fms rid=%s", request.method, path, status,
                            (time.perf_counter() - started) * 1000, rid)
        if path.startswith("/api/") and path not in OPEN_PATHS:
            cookie = request.cookies.get(accounts.COOKIE)
            if cookie and not request.headers.get("authorization"):
                denied = session_access(request, cookie)
            else:
                denied = security.check_access(request, settings, app.state.auth_limiter)
            if denied:
                log(denied.status)
                return JSONResponse(denied.body(rid), status_code=denied.status,
                                    headers={"X-Request-ID": rid})
        if path.startswith("/api/"):
            ok, wait = app.state.rate_limiter.allow(request.client.host if request.client else "")
            if not ok:
                log(429)
                err = ApiError(429, "rate_limited", "Too many requests from this address; slow down", retryable=True)
                return JSONResponse(err.body(rid), status_code=429,
                                    headers={"X-Request-ID": rid, "Retry-After": str(wait)})
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        log(response.status_code)
        return response

    hosts = list(settings.allowed_hosts) + (["testserver"] if settings.app_env == "test" else [])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        return JSONResponse(exc.body(getattr(request.state, "request_id", None)), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        if not request.url.path.startswith("/api/v1"):
            return await request_validation_exception_handler(request, exc)
        first = exc.errors()[0] if exc.errors() else {}
        loc = [str(x) for x in first.get("loc", []) if x not in ("body", "query", "path")]
        err = ApiError(422, "invalid_input", first.get("msg", "Invalid request"),
                       field=".".join(loc) or None)
        return JSONResponse(err.body(getattr(request.state, "request_id", None)), status_code=422)

    app.include_router(v1.router)

    # ---- prototype v0.1 routes, kept for compatibility ---------------------

    @app.get("/api/status")
    def status() -> dict:
        return {"system": "TRIKAL AI", "version": app.version,
                "note": "Legacy route; use /api/v1/system/status",
                "working": v1.CAPABILITIES["implemented"],
                "not_built": v1.CAPABILITIES["not_implemented"]}

    @app.get("/api/cities")
    def cities() -> list[dict]:
        return CITIES

    @app.post("/api/kundali")
    def kundali(req: BirthInput) -> dict:
        if not 1800 <= req.birth_date.year <= 2200:
            raise HTTPException(422, "Birth year must be between 1800 and 2200")
        try:
            return build_kundali(
                datetime.combine(req.birth_date, req.birth_time),
                req.timezone, req.latitude, req.longitude,
                req.ayanamsha, req.node_type, req.birth_time_uncertainty_minutes, req.fold, req.birth_time_accuracy)
        except (TimeConversionError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/i18n.json")
    def i18n() -> FileResponse:
        return FileResponse(WEB_DIR / "i18n.json", media_type="application/json",
                            headers={"Cache-Control": "no-store"})

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html", headers={
            "Content-Security-Policy": CSP, "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store"})

    return app


app = create_app()
