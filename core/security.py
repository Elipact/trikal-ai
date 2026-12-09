"""Access control for the single-owner local deployment.

Two modes:
- no token configured: only loopback clients may call the API (private local mode);
- TRIKAL_API_TOKEN configured: every API call needs `Authorization: Bearer <token>`.

Production refuses to start without a token (see core.config). This is access
scaffolding for one owner, not multi-user authentication.
"""
from __future__ import annotations

import hmac
import threading
import time
from collections import deque

from starlette.requests import Request

from .config import Settings
from .errors import ApiError

LOOPBACK = {"127.0.0.1", "::1"}


class FailedAuthLimiter:
    """Slows down guessing of the API token: after `limit` wrong tokens from one address within
    `window` seconds, that address is refused (even with the right token) until the window passes.
    In memory only; it resets when the server restarts."""

    def __init__(self, limit: int = 10, window: float = 60.0, clock=time.monotonic) -> None:
        self.limit, self.window, self.clock = limit, window, clock
        self._failures: dict[str, deque] = {}
        self._lock = threading.Lock()

    def _recent(self, host: str) -> deque:
        q = self._failures.setdefault(host, deque())
        cutoff = self.clock() - self.window
        while q and q[0] <= cutoff:
            q.popleft()
        return q

    def blocked(self, host: str) -> bool:
        with self._lock:
            return len(self._recent(host)) >= self.limit

    def record_failure(self, host: str) -> None:
        with self._lock:
            self._recent(host).append(self.clock())


class RequestRateLimiter:
    """A general ceiling on API requests per client address: at most `limit` in any `window`
    seconds. It protects the single-process server from a runaway script; it is not a defence
    against a distributed attack. In memory only; it resets when the server restarts.
    A limit of 0 switches it off."""

    def __init__(self, limit: int = 600, window: float = 60.0, clock=time.monotonic) -> None:
        self.limit, self.window, self.clock = limit, window, clock
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def allow(self, host: str) -> tuple[bool, int]:
        """Returns (allowed, seconds until a slot frees up)."""
        if self.limit <= 0:
            return True, 0
        with self._lock:
            now = self.clock()
            q = self._hits.setdefault(host, deque())
            while q and q[0] <= now - self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False, max(1, int(q[0] + self.window - now) + 1)
            q.append(now)
            if len(self._hits) > 10_000:          # forget idle addresses so the table cannot grow without bound
                for k in [k for k, v in self._hits.items() if not v]:
                    del self._hits[k]
            return True, 0


def check_access(request: Request, settings: Settings, limiter: FailedAuthLimiter | None = None) -> ApiError | None:
    host = request.client.host if request.client else ""
    if settings.api_token:
        if limiter and limiter.blocked(host):
            return ApiError(429, "too_many_attempts",
                            "Too many wrong tokens from this address; wait a minute and try again",
                            retryable=True)
        header = request.headers.get("authorization", "")
        scheme, _, supplied = header.partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(
                supplied.strip().encode(), settings.api_token.encode()):
            if limiter and header:  # a missing header is not a guess
                limiter.record_failure(host)
            return ApiError(401, "unauthorized", "Missing or invalid bearer token")
        return None
    if host in LOOPBACK or (settings.app_env == "test" and host == "testclient"):
        return None
    return ApiError(403, "remote_access_denied",
                    "This server has no API token configured and only accepts local connections")
