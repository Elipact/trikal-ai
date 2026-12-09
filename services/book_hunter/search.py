"""Run one search across the chosen catalogues: bounded query variants, per-host spacing, small
retries for temporary errors only, a short in-memory cache, Internet Archive rights resolution for a
capped number of items, and conservative de-duplication."""
from __future__ import annotations

import asyncio
import json
import pathlib
import random
import re
import sqlite3
import threading
import time
import unicodedata
from collections import OrderedDict
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx

from . import catalogue
from . import providers as P
from . import rights

CACHE_SECONDS, CACHE_MAX = 3600, 200
IA_RESOLVE_MAX = 30
_RETRY_STATUSES = {429, 500, 502, 503, 504}
_GAP = {"openlibrary.org": 1.05, "archive.org": 0.25, "doabooks.org": 0.5, "googleapis.com": 0.2}
_PARALLEL = {"archive.org": 3}  # requests in flight per host family; every other host: one at a time
_cache: "OrderedDict[str, tuple[float, list[dict]]]" = OrderedDict()
_cache_lock = threading.Lock()


class Cancelled(Exception):
    pass


def user_agent(contact: str | None) -> str:
    return "TRIKAL-AI-BookHunter/1.0 (+https://github.com/Elipact/trikal-ai" + (f"; mailto:{contact}" if contact else "") + ")"


class Fetcher:
    """httpx wrapper: a minimum gap between request starts per host family, at most _PARALLEL requests
    in flight (one, except archive.org), and up to two retries (with backoff and jitter) on timeouts,
    connection errors, 429 and 5xx. Other errors are final."""

    def __init__(self, client: httpx.AsyncClient, sleep: Callable[[float], Any] = asyncio.sleep,
                 cancelled: Callable[[], bool] = lambda: False) -> None:
        self.client, self.sleep, self.cancelled = client, sleep, cancelled
        self.locks: dict[str, asyncio.Lock] = {}
        self.slots: dict[str, asyncio.Semaphore] = {}
        self.last: dict[str, float] = {}

    def _family(self, url: str) -> str:
        host = (urlsplit(url).hostname or "").casefold()
        return next((d for d in _GAP if host == d or host.endswith("." + d)), host)

    async def get(self, url: str, **kw: Any) -> httpx.Response:
        fam = self._family(url)
        lock = self.locks.setdefault(fam, asyncio.Lock())
        slots = self.slots.setdefault(fam, asyncio.Semaphore(_PARALLEL.get(fam, 1)))
        for attempt in range(3):
            if self.cancelled():
                raise Cancelled()
            async with slots:
                async with lock:  # spacing between the starts of two requests to the same host family
                    wait = _GAP.get(fam, 0.2) - (time.monotonic() - self.last.get(fam, 0.0))
                    if wait > 0:
                        await self.sleep(wait)
                    self.last[fam] = time.monotonic()
                try:
                    resp = await self.client.get(url, **kw)
                    error = None
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    resp, error = None, exc
            if resp is not None and resp.status_code not in _RETRY_STATUSES:
                return resp
            if attempt == 2:
                if error:
                    raise error
                return resp
            retry_after = 0.0
            if resp is not None and (resp.headers.get("retry-after") or "").isdigit():
                retry_after = min(float(resp.headers["retry-after"]), 5.0)
            await self.sleep(max(retry_after, 0.5 * 2 ** attempt) + random.uniform(0, 0.3))
        raise RuntimeError("unreachable")


def _cache_get(key: str) -> list[P.Book] | None:
    with _cache_lock:
        hit = _cache.get(key)
        if not hit or time.monotonic() - hit[0] > CACHE_SECONDS:
            _cache.pop(key, None)
            return None
        _cache.move_to_end(key)
        return [P.Book.model_validate(b) for b in hit[1]]


def _cache_put(key: str, books: list[P.Book]) -> None:
    with _cache_lock:
        _cache[key] = (time.monotonic(), [b.model_dump() for b in books])
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def variants(req: dict, limit: int) -> list[P.Query]:
    """The owner's search, plus (in deep mode) at most two narrower field searches built from what
    they typed. No AI is used and nothing is invented."""
    subject = ", ".join(req.get("subjects") or []) or None
    base = P.Query(text=req.get("query"), title=req.get("title"), author=req.get("author"), isbn=req.get("isbn"),
                   subject=subject, publisher=req.get("publisher"), language=req.get("language"),
                   year_from=req.get("year_from"), year_to=req.get("year_to"), limit=limit)
    out = [base]
    if req.get("deep_search"):
        common = {"language": base.language, "year_from": base.year_from, "year_to": base.year_to, "limit": limit}
        if base.isbn:
            out.append(P.Query(isbn=base.isbn, **common))
        if base.title and base.author:
            out.append(P.Query(title=base.title, author=base.author, **common))
        elif base.text and not (base.title or base.author):
            out.append(P.Query(title=base.text, **common))
            if len(base.text.split()) <= 4:
                out.append(P.Query(author=base.text, **common))
        if base.subject and (base.text or base.title):
            out.append(P.Query(subject=base.subject, text=base.text or base.title, **common))
    seen, unique = set(), []
    for q in out:
        k = q.model_dump_json(exclude_none=True)
        if k not in seen:
            seen.add(k)
            unique.append(q)
    return unique[:3]


def fold(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    return re.sub(r"[\W_]+", " ", s, flags=re.UNICODE).strip()


_ORDER = {rights.ELIGIBLE: 0, rights.REVIEW: 1, rights.NOT_AVAILABLE: 2, rights.RESTRICTED: 3}


def deduplicate(books: list[P.Book]) -> tuple[list[P.Book], int]:
    """Merge records only when they share a valid ISBN, or the same folded title, first author AND
    year. Different translations, editions or years stay separate. Merged records keep every
    provider's link in ``also_found``; the record with the best download state leads."""
    by_id: dict[tuple[str, str], P.Book] = {}
    for b in books:  # the same item returned by two query variants
        by_id.setdefault((b.provider, b.external_id), b)
    groups: list[list[P.Book]] = []
    index: dict[tuple, int] = {}
    for b in by_id.values():
        keys: list[tuple] = [("isbn", i) for i in b.isbns]
        year = rights.year_of(b.year)
        if fold(b.title) and b.authors and year:
            keys.append(("tay", fold(b.title), fold(b.authors[0]), year))
        hit = next((index[k] for k in keys if k in index), None)
        if hit is None:
            hit = len(groups)
            groups.append([])
        groups[hit].append(b)
        for k in keys:
            index.setdefault(k, hit)
    out: list[P.Book] = []
    for g in groups:
        g.sort(key=lambda x: (_ORDER.get(x.eligibility, 9), not x.manual_file))
        lead = g[0]
        if len(g) > 1:
            also = [{"provider": x.provider, "external_id": x.external_id, "landing_url": x.landing_url,
                     "eligibility": x.eligibility} for x in g[1:]]
            isbns = sorted({i for x in g for i in x.isbns})
            lead = lead.model_copy(update={"also_found": also, "isbns": isbns})
        out.append(lead)
    return out, len(by_id) - len(out)


def keep(b: P.Book, req: dict) -> bool:
    formats = set(req.get("formats") or [])
    if formats and b.eligibility == rights.ELIGIBLE and b.file_format not in formats:
        return False
    if req.get("downloadable_only") and b.eligibility != rights.ELIGIBLE:
        return False
    y = rights.year_of(b.year)
    if y is not None and ((req.get("year_from") and y < req["year_from"]) or (req.get("year_to") and y > req["year_to"])):
        return False
    return True


async def run(req: dict, *, contact: str | None, timeout: float, allow_nc: bool, max_file_bytes: int,
              google_key: str | None, per_provider: int, on_step: Callable[[str, dict], None],
              cancelled: Callable[[], bool], transport: httpx.AsyncBaseTransport | None = None,
              sleep: Callable[[float], Any] = asyncio.sleep, allow_nd: bool = False,
              catalogue_path: pathlib.Path | None = None) -> tuple[list[P.Book], list[dict], int]:
    """Returns (results, provider statuses, merged count). ``on_step(provider, status)`` is called
    after every provider query so progress reflects work actually done."""
    chosen = [p for p in P.PROVIDERS if p in (req.get("providers") or P.PROVIDERS)]
    qs = variants(req, per_provider)
    formats = set(req.get("formats") or [])
    status = {p: {"provider": p, "label": P.LABELS[p], "status": "queued", "results": 0, "message": None,
                  "queries": 0} for p in chosen}
    headers = {"User-Agent": user_agent(contact), "Accept": "application/json"}
    async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=min(timeout, 8.0)), headers=headers,
                                 follow_redirects=True, max_redirects=3, transport=transport) as client:
        f = Fetcher(client, sleep, cancelled)

        async def one(p: str) -> list[P.Book]:
            st, found, errors = status[p], [], []
            st["status"] = "running"
            for q in qs:
                if cancelled():
                    raise Cancelled()
                key = json.dumps([p, q.model_dump(exclude_none=True), allow_nc, allow_nd, sorted(formats),
                                  bool(google_key) if p == "google_books" else None], sort_keys=True)
                cached = _cache_get(key)
                try:
                    if cached is None:
                        cached = await P.SEARCHERS[p](q, f.get, api_key=google_key, allow_nc=allow_nc, allow_nd=allow_nd,
                                                      formats=formats, catalogue_path=catalogue_path)
                        _cache_put(key, cached)
                    found.extend(cached)
                except Cancelled:
                    raise
                except httpx.HTTPStatusError as exc:
                    code = exc.response.status_code
                    errors.append(f"HTTP {code}" + (" (the provider refused this server's address or needs an API key)"
                                                    if code in (401, 403) else ""))
                except catalogue.Missing:
                    errors.append("the DOAB list has not been downloaded yet (Book Hunter, 'DOAB list', Update)")
                except (httpx.HTTPError, ValueError, TypeError, KeyError, sqlite3.Error) as exc:
                    errors.append(type(exc).__name__)
                st["queries"] += 1
                on_step(p, st)
            st["results"] = len(found)
            st["status"] = "error" if errors and not found else "partial" if errors else "ok"
            st["message"] = "; ".join(sorted(set(errors)))[:300] or None
            return found

        outcomes = await asyncio.gather(*(one(p) for p in chosen), return_exceptions=True)
        books: list[P.Book] = []
        for p, o in zip(chosen, outcomes):
            if isinstance(o, Cancelled):
                raise o
            if isinstance(o, BaseException):
                status[p].update(status="error", message=type(o).__name__)
                continue
            books.extend(o)

        # Internet Archive records (and public scans Open Library points to) need the item's own
        # metadata before anything can be eligible. Capped per search.
        known = {b.external_id for b in books if b.provider == "internet_archive"}
        for b in list(books):
            if b.provider == "open_library" and b.raw.get("ebook_access") == "public":
                for ident in b.raw.get("ia") or []:
                    if ident not in known:
                        known.add(ident)
                        books.append(P.Book(provider="internet_archive", external_id=ident, title=b.title,
                                            authors=b.authors, year=b.year, language=b.language, isbns=b.isbns,
                                            landing_url=f"https://archive.org/details/{ident}",
                                            reason="Item details not checked yet"))
                        break
        ia = [i for i, b in enumerate(books) if b.provider == "internet_archive" and b.eligibility == rights.REVIEW]
        if ia and "internet_archive" not in status:
            status["internet_archive"] = {"provider": "internet_archive", "label": P.LABELS["internet_archive"],
                                          "status": "ok", "results": 0, "message": "item checks only", "queries": 0}
        if ia:
            on_step("__items__", {"total": min(len(ia), IA_RESOLVE_MAX)})
        for i in ia[IA_RESOLVE_MAX:]:
            books[i] = books[i].model_copy(update={"reason": "Not checked (per-search limit); open the item page"})

        async def check(i: int) -> None:
            if cancelled():
                raise Cancelled()
            try:
                books[i] = await P.resolve_internet_archive(books[i], f.get, allow_nc=allow_nc, formats=formats,
                                                            max_bytes=max_file_bytes, allow_nd=allow_nd)
            except Cancelled:
                raise
            except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
                books[i] = books[i].model_copy(update={"reason": f"Item check failed ({type(exc).__name__}); "
                                                                 "open the item page"})
            on_step("internet_archive:item", {})

        checked = await asyncio.gather(*(check(i) for i in ia[:IA_RESOLVE_MAX]), return_exceptions=True)
        for c in checked:
            if isinstance(c, BaseException):
                raise c
    unique, merged = deduplicate(books)
    unique = [b for b in unique if keep(b, req)]
    return unique, list(status.values()), merged


def total_steps(req: dict, per_provider: int) -> int:
    chosen = [p for p in P.PROVIDERS if p in (req.get("providers") or P.PROVIDERS)]
    return len(chosen) * len(variants(req, per_provider))
