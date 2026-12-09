"""Catalogue adapters. Each one turns a provider's public JSON into ``Book`` records.

They read metadata only: no login, no borrowing, no HTML scraping, no lending files. Whether a
file may be downloaded is decided by ``rights.evaluate`` from what the record itself states.

Response shapes were checked against live responses on 2026-12-10 (Internet Archive search and
metadata, Open Library search) or, where the API refused this machine, against the provider's
documented format (Google Books needs an API key; DOAB's REST API returned 403 to this machine,
its field names were confirmed from its OAI-PMH record).
"""
from __future__ import annotations

import re
from typing import Any, Awaitable, Callable
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field

from . import rights

IA_SEARCH = "https://archive.org/advancedsearch.php"
IA_METADATA = "https://archive.org/metadata/{id}"
OL_SEARCH = "https://openlibrary.org/search.json"
GB_SEARCH = "https://www.googleapis.com/books/v1/volumes"
DOAB_SEARCH = "https://directory.doabooks.org/rest/search"

PROVIDERS = ("internet_archive", "open_library", "google_books", "doab")
LABELS = {"internet_archive": "Internet Archive", "open_library": "Open Library",
          "google_books": "Google Books", "doab": "DOAB / OAPEN"}

# Two-letter codes the UI offers -> MARC three-letter codes used by IA and Open Library.
LANG3 = {"en": "eng", "hi": "hin", "sa": "san", "ur": "urd", "bn": "ben", "ta": "tam", "te": "tel", "mr": "mar",
         "gu": "guj", "kn": "kan", "ml": "mal", "pa": "pan", "fr": "fre", "de": "ger", "es": "spa", "it": "ita"}


class Query(BaseModel):
    """One concrete search sent to a provider (a variant of the owner's request)."""
    model_config = ConfigDict(extra="forbid")
    text: str | None = None
    title: str | None = None
    author: str | None = None
    isbn: str | None = None
    subject: str | None = None
    publisher: str | None = None
    language: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    limit: int = 20


class Book(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    external_id: str = Field(min_length=1, max_length=300)
    title: str = Field(min_length=1, max_length=600)
    authors: list[str] = Field(default_factory=list)
    publisher: str | None = None
    year: str | None = None
    language: str | None = None
    subjects: list[str] = Field(default_factory=list)
    isbns: list[str] = Field(default_factory=list)
    description: str | None = None
    landing_url: str
    download_url: str | None = None
    file_format: str | None = None
    file_size: int | None = None
    license_name: str | None = None
    license_url: str | None = None
    rights_evidence: str | None = None
    availability: str = "unknown"
    eligibility: str = rights.REVIEW
    reason: str = "Rights not checked"
    also_found: list[dict] = Field(default_factory=list)
    raw: dict[str, Any] = Field(default_factory=dict)


Get = Callable[..., Awaitable[httpx.Response]]


# ---- small helpers ------------------------------------------------------------------------------

def _first(v: Any) -> str | None:
    if isinstance(v, list):
        return _first(v[0]) if v else None
    if v is None:
        return None
    s = re.sub(r"\s+", " ", str(v)).strip()
    return s or None


def _list(v: Any, limit: int = 30) -> list[str]:
    vals = v if isinstance(v, list) else [v] if v is not None else []
    out: list[str] = []
    for x in vals:
        s = _first(x)
        if s and s not in out:
            out.append(s[:300])
        if len(out) >= limit:
            break
    return out


def _clip(v: Any, n: int) -> str | None:
    s = _first(v)
    return s[:n] if s else None


def _plain(v: Any, n: int = 2000) -> str | None:
    s = _first(v)
    if not s:
        return None
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()[:n] or None


def isbn_ok(value: str) -> str | None:
    """Canonical ISBN-10/13 (digits, X), or None if the check digit is wrong."""
    s = re.sub(r"[^0-9Xx]", "", value or "").upper()
    if len(s) == 10 and s[:9].isdigit() and (s[9].isdigit() or s[9] == "X"):
        total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(s))
        return s if total % 11 == 0 else None
    if len(s) == 13 and s.isdigit():
        total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(s[:12]))
        return s if (10 - total % 10) % 10 == int(s[12]) else None
    return None


def _words(text: str) -> str:
    """User text with search-syntax characters removed (it is never passed as query syntax)."""
    cleaned = re.sub(r"[^\w\s'.-]", " ", text or "", flags=re.UNICODE)
    cleaned = re.sub(r"\b(AND|OR|NOT|TO)\b", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()[:200]


def _raw(d: dict, keys: tuple[str, ...]) -> dict:
    out = {}
    for k in keys:
        if k in d and d[k] not in (None, "", []):
            v = d[k]
            out[k] = v[:10] if isinstance(v, list) else (str(v)[:300] if not isinstance(v, (int, float, bool)) else v)
    return out


# ---- Internet Archive ---------------------------------------------------------------------------

def ia_query(q: Query) -> str:
    parts = ["mediatype:texts"]
    if q.isbn:
        parts.append(f"isbn:({_words(q.isbn)})")
    for field, value in (("title", q.title), ("creator", q.author), ("subject", q.subject),
                         ("publisher", q.publisher)):
        w = _words(value or "")
        if w:
            parts.append(f"{field}:({w})")
    w = _words(q.text or "")
    if w:
        parts.append(f"({w})")
    if q.year_from or q.year_to:
        parts.append(f"year:[{q.year_from or 1000} TO {q.year_to or 2100}]")
    if q.language:
        code = LANG3.get(q.language, _words(q.language))
        parts.append(f"language:({code})")
    return " AND ".join(parts)


async def search_internet_archive(q: Query, get: Get, **_: Any) -> list[Book]:
    fields = ["identifier", "title", "creator", "year", "date", "publisher", "language", "subject",
              "description", "licenseurl", "rights", "possible-copyright-status", "access-restricted-item"]
    r = await get(IA_SEARCH, params={"q": ia_query(q), "fl[]": fields, "rows": q.limit, "page": 1,
                                     "output": "json", "sort[]": "downloads desc"})
    r.raise_for_status()
    docs = ((r.json() or {}).get("response") or {}).get("docs") or []
    out: list[Book] = []
    for d in docs:
        ident, title = _clip(d.get("identifier"), 300), _clip(d.get("title"), 600)
        if not ident or not title:
            continue
        restricted = str(d.get("access-restricted-item", "")).lower() == "true"
        out.append(Book(
            provider="internet_archive", external_id=ident, title=title, authors=_list(d.get("creator")),
            publisher=_clip(d.get("publisher"), 300), year=_clip(d.get("year") or d.get("date"), 40),
            language=_clip(d.get("language"), 40), subjects=_list(d.get("subject"), 20),
            description=_plain(d.get("description")),
            landing_url=f"https://archive.org/details/{quote(ident, safe='')}",
            eligibility=rights.RESTRICTED if restricted else rights.REVIEW,
            reason=("Borrow-only (lending library) item; it is never downloaded" if restricted else
                    "Item details not checked yet"),
            availability="lending library" if restricted else "catalogued",
            raw=_raw(d, ("licenseurl", "rights", "possible-copyright-status", "date"))))
    return out


_IA_FORMAT_ORDER = (("Text PDF", "pdf"), ("Additional Text PDF", "pdf"), ("Image Container PDF", "pdf"),
                    ("EPUB", "epub"), ("DjVuTXT", "txt"))


def ia_pick_file(files: list[dict], formats: set[str], max_bytes: int) -> tuple[dict, str] | None:
    """The best public file: a PDF with a text layer first. Encrypted, private or lending files never."""
    best: tuple[int, dict, str] | None = None
    for f in files:
        name, fmt_label = str(f.get("name") or ""), str(f.get("format") or "")
        low = (name + " " + fmt_label).lower()
        if str(f.get("private", "")).lower() == "true" or "encrypted" in low or "lcp" in low or "acs" in low.split():
            continue
        for rank, (label, fmt) in enumerate(_IA_FORMAT_ORDER):
            if fmt_label == label and (not formats or fmt in formats):
                try:
                    size = int(f.get("size") or 0)
                except (TypeError, ValueError):
                    size = 0
                if size and size > max_bytes:
                    break
                if best is None or rank < best[0]:
                    best = (rank, f, fmt)
                break
    return (best[1], best[2]) if best else None


async def resolve_internet_archive(book: Book, get: Get, *, allow_nc: bool, formats: set[str],
                                   max_bytes: int) -> Book:
    """Read one item's own metadata and file list and decide eligibility. No file bytes are fetched."""
    r = await get(IA_METADATA.format(id=quote(book.external_id, safe="")))
    r.raise_for_status()
    payload = r.json() or {}
    md = payload.get("metadata") or {}
    if not md:
        return book.model_copy(update={"eligibility": rights.NOT_AVAILABLE, "reason": "The item has no metadata"})
    evidence = rights._text(md.get("rights"), md.get("licenseurl"), md.get("possible-copyright-status"))
    update: dict[str, Any] = {"rights_evidence": evidence[:1000] or None}
    if str(md.get("access-restricted-item", "")).lower() == "true" or "inlibrary" in _list(md.get("collection"), 50) \
            or "printdisabled" in _list(md.get("collection"), 50):
        return book.model_copy(update={**update, "eligibility": rights.RESTRICTED, "availability": "lending library",
                                       "reason": "Borrow-only (lending library) item; it is never downloaded"})
    decision = rights.evaluate(md.get("rights"), md.get("licenseurl"), md.get("possible-copyright-status"),
                               allow_nc=allow_nc)
    year = rights.year_of(md.get("date") or md.get("year"))
    picked = ia_pick_file(payload.get("files") or [], formats, max_bytes)
    update.update(license_name=decision.licence_name, license_url=decision.licence_url,
                  year=book.year or _clip(md.get("date"), 40))
    if decision.state != rights.ELIGIBLE:
        return book.model_copy(update={**update, "eligibility": decision.state, "reason": decision.reason})
    if year is None or year > rights.IA_PUBLIC_DOMAIN_YEAR:
        return book.model_copy(update={**update, "eligibility": rights.REVIEW, "reason": (
            "Internet Archive licences are set by the uploader; without a publication year up to "
            f"{rights.IA_PUBLIC_DOMAIN_YEAR} this cannot be confirmed. Check the item page.")})
    if not picked:
        return book.model_copy(update={**update, "eligibility": rights.NOT_AVAILABLE,
                                       "reason": "No public PDF, EPUB or text file of an accepted size is listed"})
    f, fmt = picked
    url = f"https://archive.org/download/{quote(book.external_id, safe='')}/{quote(str(f['name']), safe='/')}"
    try:
        size = int(f.get("size") or 0) or None
    except (TypeError, ValueError):
        size = None
    return book.model_copy(update={**update, "download_url": url, "file_format": fmt, "file_size": size,
                                   "eligibility": rights.ELIGIBLE, "availability": "public file",
                                   "reason": decision.reason + f"; published {year}"})


# ---- Open Library -------------------------------------------------------------------------------

async def search_open_library(q: Query, get: Get, **_: Any) -> list[Book]:
    params: dict[str, Any] = {"limit": q.limit, "fields": "key,title,author_name,first_publish_year,publisher,isbn,"
                                                         "subject,language,ebook_access,ia,has_fulltext"}
    for k, v in (("title", q.title), ("author", q.author), ("subject", q.subject), ("publisher", q.publisher)):
        if v:
            params[k] = _words(v)
    if q.isbn:
        params["isbn"] = re.sub(r"[^0-9Xx]", "", q.isbn)
    if q.text:
        params["q"] = _words(q.text)
    if q.language:
        params["language"] = LANG3.get(q.language, q.language)
    if q.year_from or q.year_to:
        params["first_publish_year"] = f"[{q.year_from or 1000} TO {q.year_to or 2100}]"
    if "q" not in params and not any(k in params for k in ("title", "author", "subject", "publisher", "isbn")):
        return []
    r = await get(OL_SEARCH, params=params)
    r.raise_for_status()
    out: list[Book] = []
    for d in (r.json() or {}).get("docs") or []:
        key, title = _clip(d.get("key"), 300), _clip(d.get("title"), 600)
        if not key or not title:
            continue
        access = str(d.get("ebook_access") or "no_ebook")
        ia_ids = _list(d.get("ia"), 5)
        if access in ("borrowable", "printdisabled"):
            state, reason, avail = rights.RESTRICTED, "Borrow-only on Open Library; it is never downloaded", "borrow only"
        elif access == "public" and ia_ids:
            state, reason, avail = rights.REVIEW, "A public scan exists on Internet Archive; its rights are checked there", \
                "public scan on Internet Archive"
        else:
            state, reason, avail = rights.NOT_AVAILABLE, "Catalogue record only; no downloadable file", "catalogue only"
        out.append(Book(
            provider="open_library", external_id=key, title=title, authors=_list(d.get("author_name")),
            publisher=_clip(d.get("publisher"), 300), year=_clip(d.get("first_publish_year"), 40),
            language=_clip(d.get("language"), 40), subjects=_list(d.get("subject"), 20),
            isbns=[i for i in (isbn_ok(x) for x in _list(d.get("isbn"), 20)) if i],
            landing_url=f"https://openlibrary.org{key}", eligibility=state, reason=reason, availability=avail,
            raw={"ebook_access": access, "ia": ia_ids}))
    return out


# ---- Google Books -------------------------------------------------------------------------------

def gb_query(q: Query) -> str:
    parts = []
    for prefix, v in (("intitle", q.title), ("inauthor", q.author), ("subject", q.subject), ("inpublisher", q.publisher)):
        w = _words(v or "")
        if w:
            parts.append(f'{prefix}:"{w}"' if " " in w else f"{prefix}:{w}")
    if q.isbn:
        parts.append("isbn:" + re.sub(r"[^0-9Xx]", "", q.isbn))
    if q.text:
        parts.append(_words(q.text))
    return " ".join(parts)


async def search_google_books(q: Query, get: Get, *, api_key: str | None = None, **_: Any) -> list[Book]:
    query = gb_query(q)
    if not query:
        return []
    params: dict[str, Any] = {"q": query, "maxResults": min(q.limit, 40), "printType": "books"}
    if q.language:
        params["langRestrict"] = q.language
    # The key travels in a header, never in the URL (URLs end up in logs and caches).
    r = await get(GB_SEARCH, params=params, **({"headers": {"X-Goog-Api-Key": api_key}} if api_key else {}))
    r.raise_for_status()
    out: list[Book] = []
    for item in (r.json() or {}).get("items") or []:
        vid, info = _clip(item.get("id"), 300), item.get("volumeInfo") or {}
        access, sale = item.get("accessInfo") or {}, item.get("saleInfo") or {}
        title = _clip(info.get("title"), 600)
        if not vid or not title:
            continue
        public_domain = access.get("publicDomain") is True
        pdf, epub = access.get("pdf") or {}, access.get("epub") or {}
        link, fmt = None, None
        if public_domain:
            for f, d in (("pdf", pdf), ("epub", epub)):
                url = rights.safe_download_url(d.get("downloadLink"), "google_books") if d.get("isAvailable") else None
                if url:
                    link, fmt = url, f
                    break
        if public_domain and link:
            state, reason = rights.ELIGIBLE, "Google Books marks this volume public domain and offers its file"
            lic = "Public domain (as determined by Google Books, US)"
        elif public_domain:
            state, reason, lic = rights.NOT_AVAILABLE, "Public domain, but Google offers no downloadable file", None
        elif sale.get("saleability") in ("FOR_SALE", "FOR_SALE_AND_RENTAL", "FOR_RENTAL") or pdf.get("isAvailable") \
                or epub.get("isAvailable"):
            state, reason, lic = rights.RESTRICTED, "A sold or rented e-book; it is never downloaded", None
        else:
            state, reason, lic = rights.NOT_AVAILABLE, \
                f"Preview only ({access.get('viewability') or 'no view'}); a preview is not a licence", None
        out.append(Book(
            provider="google_books", external_id=vid, title=title, authors=_list(info.get("authors")),
            publisher=_clip(info.get("publisher"), 300), year=_clip(info.get("publishedDate"), 40),
            language=_clip(info.get("language"), 40), subjects=_list(info.get("categories"), 20),
            isbns=[i for i in (isbn_ok(str(x.get("identifier") or "")) for x in info.get("industryIdentifiers") or []
                               if isinstance(x, dict)) if i],
            description=_plain(info.get("description")),
            landing_url=f"https://books.google.com/books?id={quote(vid, safe='')}",
            download_url=link, file_format=fmt, license_name=lic,
            rights_evidence=f"accessInfo.publicDomain={public_domain}; viewability={access.get('viewability')}",
            availability=str(access.get("viewability") or "unknown").lower(), eligibility=state, reason=reason,
            raw={"publicDomain": public_domain, "viewability": access.get("viewability"),
                 "saleability": sale.get("saleability")}))
    return out


# ---- DOAB (Directory of Open Access Books; files are hosted by OAPEN) ---------------------------

def doab_records(payload: Any) -> list[dict]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for path in (("items",), ("results",), ("_embedded", "searchResult", "_embedded", "objects")):
            cur: Any = payload
            for k in path:
                cur = cur.get(k) if isinstance(cur, dict) else None
            if isinstance(cur, list):
                return [x.get("_embedded", {}).get("indexableObject", x) if isinstance(x, dict) else x
                        for x in cur if isinstance(x, dict)]
    return []


def doab_metadata(item: dict) -> dict[str, list[str]]:
    raw = item.get("metadata") or []
    out: dict[str, list[str]] = {}
    if isinstance(raw, dict):  # DSpace 7 style {"dc.title": [{"value": ...}]}
        for k, vals in raw.items():
            for v in vals if isinstance(vals, list) else [vals]:
                s = _first(v.get("value") if isinstance(v, dict) else v)
                if s:
                    out.setdefault(str(k).casefold(), []).append(s)
    elif isinstance(raw, list):  # DSpace 6 style [{"key": "dc.title", "value": ...}]
        for e in raw:
            if isinstance(e, dict):
                k, s = str(e.get("key") or "").casefold(), _first(e.get("value"))
                if k and s:
                    out.setdefault(k, []).append(s)
    return out


async def search_doab(q: Query, get: Get, *, allow_nc: bool = False, formats: set[str] | None = None,
                      **_: Any) -> list[Book]:
    terms = [_words(x) for x in (q.text, q.title, q.author, q.subject, q.publisher) if x]
    if q.isbn:
        terms.append(re.sub(r"[^0-9Xx]", "", q.isbn))
    terms = [t for t in terms if t]
    if not terms:
        return []
    r = await get(DOAB_SEARCH, params={"query": " ".join(terms), "expand": "metadata,bitstreams",
                                       "limit": q.limit}, headers={"Accept": "application/json"})
    r.raise_for_status()
    out: list[Book] = []
    for item in doab_records(r.json())[: q.limit]:
        md = doab_metadata(item)
        uid = _clip(item.get("uuid") or item.get("id"), 300)
        title = _clip(item.get("name") or (md.get("dc.title") or [None])[0], 600)
        if not uid or not title:
            continue
        rights_vals = [v for k, vs in md.items() if "rights" in k or "licen" in k for v in vs]
        decision = rights.evaluate(rights_vals, allow_nc=allow_nc)
        link, fmt = None, None
        candidates = [(v, v.rsplit(".", 1)[-1].lower()) for v in md.get("oapen.identifier.downloadurl", [])]
        for b in item.get("bitstreams") or []:
            if isinstance(b, dict) and str(b.get("bundleName") or "ORIGINAL").upper() == "ORIGINAL":
                name, rl = str(b.get("name") or ""), _first(b.get("retrieveLink"))
                if rl:
                    full = rl if rl.startswith("https://") else "https://directory.doabooks.org/rest" + rl \
                        if rl.startswith("/") else rl
                    candidates.append((full, name.rsplit(".", 1)[-1].lower()))
        for url, ext in candidates:
            safe = rights.safe_download_url(url, "doab")
            if safe and ext in ("pdf", "epub") and (not formats or ext in formats):
                link, fmt = safe, ext
                break
        handle = _clip(item.get("handle"), 200)
        if decision.state == rights.ELIGIBLE and link:
            state, reason = rights.ELIGIBLE, decision.reason
        elif decision.state == rights.ELIGIBLE:
            state, reason = rights.NOT_AVAILABLE, "Licensed, but no direct PDF or EPUB file is listed"
        else:
            state, reason = decision.state, decision.reason
        out.append(Book(
            provider="doab", external_id=uid, title=title,
            authors=(md.get("dc.contributor.author") or md.get("dc.contributor.editor") or [])[:30],
            publisher=_clip((md.get("publisher.name") or md.get("oapen.imprint") or md.get("dc.publisher") or [None])[0], 300),
            year=_clip((md.get("dc.date.issued") or [None])[0], 40),
            language=_clip((md.get("dc.language") or md.get("dc.language.iso") or [None])[0], 40),
            subjects=(md.get("dc.subject.other") or [])[:20],
            isbns=[i for i in (isbn_ok(x) for x in md.get("oapen.relation.isbn", []) + md.get("dc.identifier.isbn", []))
                   if i],
            description=_plain((md.get("dc.description.abstract") or [None])[0]),
            landing_url=(f"https://directory.doabooks.org/handle/{quote(handle, safe='/')}" if handle
                         else "https://directory.doabooks.org/"),
            download_url=link if state == rights.ELIGIBLE else None, file_format=fmt if state == rights.ELIGIBLE else None,
            license_name=decision.licence_name, license_url=decision.licence_url,
            rights_evidence=" | ".join(rights_vals)[:1000] or None, availability="open access directory",
            eligibility=state, reason=reason, raw={"handle": handle}))
    return out


SEARCHERS: dict[str, Callable[..., Awaitable[list[Book]]]] = {
    "internet_archive": search_internet_archive,
    "open_library": search_open_library,
    "google_books": search_google_books,
    "doab": search_doab,
}

# Catalogues offered as links only (no adapter here). The browser opens them; nothing is fetched.
OTHER_CATALOGUES = [
    {"name": "Project Gutenberg", "url": "https://www.gutenberg.org/ebooks/search/?query={q}",
     "note": "Public domain in the USA; check your own country's law"},
    {"name": "Standard Ebooks", "url": "https://standardebooks.org/ebooks?query={q}", "note": "Public domain, carefully edited"},
    {"name": "OAPEN Library", "url": "https://library.oapen.org/discover?query={q}", "note": "Open access academic books"},
    {"name": "Wikisource", "url": "https://wikisource.org/w/index.php?search={q}", "note": "Transcribed public-domain texts"},
    {"name": "HathiTrust", "url": "https://catalog.hathitrust.org/Search/Home?lookfor={q}", "note": "Full view only where rights allow"},
    {"name": "Digital Library of India (on Internet Archive)",
     "url": "https://archive.org/search?query={q}+collection%3Adigitallibraryindia", "note": "Check each book's date"},
    {"name": "OpenStax", "url": "https://openstax.org/subjects", "note": "Open textbooks (CC BY or CC BY-NC-SA)"},
    {"name": "National Academies Press", "url": "https://nap.nationalacademies.org/search/?term={q}", "note": "Free PDFs to read"},
    {"name": "MIT Press Open Access", "url": "https://direct.mit.edu/books/search-results?q={q}&f_OpenAccessFilter=true",
     "note": "Open access titles"},
    {"name": "Open Textbook Library", "url": "https://open.umn.edu/opentextbooks", "note": "Openly licensed textbooks"},
    {"name": "Library of Congress", "url": "https://www.loc.gov/books/?q={q}", "note": "Check the rights statement on each item"},
    {"name": "Europeana", "url": "https://www.europeana.eu/en/search?query={q}", "note": "European libraries; rights vary per item"},
    {"name": "Biodiversity Heritage Library", "url": "https://www.biodiversitylibrary.org/search?searchTerm={q}",
     "note": "Natural history books"},
    {"name": "IntechOpen", "url": "https://www.intechopen.com/books", "note": "Open access science books"},
    {"name": "WorldCat", "url": "https://search.worldcat.org/search?q={q}", "note": "Find a library copy; no downloads"},
]
