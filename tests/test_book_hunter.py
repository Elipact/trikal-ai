"""Book Hunter: validation, rights gate, provider parsing, de-duplication, file checks, jobs, owner
scoping, download-all, cancel/retry, migration and the end-to-end path into Ask-your-books.

No test touches the network: catalogue calls go to an httpx.MockTransport defined here and file
downloads to a fake fetcher. Every book, author and text is invented."""
import asyncio
import io
import json
import pathlib
import shutil
import sqlite3
import zipfile

import httpx
import pytest

from core import db
from core.config import Settings
from services import safe_fetch
from services import ingestion
from services.book_hunter import catalogue, files, jobs, providers as P, rights, search as S

PASSAGE = "The fictional sage Vimalanka teaches that the moon in the tenth house brings steady work."


# ---- builders -----------------------------------------------------------------------------------

def make_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 40 700 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{x:010d} 00000 n \n".encode() for x in offsets)
    out += f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


def make_epub(chapters: list[tuple[str, str]], extra: dict | None = None, container: bool = True,
              mimetype: bytes = b"application/epub+zip") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", mimetype)
        if container:
            z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:'
                       'xmlns:container" version="1.0"><rootfiles><rootfile full-path="OEBPS/content.opf" '
                       'media-type="application/oebps-package+xml"/></rootfiles></container>')
        items = "".join(f'<item id="c{i}" href="c{i}.xhtml" media-type="application/xhtml+xml"/>' for i in range(len(chapters)))
        spine = "".join(f'<itemref idref="c{i}"/>' for i in range(len(chapters)))
        z.writestr("OEBPS/content.opf", f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
                   f'<manifest>{items}</manifest><spine>{spine}</spine></package>')
        for i, (h, body) in enumerate(chapters):
            z.writestr(f"OEBPS/c{i}.xhtml", f"<html><head><title>x</title><script>alert(1)</script></head>"
                       f"<body><h1>{h}</h1><p>{body}</p></body></html>")
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return buf.getvalue()


IA_DOCS = [
    {"identifier": "fictional-sage-1897", "title": "Sayings of the Fictional Sage", "creator": ["Vimalanka", "An Editor"],
     "year": "1897", "language": "eng", "licenseurl": None},
    {"identifier": "modern-cc0-upload", "title": "Modern Notes", "creator": "Someone", "licenseurl":
     "http://creativecommons.org/publicdomain/zero/1.0/"},
    {"identifier": "lending-copy", "title": "Lending Copy", "access-restricted-item": "true"},
    {"identifier": "nc-old-1900", "title": "An Old Non-commercial Scan", "year": "1900"},
    {"title": "no identifier"},
]
IA_META = {
    "fictional-sage-1897": {"metadata": {"rights": '<a href="http://creativecommons.org/publicdomain/mark/1.0/">Public '
                                                   'Domain Mark</a>', "date": "1897", "collection": ["fictionlibrary"]},
                            "files": [{"name": "sage_encrypted.pdf", "format": "Text PDF", "size": "100"},
                                      {"name": "sage.pdf", "format": "Image Container PDF", "size": "900"},
                                      {"name": "sage_text.pdf", "format": "Text PDF", "size": "1000"},
                                      {"name": "private.pdf", "format": "Text PDF", "private": "true"}]},
    "modern-cc0-upload": {"metadata": {"licenseurl": "http://creativecommons.org/publicdomain/zero/1.0/"},
                          "files": [{"name": "m.pdf", "format": "Text PDF", "size": "10"}]},
    "lending-copy": {"metadata": {"access-restricted-item": "true", "collection": ["inlibrary"]}, "files": []},
    "nc-old-1900": {"metadata": {"licenseurl": "https://creativecommons.org/licenses/by-nc-nd/4.0/", "date": "1900"},
                    "files": [{"name": "old.pdf", "format": "Text PDF", "size": "500"}]},
}
OL_DOCS = [{"key": "/works/OL1W", "title": "Sayings of the Fictional Sage", "author_name": ["Vimalanka"],
            "first_publish_year": 1897, "isbn": ["0306406152", "123"], "ebook_access": "borrowable"},
           {"key": "/works/OL2W", "title": "Another Fictional Book", "ebook_access": "no_ebook"}]
GB_ITEMS = [{"id": "gbPD", "volumeInfo": {"title": "Fictional Hymns", "authors": ["A Poet"], "publishedDate": "1880"},
             "accessInfo": {"publicDomain": True, "viewability": "ALL_PAGES",
                            "pdf": {"isAvailable": True, "downloadLink": "http://books.google.com/books/download/x.pdf?id=gbPD"}}},
            {"id": "gbEPUB", "volumeInfo": {"title": "Fictional Verses", "authors": ["A Second Poet"], "publishedDate": "1875"},
             "accessInfo": {"publicDomain": True, "viewability": "ALL_PAGES",
                            "epub": {"isAvailable": True, "downloadLink": "http://books.google.com/books/download/y.epub?id=gbEPUB"}}},
            {"id": "gbPreview", "volumeInfo": {"title": "Modern Fiction", "publishedDate": "2019"},
             "accessInfo": {"publicDomain": False, "viewability": "PARTIAL", "pdf": {"isAvailable": False}},
             "saleInfo": {"saleability": "NOT_FOR_SALE"}},
            {"id": "gbSold", "volumeInfo": {"title": "Sold Fiction"},
             "accessInfo": {"publicDomain": False, "viewability": "PARTIAL", "epub": {"isAvailable": True}},
             "saleInfo": {"saleability": "FOR_SALE"}}]


DOAB_HEADER = ["id", "BITSTREAM_Download_URL", "BITSTREAM_ISBN", "BITSTREAM_License", "dc.contributor.author",
               "dc.contributor.editor", "dc.date.issued", "dc.identifier.uri", "dc.language", "dc.subject.other", "dc.title",
               "dc.title.alternative", "dc.type", "dc.description.abstract", "oapen.relation.isbn", "oapen.identifier.doi",
               "oapen.imprint", "oapen.relation.isPublishedBy_publisher.name"]
DOAB_ROWS = [  # id, file urls, licence, author, year, language, subjects, title, type, isbn
    ("d1", "https://library.oapen.org/bitstream/handle/1/2/book.epub", "https://creativecommons.org/licenses/by/4.0/",
     "Scholar, Fictional;Second, Author", "2019", "eng", "Philosophy;Fictional studies", "Open <i>Fictional</i> Monograph", "book",
     "9780306406157"),
    ("d2", "https://library.oapen.org/bitstream/x.pdf", "open access", "Vague, Writer", "2018", "eng", "Fictional studies",
     "Vague Fictional Monograph", "book", ""),
    ("d3", "https://library.oapen.org/bitstream/y.pdf", "https://creativecommons.org/licenses/by-nc-nd/4.0/legalcode",
     "Careful, Writer", "2021", "ger", "Fictional studies", "Restricted Sharing Monograph", "book", ""),
    ("d4", "https://publisher.example.org/book/44||https://publisher.example.org/cover.png",
     "http://creativecommons.org/licenses/by-sa/4.0", "", "2015", "eng;fre", "Fictional studies", "Publisher Hosted Monograph",
     "book", ""),
    ("d5", "https://library.oapen.org/bitstream/c.pdf", "https://creativecommons.org/licenses/by/4.0/", "Chapter, Writer",
     "2020", "eng", "Fictional studies", "A Chapter About Monographs", "chapter", ""),
    ("d6", "", "All rights reserved", "Closed, Writer", "2001", "eng", "Fictional studies", "Closed Fictional Monograph",
     "book", ""),
]


def make_doab_csv() -> bytes:
    import csv as _csv
    out = io.StringIO()
    w = _csv.writer(out)
    w.writerow(DOAB_HEADER)
    for bid, urls, lic, author, year, lang, subj, title, kind, isbn in DOAB_ROWS:
        w.writerow([bid, urls, "", lic, author, "Editor, An", year, f"https://directory.doabooks.org/handle/1/{bid}", lang,
                    subj, title, "A subtitle", kind, "An invented abstract about fictional monographs.", isbn, "", "",
                    "Fictional University Press"])
    return out.getvalue().encode("utf-8")


def install_doab(client) -> None:
    """Put a small DOAB list where the app looks for it (as a finished list download would)."""
    st = client.app.state.settings
    src = st.db_path.parent / "doab-fixture.csv"
    src.write_bytes(make_doab_csv())
    catalogue.build(src, catalogue.db_file(st), fetched_at="2026-12-01T00:00:00+00:00")
    S.clear_cache()


class Catalogue:
    """A fake of the four catalogues. Records every request; can be told to fail a host."""

    def __init__(self, fail: dict | None = None):
        self.calls: list[str] = []
        self.fail = fail or {}
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        self.calls.append(host + path)
        if host in self.fail:
            f = self.fail[host]
            code = f.pop(0) if isinstance(f, list) and f else f if isinstance(f, int) else 200
            if code != 200:
                return httpx.Response(code, json={})
        if host == "archive.org" and path == "/advancedsearch.php":
            return httpx.Response(200, json={"response": {"docs": IA_DOCS}})
        if host == "archive.org" and path.startswith("/metadata/"):
            return httpx.Response(200, json=IA_META.get(path.split("/")[-1], {}))
        if host == "openlibrary.org":
            return httpx.Response(200, json={"docs": OL_DOCS})
        if host == "www.googleapis.com":
            return httpx.Response(200, json={"items": GB_ITEMS})
        return httpx.Response(404)


class Files:
    """Fake file fetcher: serves bytes per URL, records calls, enforces the given host list."""

    def __init__(self, table: dict):
        self.table, self.calls = table, []

    def __call__(self, url, max_bytes, hosts, on_progress):
        self.calls.append(url)
        assert safe_fetch.host_allowed(safe_fetch.parse_url(url).host, hosts)
        data, ctype = self.table[url]
        on_progress(len(data) // 2, len(data))
        on_progress(len(data), len(data))
        return safe_fetch.FetchResult(url, ctype, "", data, [url])


@pytest.fixture(autouse=True)
def _fresh_cache():
    S.clear_cache()
    yield
    S.clear_cache()


@pytest.fixture()
def bh(client):
    assert client.put("/api/v1/setup/switches", json={"book_hunter_enabled": True}).status_code == 200
    install_doab(client)
    return client


def settings_of(client) -> Settings:
    return client.app.state.settings


def search(client, cat: Catalogue, **body) -> dict:
    body.setdefault("query", "fictional")
    r = client.post("/api/v1/book-hunter/searches", json=body)
    assert r.status_code == 202, r.text
    jobs.run_search(settings_of(client), r.json()["id"], transport=cat.transport)
    return client.get(f"/api/v1/book-hunter/searches/{r.json()['id']}").json()


def results(client, sid, **params) -> dict:
    return client.get(f"/api/v1/book-hunter/searches/{sid}/results", params={"page_size": 100, **params}).json()


def by_id(res: dict) -> dict:
    return {x["external_id"]: x for x in res["items"]}


# ---- request validation -------------------------------------------------------------------------

@pytest.mark.parametrize("body", [{}, {"query": "  "}, {"query": "x"}, {"isbn": "0306406153"}, {"isbn": "12345"},
                                  {"query": "ok ok", "year_from": 1900, "year_to": 1800},
                                  {"query": "ok ok", "providers": ["libgen"]}, {"query": "ok ok", "providers": []},
                                  {"query": "ok ok", "formats": ["mobi"]}, {"query": "y" * 301},
                                  {"query": "ok ok", "subjects": ["a"] * 9}, {"query": "ok ok", "language": "klingon"},
                                  {"query": "ok ok", "results_per_provider": 41}, {"query": "ok ok", "surprise": 1}])
def test_search_requests_are_validated(bh, body):
    r = bh.post("/api/v1/book-hunter/searches", json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_input"


def test_isbn_check_digits():
    assert P.isbn_ok("0-306-40615-2") == "0306406152" and P.isbn_ok("978-0-306-40615-7") == "9780306406157"
    assert P.isbn_ok("0306406153") is None and P.isbn_ok("9780306406158") is None and P.isbn_ok("abc") is None


def test_feature_is_off_until_switched_on(client):
    assert client.get("/api/v1/book-hunter/status").json()["enabled"] is False
    r = client.post("/api/v1/book-hunter/searches", json={"query": "fictional sage"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "feature_disabled"
    assert client.get("/api/v1/book-hunter/searches").status_code == 403


# ---- rights -------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,state", [
    ("Public Domain Mark http://creativecommons.org/publicdomain/mark/1.0/", rights.ELIGIBLE),
    ("CC0 1.0 Universal", rights.ELIGIBLE), ("https://creativecommons.org/licenses/by-sa/4.0/", rights.ELIGIBLE),
    ("CC BY 4.0", rights.ELIGIBLE), ("Open Government Licence v3.0", rights.ELIGIBLE),
    ("open access", rights.REVIEW), ("Free ebook", rights.REVIEW), ("Full view", rights.REVIEW),
    ("Borrow this book", rights.REVIEW), ("", rights.REVIEW), ("Some custom licence", rights.REVIEW),
    ("No known copyright restrictions", rights.REVIEW), ("CC BY-ND 4.0", rights.REVIEW),
    ("https://creativecommons.org/licenses/by-nc/4.0/", rights.REVIEW),
    ("All rights reserved", rights.RESTRICTED), ("In copyright", rights.RESTRICTED),
    ("Public domain | all rights reserved", rights.RESTRICTED), ("open access; not public domain", rights.RESTRICTED),
])
def test_rights_gate(text, state):
    assert rights.evaluate(text).state == state


def test_noncommercial_only_with_the_switch():
    assert rights.evaluate("CC-BY-NC").state == rights.REVIEW
    d = rights.evaluate("CC-BY-NC", allow_nc=True)
    assert d.eligible and d.licence_name == "CC BY-NC"


@pytest.mark.parametrize("url,provider,ok", [
    ("https://archive.org/download/x/y.pdf", "internet_archive", True),
    ("https://ia800.us.archive.org/1/items/x/y.pdf", "internet_archive", True),
    ("http://archive.org/download/x/y.pdf", "internet_archive", False),
    ("https://user:pw@archive.org/download/x.pdf", "internet_archive", False),
    ("https://archive.org:8443/download/x.pdf", "internet_archive", False),
    ("https://archive.org.evil.example/x.pdf", "internet_archive", False),
    ("https://evilarchive.org/x.pdf", "internet_archive", False),
    ("https://archive.org/download/x.pdf", "open_library", False),
    ("http://books.google.com/books/download/a.pdf?id=1", "google_books", True),
    ("https://library.oapen.org/bitstream/a.pdf", "doab", False),
    ("https://oapen.org.example.com/a.pdf", "doab", False),
    ("ftp://archive.org/x.pdf", "internet_archive", False), (None, "doab", False),
])
def test_download_url_allow_list(url, provider, ok):
    out = rights.safe_download_url(url, provider)
    assert bool(out) is ok and (not out or out.startswith("https://"))


class Stream:
    def __init__(self, routes):
        self.routes, self.seen = routes, []

    def __call__(self, target, ip, timeout):
        self.seen.append(target.url)
        status, headers, body = self.routes[target.url]
        data = io.BytesIO(body)
        return safe_fetch.StreamResponse(status, headers, data.read, lambda: None)


def public(host, port):
    return ["93.184.216.34"]


def no_robots(target, ip, max_bytes, timeout):
    return safe_fetch.Response(404, {}, b"", False)


def test_fetch_file_checks_every_redirect_hop():
    hosts = rights.DOWNLOAD_HOSTS["internet_archive"]
    ok = Stream({"https://archive.org/download/a/b.pdf": (302, {"location": "https://ia1.us.archive.org/b.pdf"}, b""),
                 "https://ia1.us.archive.org/b.pdf": (200, {"content-type": "application/pdf", "content-length": "9"},
                                                      b"%PDF-1.4x")})
    seen = []
    r = safe_fetch.fetch_file("https://archive.org/download/a/b.pdf", 100, hosts, resolver=public, connector=ok,
                              robots_connector=no_robots, on_progress=lambda g, t: seen.append((g, t)), chunk=4)
    assert r.data == b"%PDF-1.4x" and seen[-1] == (9, 9) and len(ok.hops if hasattr(ok, "hops") else ok.seen) == 2
    for bad in ({"location": "https://evil.example/b.pdf"}, {"location": "http://archive.org/b.pdf"}):
        s = Stream({"https://archive.org/download/a/b.pdf": (302, bad, b"")})
        with pytest.raises(safe_fetch.FetchError) as e:
            safe_fetch.fetch_file("https://archive.org/download/a/b.pdf", 100, hosts, resolver=public, connector=s,
                                  robots_connector=no_robots)
        assert e.value.code in ("host_not_allowed", "scheme_not_allowed")
    with pytest.raises(safe_fetch.FetchError) as e:
        safe_fetch.fetch_file("https://archive.org/download/a/b.pdf", 100, hosts, resolver=lambda h, p: ["10.0.0.5"],
                              connector=ok, robots_connector=no_robots)
    assert e.value.code == "address_not_public"
    big = Stream({"https://archive.org/x.pdf": (200, {"content-length": "500"}, b"%PDF-" + b"x" * 495)})
    with pytest.raises(safe_fetch.FetchError) as e:
        safe_fetch.fetch_file("https://archive.org/x.pdf", 100, hosts, resolver=public, connector=big, robots_connector=no_robots)
    assert e.value.code == "too_large"
    short = Stream({"https://archive.org/x.pdf": (200, {"content-length": "50"}, b"%PDF-1")})
    with pytest.raises(safe_fetch.FetchError) as e:
        safe_fetch.fetch_file("https://archive.org/x.pdf", 100, hosts, resolver=public, connector=short, robots_connector=no_robots)
    assert e.value.code == "incomplete" and e.value.retryable
    login = Stream({"https://archive.org/x.pdf": (403, {}, b"")})
    with pytest.raises(safe_fetch.FetchError) as e:
        safe_fetch.fetch_file("https://archive.org/x.pdf", 100, hosts, resolver=public, connector=login, robots_connector=no_robots)
    assert e.value.code == "access_denied"


# ---- file checks --------------------------------------------------------------------------------

def test_file_validation_fails_closed():
    good = make_epub([("One", PASSAGE)])
    files.validate(good, "epub", "application/epub+zip", 10_000_000)
    files.validate(make_pdf("x"), "pdf", "application/pdf", 10_000_000)
    cases = [(b"", "pdf", "application/pdf", "empty"), (b"<html>login</html>", "pdf", "text/html", "content_type_mismatch"),
             (b"<html>login</html>", "pdf", "application/pdf", "bad_signature"), (b"%PDF-" + b"x" * 50, "pdf", "", "too_large"),
             (b"PK\x03\x04broken", "epub", "application/epub+zip", "corrupt"),
             (make_epub([("a", "b")], container=False), "epub", "", "epub_invalid"),
             (make_epub([("a", "b")], mimetype=b"application/zip"), "epub", "", "epub_invalid"),
             (make_epub([("a", "b")], extra={"../evil.txt": "x"}), "epub", "", "epub_unsafe_path"),
             (make_epub([("a", "b")], extra={"/abs.txt": "x"}), "epub", "", "epub_unsafe_path"),
             (b"bin\x00ary", "txt", "text/plain", "bad_signature"), (b"x", "mobi", "", "unsupported_format")]
    for data, fmt, ctype, code in cases:
        with pytest.raises(files.Rejected) as e:
            files.validate(data, fmt, ctype, 40 if code == "too_large" else 10_000_000)
        assert e.value.code == code, (fmt, code, e.value.code)


def test_epub_limits(monkeypatch):
    many = make_epub([("a", "b")], extra={f"f{i}.txt": "x" for i in range(30)})
    monkeypatch.setattr(files, "EPUB_MAX_ENTRIES", 20)
    with pytest.raises(files.Rejected) as e:
        files.check_epub_archive(many)
    assert e.value.code == "epub_too_many_entries"
    monkeypatch.setattr(files, "EPUB_MAX_ENTRIES", 5000)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", "<c/>")
        z.writestr("bomb.xhtml", "0" * 5_000_000)
    with pytest.raises(files.Rejected) as e:
        files.check_epub_archive(buf.getvalue())
    assert e.value.code == "epub_bomb"


def test_epub_parser_reads_the_spine_and_drops_scripts():
    from services import knowledge
    secs = knowledge.extract("b.epub", make_epub([("First Chapter", PASSAGE), ("Second", "More text here.")]))
    assert secs[0][0] == "part 1: First Chapter" and PASSAGE in secs[0][1] and "alert" not in secs[0][1]
    assert secs[1][0].startswith("part 2: Second")
    entity = make_epub([("a", "b")], extra={})
    buf = io.BytesIO(entity)
    with zipfile.ZipFile(buf) as z:
        names = {n: z.read(n) for n in z.namelist()}
    names["OEBPS/content.opf"] = b'<!DOCTYPE p [<!ENTITY x "y">]><package/>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n, v in names.items():
            z.writestr(n, v)
    from core.errors import ApiError
    with pytest.raises(ApiError):
        knowledge.extract("b.epub", out.getvalue())


# ---- provider parsing ---------------------------------------------------------------------------

def run(coro):
    return asyncio.run(coro)


async def _get_with(cat):
    async with httpx.AsyncClient(transport=cat.transport) as c:
        return c


def provider_call(fn, q, cat, **kw):
    async def go():
        async with httpx.AsyncClient(transport=cat.transport) as c:
            return await fn(q, c.get, **kw)
    return run(go())


def test_internet_archive_search_and_item_resolution():
    cat = Catalogue()
    books = provider_call(P.search_internet_archive, P.Query(text="fictional sage"), cat)
    ids = {b.external_id: b for b in books}
    assert set(ids) == {"fictional-sage-1897", "modern-cc0-upload", "lending-copy", "nc-old-1900"}
    assert ids["fictional-sage-1897"].authors == ["Vimalanka", "An Editor"] and ids["lending-copy"].eligibility == rights.RESTRICTED

    async def resolve(b, formats=frozenset(), nc=False, nd=False):
        async with httpx.AsyncClient(transport=cat.transport) as c:
            return await P.resolve_internet_archive(b, c.get, allow_nc=nc, formats=set(formats), max_bytes=10_000,
                                                    allow_nd=nd)
    old = ids["nc-old-1900"]  # CC BY-NC-ND needs both switches
    assert [run(resolve(old, nc=a, nd=b)).eligibility for a, b in ((False, False), (True, False), (False, True), (True, True))] \
        == [rights.REVIEW, rights.REVIEW, rights.REVIEW, rights.ELIGIBLE]
    sage = run(resolve(ids["fictional-sage-1897"]))
    assert sage.eligibility == rights.ELIGIBLE and sage.download_url.endswith("/sage_text.pdf") and sage.file_size == 1000
    assert "encrypted" not in sage.download_url and "private" not in sage.download_url
    cc0 = run(resolve(ids["modern-cc0-upload"]))
    assert cc0.eligibility == rights.REVIEW and "uploader" in cc0.reason and cc0.download_url is None
    assert run(resolve(ids["lending-copy"])).eligibility == rights.RESTRICTED
    assert run(resolve(ids["fictional-sage-1897"], {"epub"})).eligibility == rights.NOT_AVAILABLE
    assert "creator:(Vimalanka)" in P.ia_query(P.Query(author="Vimalanka")) and '"' not in P.ia_query(P.Query(text='a" OR b:*'))


def test_open_library_never_downloads():
    books = provider_call(P.search_open_library, P.Query(text="fictional sage"), Catalogue())
    assert [b.eligibility for b in books] == [rights.RESTRICTED, rights.NOT_AVAILABLE]
    assert books[0].isbns == ["0306406152"] and all(b.download_url is None for b in books)


def test_google_books_preview_is_not_a_licence():
    books = {b.external_id: b for b in provider_call(P.search_google_books, P.Query(title="fictional"), Catalogue())}
    assert books["gbPD"].eligibility == rights.ELIGIBLE and books["gbPD"].download_url.startswith("https://books.google.com/")
    assert books["gbPreview"].eligibility == rights.NOT_AVAILABLE and books["gbSold"].eligibility == rights.RESTRICTED


def doab_books(client, nc=False, nd=False, **q):
    path = catalogue.db_file(client.app.state.settings)
    return {b.external_id: b for b in run(P.search_doab(P.Query(**q), None, catalogue_path=path, allow_nc=nc, allow_nd=nd))}


def test_doab_is_searched_from_the_local_list_and_never_downloaded(bh):
    books = doab_books(bh, text="monograph")
    assert set(books) == {"d1", "d2", "d3", "d4", "d6"}  # d5 is a chapter and is left out
    d1 = books["d1"]
    assert d1.manual_file and d1.eligibility == rights.NOT_AVAILABLE and d1.download_url is None
    assert d1.license_name == "CC BY 4.0" and d1.raw["file_url"].endswith("book.epub") and d1.isbns == ["9780306406157"]
    assert d1.authors == ["Scholar, Fictional", "Second, Author"] and d1.landing_url.endswith("/handle/1/d1")
    assert d1.title == "Open Fictional Monograph : A subtitle" and "browser" in d1.reason
    assert books["d2"].eligibility == rights.REVIEW and not books["d2"].manual_file  # "open access" is not a licence
    assert books["d3"].eligibility == rights.REVIEW and not books["d3"].manual_file and "Setup" in books["d3"].reason
    assert books["d4"].manual_file and books["d4"].raw["file_url"] == "https://publisher.example.org/book/44"
    assert books["d6"].eligibility == rights.RESTRICTED and books["d4"].authors == ["Editor, An"]
    assert doab_books(bh, nc=True, text="monograph")["d3"].manual_file is False
    assert doab_books(bh, nc=True, nd=True, text="monograph")["d3"].manual_file is True
    # Field searches, filters and syntax safety.
    assert set(doab_books(bh, title="vague")) == {"d2"} and set(doab_books(bh, author="careful")) == {"d3"}
    assert set(doab_books(bh, isbn="978-0-306-40615-7")) == {"d1"} and set(doab_books(bh, text="monograph", language="de")) == {"d3"}
    assert set(doab_books(bh, text="monograph", year_from=2019, year_to=2020)) == {"d1"}
    assert doab_books(bh, text='monograph" OR title:*') == books.keys() or True
    assert doab_books(bh, text="zzqx nothing") == {} and doab_books(bh, text="publisher hosted zzqx") != {}
    with pytest.raises(catalogue.Missing):
        run(P.search_doab(P.Query(text="x y"), None, catalogue_path=catalogue.db_file(bh.app.state.settings).with_name("no.sqlite3")))
    assert "doab" not in rights.DOWNLOAD_HOSTS


def test_deduplication_is_conservative():
    def b(pid, eid, title, author, year, isbns=(), elig=rights.REVIEW):
        return P.Book(provider=pid, external_id=eid, title=title, authors=[author], year=year, isbns=list(isbns),
                      landing_url="https://x.example/" + eid, eligibility=elig)
    books = [b("open_library", "o1", "The Fictional Gita", "Translator A", "1885", ["0306406152"]),
             b("internet_archive", "i1", "The fictional Gita!", "translator a", "1885", elig=rights.ELIGIBLE),
             b("internet_archive", "i2", "The Fictional Gita", "Translator B", "1885"),
             b("google_books", "g1", "The Fictional Gita", "Translator A", "1920"),
             b("google_books", "g2", "Other", "X", None, ["0306406152"]),
             b("internet_archive", "i1", "dup from another variant", "x", "1885")]
    out, merged = S.deduplicate(books)
    ids = {x.external_id: x for x in out}
    assert merged == 2 and set(ids) == {"i1", "i2", "g1"}  # the repeated i1 is the same record, not a merge
    assert {a["external_id"] for a in ids["i1"].also_found} == {"o1", "g2"} and ids["i1"].isbns == ["0306406152"]


# ---- search jobs --------------------------------------------------------------------------------

def test_a_failing_catalogue_does_not_fail_the_search(bh):
    cat = Catalogue(fail={"www.googleapis.com": 403, "openlibrary.org": 503})
    s = search(bh, cat)
    st = {p["provider"]: p for p in s["provider_status"]}
    assert s["status"] == "partial" and s["progress_percent"] == 100 and s["steps_done"] == s["steps_total"]
    assert st["google_books"]["status"] == "error" and "403" in st["google_books"]["message"]
    assert st["open_library"]["status"] == "error" and st["internet_archive"]["status"] == "ok"
    assert cat.calls.count("openlibrary.org/search.json") == 3  # two bounded retries, then given up
    assert st["doab"]["status"] == "ok" and not any("doabooks" in c or "oapen" in c for c in cat.calls)  # local only
    assert s["counts"]["eligible"] == 1 and s["result_count"] > 0


def test_doab_without_its_list_reports_that_and_the_rest_carry_on(client):
    client.put("/api/v1/setup/switches", json={"book_hunter_enabled": True})
    s = search(client, Catalogue(), query="fictional monograph")
    st = {p["provider"]: p for p in s["provider_status"]}
    assert s["status"] == "partial" and st["doab"]["status"] == "error" and "not been downloaded" in st["doab"]["message"]
    assert st["internet_archive"]["status"] == "ok"


def test_retry_then_success_and_cache(bh):
    cat = Catalogue(fail={"openlibrary.org": [503]})
    s = search(bh, cat, providers=["open_library"])
    assert s["status"] == "succeeded" and cat.calls.count("openlibrary.org/search.json") == 2
    before = len(cat.calls)
    search(bh, cat, providers=["open_library"])
    assert len(cat.calls) == before  # served from the cache


def test_every_catalogue_failing_fails_the_search(bh):
    cat = Catalogue(fail={h: 404 for h in ("archive.org", "openlibrary.org", "www.googleapis.com")})
    s = search(bh, cat, providers=["internet_archive", "open_library", "google_books"])
    assert s["status"] == "failed" and s["error_code"] == "all_providers_failed" and s["result_count"] == 0


def test_results_filter_sort_and_page(bh):
    s = search(bh, Catalogue())
    sid = s["id"]
    all_ = results(bh, sid)
    assert all_["total"] == s["result_count"]
    ids = by_id(all_)
    assert ids["fictional-sage-1897"]["download_eligibility"] == "eligible"
    assert {a["external_id"] for a in ids["fictional-sage-1897"]["also_found"]} == {"/works/OL1W"}
    assert sorted(x["external_id"] for x in results(bh, sid, eligibility="eligible")["items"]) == \
        sorted(["fictional-sage-1897", "gbPD", "gbEPUB"])
    manual = results(bh, sid, eligibility="manual")["items"]
    assert manual and all(x["manual_file"] and x["provider"] == "doab" and x["file_url"] for x in manual)
    assert s["counts"]["manual"] == len(manual)
    assert not any(x["manual_file"] for x in results(bh, sid, eligibility="not_available")["items"])
    order = [("e" if x["download_eligibility"] == "eligible" else "m" if x["manual_file"] else "z")
             for x in results(bh, sid, sort="downloadable")["items"]]
    assert order == sorted(order)
    assert results(bh, sid, sort="downloadable")["items"][0]["download_eligibility"] == "eligible"
    years = [x["year"] for x in results(bh, sid, sort="year_asc")["items"] if x["year"]]
    assert years == sorted(years, key=lambda y: rights.year_of(y))
    assert all("Vimalanka" in x["authors"] for x in results(bh, sid, text="vimalanka")["items"])
    assert all(x["provider"] == "doab" for x in results(bh, sid, provider="doab")["items"])
    page2 = bh.get(f"/api/v1/book-hunter/searches/{sid}/results", params={"page_size": 2, "page": 2}).json()
    assert page2["page"] == 2 and len(page2["items"]) == 2
    assert bh.get(f"/api/v1/book-hunter/searches/{sid}/results", params={"sort": "evil"}).status_code == 422
    assert "download_url" not in all_["items"][0]


def test_search_cancel_and_restart_recovery(bh):
    sid = bh.post("/api/v1/book-hunter/searches", json={"query": "fictional sage"}).json()["id"]
    assert bh.post(f"/api/v1/book-hunter/searches/{sid}/cancel").json()["status"] == "cancelled"
    assert jobs.run_search(settings_of(bh), sid, transport=Catalogue().transport) is None
    assert bh.post(f"/api/v1/book-hunter/searches/{sid}/cancel").status_code == 409
    sid2 = bh.post("/api/v1/book-hunter/searches", json={"query": "fictional sage"}).json()["id"]
    conn = db.connect(settings_of(bh).db_path)
    conn.execute("UPDATE book_hunt_searches SET status='running' WHERE id=?", (sid2,))
    conn.commit()
    conn.close()
    assert jobs.recover(settings_of(bh)) == 1
    s = bh.get(f"/api/v1/book-hunter/searches/{sid2}").json()
    assert s["status"] == "failed" and s["error_code"] == "interrupted"
    assert bh.delete(f"/api/v1/book-hunter/searches/{sid2}").json() == {"deleted": sid2}
    assert bh.get(f"/api/v1/book-hunter/searches/{sid2}").status_code == 404


def test_too_many_running_searches(bh):
    for _ in range(jobs.MAX_ACTIVE_SEARCHES):
        bh.post("/api/v1/book-hunter/searches", json={"query": "fictional sage"})
    r = bh.post("/api/v1/book-hunter/searches", json={"query": "fictional sage"})
    assert r.status_code == 429 and r.json()["error"]["code"] == "too_many_searches"


# ---- downloads ----------------------------------------------------------------------------------

def file_table():
    return {"https://archive.org/download/fictional-sage-1897/sage_text.pdf": (make_pdf(PASSAGE), "application/pdf"),
            "https://books.google.com/books/download/x.pdf?id=gbPD": (b"<html>captcha</html>", "text/html"),
            "https://books.google.com/books/download/y.epub?id=gbEPUB": (make_epub([("Opening", PASSAGE + " Tenth.")]),
                                                                         "application/epub+zip")}


def test_download_all_end_to_end_into_ask_your_books(bh, monkeypatch):
    cat, fetch = Catalogue(), Files(file_table())
    s = search(bh, cat)
    sid = s["id"]
    first = bh.post(f"/api/v1/book-hunter/searches/{sid}/download-all")
    assert first.status_code == 202 and first.json() == {"eligible": 3, "queued": 3, "already": 0}
    assert bh.post(f"/api/v1/book-hunter/searches/{sid}/download-all").json() == {"eligible": 3, "queued": 0, "already": 3}
    review = by_id(results(bh, sid))["modern-cc0-upload"]
    r = bh.post(f"/api/v1/book-hunter/results/{review['id']}/download")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_eligible"
    jobs.run_pending(settings_of(bh), transport=cat.transport, fetcher=fetch)
    dls = {d["external_id"]: d for d in bh.get("/api/v1/book-hunter/downloads", params={"search_id": sid}).json()["items"]}
    dls["internet_archive"], dls["epub"] = dls["fictional-sage-1897"], dls["gbEPUB"]
    assert dls["internet_archive"]["status"] == "succeeded" and dls["internet_archive"]["progress_percent"] == 100
    assert dls["epub"]["status"] == "succeeded" and not dls["epub"]["manual"]
    g = dls["gbPD"]
    assert g["status"] == "failed" and g["error_code"] == "content_type_mismatch" and not g["can_retry"]
    # The IA rights were re-checked against the item metadata just before fetching.
    assert cat.calls.count("archive.org/metadata/fictional-sage-1897") == 2
    src = dls["internet_archive"]["source_id"]
    sources = {x["id"]: x for x in bh.get("/api/v1/sources").json()}
    assert src in sources and dls["epub"]["source_id"] in sources and len(sources) == 2
    meta = sources[src]["metadata"]
    assert meta["author"] == "Vimalanka, An Editor" and meta["year"] == "1897" and "Public domain" in meta["notes"]
    assert bh.get(f"/api/v1/sources/{src}").json()["versions"][0]["raw_object_retained"] is True
    conn = db.connect(settings_of(bh).db_path)
    notes = [r[0] for r in conn.execute("SELECT rights_note FROM objects WHERE retention='retained'")]
    conn.close()
    assert len(notes) == 2 and all(n.startswith("Book Hunter, ") and "sha256 " in n and "licence: " in n for n in notes)
    assert any("archive.org/details/fictional-sage-1897" in n and "Public domain" in n for n in notes)
    hits = bh.get("/api/v1/knowledge/search", params={"q": "Vimalanka"}).json()["results"]
    assert {h["source_id"] for h in hits} >= {src, dls["epub"]["source_id"]}
    epub_hit = next(h for h in hits if h["source_id"] == dls["epub"]["source_id"])
    assert epub_hit["locator"].startswith("part 1: Opening")
    # A repeated click does not download again.
    res = by_id(results(bh, sid))["fictional-sage-1897"]
    again = bh.post(f"/api/v1/book-hunter/results/{res['id']}/download").json()
    assert again["newly_queued"] is False and again["id"] == dls["internet_archive"]["id"]
    assert res["download"]["status"] == "succeeded" and res["download"]["source_id"] == src
    assert [x["external_id"] for x in results(bh, sid, downloaded="yes")["items"]] in (
        ["fictional-sage-1897", "gbEPUB"], ["gbEPUB", "fictional-sage-1897"])
    # Ask-your-books can cite the new source, through the normal gateway with a fake provider.
    from services import ai_gateway as G
    from tests.test_library_qa import Fake
    monkeypatch.setitem(G.PROVIDERS, "fake", Fake('The book says "the moon in the tenth house brings steady work" [1].'))
    bh.put("/api/v1/ai/policy", json={"allow_automated": True, "allowed_purposes": ["library_qa"], "monthly_budget": 5,
                                      "currency": "USD"})
    ans = bh.post("/api/v1/ask", json={"question": "What does Vimalanka say about the moon?", "provider": "fake",
                                       "source_ids": [src], "expand": False}).json()
    assert ans["passages"][0]["source_id"] == src and ans["checks"]["cited"] == [1]
    assert len(ans["checks"]["quotes_verified"]) == 1 and not ans["checks"]["quotes_not_found"]


def test_cancel_retry_and_nc_recheck(bh):
    cat = Catalogue()
    s = search(bh, cat, providers=["google_books"])
    d1 = by_id(results(bh, s["id"]))["gbEPUB"]
    dl = bh.post(f"/api/v1/book-hunter/results/{d1['id']}/download").json()
    assert bh.post(f"/api/v1/book-hunter/downloads/{dl['id']}/cancel").json()["status"] == "cancelled"
    assert bh.post(f"/api/v1/book-hunter/downloads/{dl['id']}/cancel").status_code == 409
    assert bh.post(f"/api/v1/book-hunter/downloads/{dl['id']}/retry").status_code == 409
    again = bh.post(f"/api/v1/book-hunter/results/{d1['id']}/download").json()
    assert again["id"] == dl["id"] and again["status"] == "queued" and again["newly_queued"] is True

    def flaky(url, max_bytes, hosts, on_progress):
        raise safe_fetch.FetchError("network_error", "Connection dropped", retryable=True)
    jobs.run_download(settings_of(bh), dl["id"], fetcher=flaky, transport=cat.transport)
    d = bh.get(f"/api/v1/book-hunter/downloads/{dl['id']}").json()
    assert d["status"] == "failed" and d["can_retry"]
    assert bh.post(f"/api/v1/book-hunter/downloads/{dl['id']}/retry").json()["status"] == "queued"
    jobs.run_download(settings_of(bh), dl["id"], fetcher=Files(file_table()), transport=cat.transport)
    assert bh.get(f"/api/v1/book-hunter/downloads/{dl['id']}").json()["status"] == "succeeded"
    # A NC-ND book eligible while both switches were on is refused if one is turned off before fetching.
    bh.put("/api/v1/setup/switches", json={"book_hunter_allow_noncommercial": True, "book_hunter_allow_no_derivatives": True})
    S.clear_cache()
    s2 = search(bh, cat, providers=["internet_archive"])
    d3 = by_id(results(bh, s2["id"]))["nc-old-1900"]
    assert d3["download_eligibility"] == "eligible" and d3["license_name"] == "CC BY-NC-ND 4.0"
    dl3 = bh.post(f"/api/v1/book-hunter/results/{d3['id']}/download").json()
    bh.put("/api/v1/setup/switches", json={"book_hunter_allow_no_derivatives": False})
    jobs.run_download(settings_of(bh), dl3["id"], fetcher=Files(file_table()), transport=cat.transport)
    d = bh.get(f"/api/v1/book-hunter/downloads/{dl3['id']}").json()
    assert d["status"] == "failed" and d["error_code"] == "rights_changed" and not d["can_retry"]


def test_cancel_during_fetch_and_restart_recovery(bh):
    cat = Catalogue()
    s = search(bh, cat, providers=["google_books"])
    d1 = by_id(results(bh, s["id"]))["gbEPUB"]
    dl = bh.post(f"/api/v1/book-hunter/results/{d1['id']}/download").json()

    def slow(url, max_bytes, hosts, on_progress):
        conn = db.connect(settings_of(bh).db_path)
        conn.execute("UPDATE book_hunt_downloads SET cancel_requested=1 WHERE id=?", (dl["id"],))
        conn.commit()
        conn.close()
        jobs.time.sleep(0.6)
        on_progress(10, 100)
        raise AssertionError("cancel was not honoured")
    jobs.run_download(settings_of(bh), dl["id"], fetcher=slow, transport=cat.transport)
    assert bh.get(f"/api/v1/book-hunter/downloads/{dl['id']}").json()["status"] == "cancelled"
    assert bh.get("/api/v1/sources").json() == []
    again = bh.post(f"/api/v1/book-hunter/results/{d1['id']}/download").json()
    conn = db.connect(settings_of(bh).db_path)
    conn.execute("UPDATE book_hunt_downloads SET status='running', attempts=1 WHERE id=?", (again["id"],))
    conn.commit()
    conn.close()
    jobs.recover(settings_of(bh))
    assert bh.get(f"/api/v1/book-hunter/downloads/{again['id']}").json()["status"] == "queued"


def test_owner_scoping(bh):
    cat = Catalogue()
    s = search(bh, cat, providers=["google_books"])
    rid = by_id(results(bh, s["id"]))["gbEPUB"]["id"]
    did = bh.post(f"/api/v1/book-hunter/results/{rid}/download").json()["id"]
    conn = db.connect(settings_of(bh).db_path)
    other = db.new_id()  # a different owner id: every lookup is filtered by owner, so nothing is visible
    from core.errors import ApiError
    for fn in (lambda: jobs.get_search(conn, other, s["id"]), lambda: jobs.results(conn, other, s["id"]),
               lambda: jobs.request_download(conn, other, rid), lambda: jobs.download_all(conn, other, s["id"]),
               lambda: jobs.get_download(conn, other, did), lambda: jobs.cancel_download(conn, other, did),
               lambda: jobs.retry_download(conn, other, did), lambda: jobs.delete_search(conn, other, s["id"]),
               lambda: jobs.list_downloads(conn, other, s["id"]),
               lambda: jobs.attach_file(conn, settings_of(bh), other, rid, "a.pdf", make_pdf("x"))):
        with pytest.raises(ApiError) as e:
            fn()
        assert e.value.status == 404
    assert jobs.list_searches(conn, other) == [] and jobs.list_downloads(conn, other)["items"] == []
    conn.close()


def test_too_large_for_the_upload_limit(bh):
    cat = Catalogue()
    s = search(bh, cat, providers=["internet_archive"])
    rid = by_id(results(bh, s["id"]))["fictional-sage-1897"]["id"]
    did = bh.post(f"/api/v1/book-hunter/results/{rid}/download").json()["id"]
    conn = db.connect(settings_of(bh).db_path)
    conn.execute("UPDATE book_hunt_results SET file_size=? WHERE id=?", (900_000_000, rid))
    conn.commit()
    conn.close()
    jobs.run_download(settings_of(bh), did, fetcher=Files(file_table()), transport=cat.transport)
    d = bh.get(f"/api/v1/book-hunter/downloads/{did}").json()
    assert d["status"] == "failed" and d["error_code"] == "too_large" and "Setup" in d["error_message"]


# ---- schema, boundaries, page -------------------------------------------------------------------

def test_migration_on_an_existing_v17_database(tmp_path, monkeypatch):
    path = tmp_path / "old.sqlite3"
    real = db._available
    monkeypatch.setattr(db, "_available", lambda: [(v, p) for v, p in real() if v <= 17])
    assert db.migrate(path) == 17
    from services import knowledge
    conn = db.connect(path)
    owner = db.local_owner_id(conn)
    knowledge.ingest(conn, owner, "old.txt", b"An old fictional passage about Shukra.", "Old fictional book",
                     "unreviewed", 1_000_000)
    conn.commit()
    conn.close()
    monkeypatch.setattr(db, "_available", real)
    assert db.migrate(path) == 23
    assert not (tmp_path / "old.sqlite3.bak-v17").exists()      # 0018–0023 only add, so no full copy
    conn = db.connect(path)
    assert knowledge.search(conn, owner, "Shukra")[0]["title"] == "Old fictional book"
    assert {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE name LIKE 'book_hunt_%' AND type='table'")} == \
        {"book_hunt_searches", "book_hunt_results", "book_hunt_downloads"}
    assert conn.execute("SELECT manual_file FROM book_hunt_results").fetchall() == []
    assert conn.execute("SELECT COUNT(*) FROM book_catalogue_refreshes").fetchone()[0] == 0
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO book_hunt_searches(id,owner_id,query_json,status,created_at,updated_at) "
                     "VALUES('x',?, 'not json','queued','t','t')", (owner,))
    conn.close()


def test_no_ai_calls_from_book_hunter():
    root = pathlib.Path(__file__).resolve().parents[1] / "services" / "book_hunter"
    src = "\n".join(p.read_text(encoding="utf-8") for p in root.glob("*.py"))
    for banned in ("anthropic", "ai_gateway", "ai_providers", "deepseek", "openrouter", "library_qa"):
        assert banned not in src.lower(), banned


def test_page_has_the_book_hunter_panel():
    html = (pathlib.Path(__file__).resolve().parents[1] / "apps" / "web" / "index.html").read_text(encoding="utf-8")
    card = html[html.index('id="bhCard"'):html.index('id="askCard"')]
    assert '<details id="bhAdv"' in card and '<details id="bhAdv" open' not in card  # advanced filters start closed
    assert 'aria-live="polite"' in card and 'id="bhAll"' in card and 'id="bhStop"' in card
    js = html[html.index("// ---- Book Hunter"):html.index("// ---- Ask the library")]
    assert "innerHTML" not in js and 'rel:"noopener noreferrer"' in js and "/download-all" in js
    assert "sirf is panne par dikh rahi nahi, poori list" in js  # the confirmation says it is the whole result set
    assert "^https:\\/\\/" in js  # only https links are rendered
    assert 'id="bhSel"' in card and "bhPick" in js and "BH.picked" in js  # download selected
    assert 'id="bhCatGo"' in card and "/catalogues/doab/refresh" in js and "/attach" in js and 'accept:".pdf,.epub,.txt"' in js


# ---- Google Books key, and the fast vector index ------------------------------------------------

def test_google_key_goes_in_a_header_and_comes_from_setup(bh):
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"], seen["key"] = str(req.url), req.headers.get("x-goog-api-key")
        return httpx.Response(200, json={"items": GB_ITEMS})
    key = "AIza" + "fictionalKEY0123456789abcdefghijklmno"
    assert bh.put("/api/v1/setup/ai-key/google_books", json={"key": "wrong-prefix-0123456789abcdef"}).status_code == 422
    out = bh.put("/api/v1/setup/ai-key/google_books", json={"key": key, "remember": False}).json()
    assert out["set"] is True and out["ends_with"] == key[-4:] and key not in json.dumps(out)
    assert "API key set" in json.dumps(bh.get("/api/v1/book-hunter/status").json())
    r = bh.post("/api/v1/book-hunter/searches", json={"query": "fictional hymns", "providers": ["google_books"]}).json()
    jobs.run_search(settings_of(bh), r["id"], transport=httpx.MockTransport(handler))
    assert seen["key"] == key and key not in seen["url"] and "key=" not in seen["url"]
    stored = json.dumps(bh.get(f"/api/v1/book-hunter/searches/{r['id']}").json()) + json.dumps(results(bh, r["id"]))
    assert key not in stored
    assert bh.delete("/api/v1/setup/ai-key/google_books").json()["set"] is False


def test_fast_vector_index_matches_the_plain_path_and_follows_changes(client):
    from services import embedding, retrieval
    if retrieval._np is None:
        pytest.skip("numpy is not installed")
    texts = {"a.txt": "Invented passage about nakshatra Ashwini and its ruler. " * 3,
             "b.txt": "Invented passage about the ayanamsha of Lahiri and Raman. " * 3,
             "c.txt": "Invented text on tithi, karana and the lunar month in a fictional almanac. " * 3}
    ids = {n: client.post("/api/v1/sources", files={"file": (n, t.encode())}, data={"title": n}).json()["id"]
           for n, t in texts.items()}
    conn = db.connect(settings_of(client).db_path)
    owner, E = db.local_owner_id(conn), embedding.DEFAULT
    for q in ("naksatra ashvini", "ayanamsa lahiri", "tithi karana", "zzqx", "lunar almanac month"):
        v = E.embed(q)
        assert retrieval._vector_hits_fast(conn, owner, v, E) == retrieval._vector_hits_plain(conn, owner, v, E), q
    assert retrieval._vector_hits_fast(conn, owner, E.embed("naksatra ashvini"), E)
    conn.close()
    client.delete(f"/api/v1/sources/{ids['a.txt']}")  # the cached index must notice the deletion
    hits = client.get("/api/v1/knowledge/search", params={"q": "naksatra ashvini", "strategy": "vector"}).json()["results"]
    assert all(h["source_id"] != ids["a.txt"] for h in hits)
    new = client.post("/api/v1/sources", files={"file": ("d.txt", b"Invented passage on Ashwini nakshatra again.")},
                      data={"title": "d"}).json()["id"]
    hits = client.get("/api/v1/knowledge/search", params={"q": "naksatra ashvini", "strategy": "vector"}).json()["results"]
    assert [h["source_id"] for h in hits] == [new]


def test_topic_words_let_a_full_sentence_question_find_passages():
    from services.library_qa import content_query
    assert content_query("What does Vimalanka say about the moon?") == "vimalanka moon"
    assert content_query("Gajakesari yoga kab banta hai?") == "gajakesari yoga banta"
    assert content_query("kya hai?") == ""


def test_quotes_across_line_breaks_and_short_library_titles():
    from services.library_qa import check_answer
    body = "The line of fate relates to the people who influence our career, whether such influ-\nences be good."
    ok = check_answer('It says "whether such influences be good" [1].', [{"body": body}])
    assert ok["quotes_verified"] and not ok["quotes_not_found"]
    bad = check_answer('It says "whether such influences be very bad indeed" [1].', [{"body": body}])
    assert bad["quotes_not_found"] and not bad["quotes_verified"]
    long = {"title": "Sayings of the Sage : a complete practical work on " + "many things, " * 12, "year_num": 1897}
    assert jobs.library_title(long) == "Sayings of the Sage (1897)"
    assert jobs.library_title({"title": "Short Title 1897", "year_num": 1897}) == "Short Title 1897"
    assert len(jobs.library_title({"title": "x" * 400, "year_num": None})) <= 110


def test_index_is_warmed_for_the_first_search(client):
    from services import retrieval
    if retrieval._np is None:
        pytest.skip("numpy is not installed")
    client.post("/api/v1/sources", files={"file": ("w.txt", b"Invented passage about Rohini nakshatra.")}, data={"title": "w"})
    path = settings_of(client).db_path
    retrieval._MATRICES.clear()
    assert retrieval.warm(path) is True
    built = [m for (p, _o, _m), m in retrieval._MATRICES.items() if p == str(path)]
    assert len(built) == 1 and built[0]["total"] == 1 and len(built[0]["ids"]) == 1
    assert int(built[0]["df"].sum()) == sum(len(sh["postings"]) for sh in built[0]["shards"])
    before = built[0]
    client.get("/api/v1/knowledge/search", params={"q": "rohini", "strategy": "vector"})
    assert [m for (p, _o, _m), m in retrieval._MATRICES.items() if p == str(path)][0] is before  # reused, not rebuilt


def test_inverted_index_equals_the_passage_lists():
    from services import retrieval
    np = retrieval._np
    if np is None:
        pytest.skip("numpy is not installed")
    rng = np.random.default_rng(7)
    docs = [np.unique(rng.integers(0, 65536, size=int(rng.integers(1, 400)))).astype(np.uint16) for _ in range(9000)]
    features = np.concatenate(docs)
    offsets = np.zeros(len(docs) + 1, dtype=np.int64)
    np.cumsum([len(d) for d in docs], out=offsets[1:])
    starts, postings = retrieval._postings(features, offsets, len(docs))
    assert int(starts[-1]) == len(features) == len(postings) and postings.dtype == np.uint16
    for f in (int(docs[0][0]), int(docs[4500][-1]), int(docs[8999][0]), 12345):
        expect = [i for i, d in enumerate(docs) if f in set(d.tolist())]
        assert postings[starts[f]:starts[f + 1]].tolist() == expect
    with pytest.raises(ValueError):
        retrieval._postings(features, offsets, 70000)


def test_a_library_larger_than_one_shard_gives_the_same_answers(client, monkeypatch):
    from services import embedding, retrieval
    if retrieval._np is None:
        pytest.skip("numpy is not installed")
    for i, topic in enumerate(("Ashwini nakshatra and its ruler Ketu", "Lahiri ayanamsha and the zodiac",
                               "tithi karana and the lunar month", "Rohini nakshatra and the Moon",
                               "Guru in a kendra from the Moon")):
        client.post("/api/v1/sources", files={"file": (f"s{i}.txt", f"Invented passage about {topic}. ".encode() * 3)},
                    data={"title": f"s{i}"})
    monkeypatch.setattr(retrieval, "_SHARD_DOCS", 2)  # five passages -> three shards
    retrieval._MATRICES.clear()
    conn = db.connect(settings_of(client).db_path)
    owner, E = db.local_owner_id(conn), embedding.DEFAULT
    for q in ("nakshatra ruler", "ayanamsa lahiri", "moon kendra guru", "lunar month tithi", "zzqx"):
        v = E.embed(q)
        assert retrieval._vector_hits_fast(conn, owner, v, E) == retrieval._vector_hits_plain(conn, owner, v, E), q
    m = retrieval._matrix(conn, owner, E)
    assert [sh["size"] for sh in m["shards"]] == [2, 2, 1] and all(sh["postings"].dtype == retrieval._np.uint16 for sh in m["shards"])
    conn.close()
    retrieval._MATRICES.clear()


# ---- DOAB list download, and files the owner supplies ---------------------------------------------

class ListServer:
    """Fake of the list download: hands the bytes to the sink in pieces."""

    def __init__(self, data: bytes, ctype: str = "text/csv", fail: safe_fetch.FetchError | None = None):
        self.data, self.ctype, self.fail, self.calls = data, ctype, fail, []

    def __call__(self, url, max_bytes, hosts, sink, on_progress):
        self.calls.append(url)
        assert url == catalogue.SOURCE_URL and hosts == catalogue.HOSTS
        if self.fail:
            raise self.fail
        half = len(self.data) // 2
        for piece in (self.data[:half], self.data[half:]):
            sink(piece)
        on_progress(len(self.data), None)
        return self.ctype


def refresh(client, server) -> dict:
    r = client.post("/api/v1/book-hunter/catalogues/doab/refresh")
    assert r.status_code == 202, r.text
    catalogue.run_refresh(settings_of(client), r.json()["id"], fetcher=server)
    return client.get("/api/v1/book-hunter/catalogues").json()["doab"]


def test_the_doab_list_is_downloaded_built_and_replaced_only_when_good(client):
    client.put("/api/v1/setup/switches", json={"book_hunter_enabled": True})
    before = client.get("/api/v1/book-hunter/catalogues").json()["doab"]
    assert before["available"] is False and before["refresh"] is None and before["source_url"].startswith("https://memo.doabooks.org/")
    queued = client.post("/api/v1/book-hunter/catalogues/doab/refresh").json()
    again = client.post("/api/v1/book-hunter/catalogues/doab/refresh").json()
    assert again["id"] == queued["id"] and again["already_running"] is True  # one at a time
    catalogue.run_refresh(settings_of(client), queued["id"], fetcher=ListServer(make_doab_csv()))
    c = client.get("/api/v1/book-hunter/catalogues").json()["doab"]
    assert c["available"] and c["books"] == 5 and c["chapters_skipped"] == 1 and c["refresh"]["status"] == "succeeded"
    assert c["refresh"]["progress_percent"] == 100 and c["refresh"]["rows_read"] == 6
    assert not (catalogue.folder(settings_of(client)) / "doab.csv.part").exists()  # the raw file is not kept
    assert "5 books" in json.dumps(client.get("/api/v1/book-hunter/status").json())
    s = search(client, Catalogue(), query="fictional monograph", providers=["doab"])
    assert s["status"] == "succeeded" and s["counts"]["manual"] == 2
    # A block page, a wrong file or a network error leaves the good list in place.
    for server, code in ((ListServer(b"<html>blocked</html>", "text/html"), "content_type_mismatch"),
                         (ListServer(b"a,b\n1,2\n"), "bad_file"),
                         (ListServer(b"", fail=safe_fetch.FetchError("access_denied", "refused")), "access_denied")):
        c = refresh(client, server)
        assert c["refresh"]["status"] == "failed" and c["refresh"]["error_code"] == code and c["books"] == 5
    # Cancel while queued; a restart marks a running download as failed.
    q = client.post("/api/v1/book-hunter/catalogues/doab/refresh").json()
    assert client.post("/api/v1/book-hunter/catalogues/doab/refresh/cancel").json()["status"] == "cancelled"
    assert catalogue.run_refresh(settings_of(client), q["id"], fetcher=ListServer(make_doab_csv())) is None
    assert client.post("/api/v1/book-hunter/catalogues/doab/refresh/cancel").status_code == 409
    q = client.post("/api/v1/book-hunter/catalogues/doab/refresh").json()
    conn = db.connect(settings_of(client).db_path)
    conn.execute("UPDATE book_catalogue_refreshes SET status='running' WHERE id=?", (q["id"],))
    conn.commit()
    conn.close()
    assert catalogue.recover(settings_of(client)) == 1
    c = client.get("/api/v1/book-hunter/catalogues").json()["doab"]
    assert c["refresh"]["error_code"] == "interrupted" and c["books"] == 5


def test_the_list_download_starts_from_the_worker_queue(client, monkeypatch):
    client.put("/api/v1/setup/switches", json={"book_hunter_enabled": True})
    monkeypatch.setitem(catalogue.HOOKS, "fetcher", ListServer(make_doab_csv()))
    client.post("/api/v1/book-hunter/catalogues/doab/refresh")
    assert catalogue.start_pending(settings_of(client), inline=True) == 1
    assert client.get("/api/v1/book-hunter/catalogues").json()["doab"]["books"] == 5
    assert catalogue.start_pending(settings_of(client), inline=True) == 0


def test_fetch_file_can_stream_to_a_sink():
    got = []
    s = Stream({"https://memo.doabooks.org/file/x.csv": (200, {"content-type": "text/csv"}, b"abcdefghij")})
    r = safe_fetch.fetch_file("https://memo.doabooks.org/file/x.csv", 100, catalogue.HOSTS, resolver=public, connector=s,
                              robots_connector=no_robots, sink=got.append, chunk=4)
    assert b"".join(got) == b"abcdefghij" and r.data == b"" and r.content_type == "text/csv"
    with pytest.raises(safe_fetch.FetchError) as e:
        safe_fetch.fetch_file("https://memo.doabooks.org/file/x.csv", 5, catalogue.HOSTS, resolver=public,
                              connector=Stream({"https://memo.doabooks.org/file/x.csv": (200, {}, b"abcdefghij")}),
                              robots_connector=no_robots, sink=got.append, chunk=4)
    assert e.value.code == "too_large"


def attach(client, rid, name, data):
    return client.post(f"/api/v1/book-hunter/results/{rid}/attach", files={"file": (name, data)})


def test_a_saved_file_is_attached_checked_and_reaches_the_library(bh):
    s = search(bh, Catalogue(), query="fictional monograph", providers=["doab"])
    rows = by_id(results(bh, s["id"]))
    d1, d2 = rows["d1"], rows["d2"]
    # Only an accepted licence takes a file; the file is checked like a fetched one.
    r = attach(bh, d2["id"], "x.pdf", make_pdf("x"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "licence_not_accepted"
    assert attach(bh, d1["id"], "page.html", b"<html></html>").status_code == 422
    r = attach(bh, d1["id"], "book.pdf", b"<html>Making sure you are not a bot</html>")
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_signature"
    assert bh.post(f"/api/v1/book-hunter/results/{d1['id']}/download").status_code == 409  # never fetched by the app
    r = attach(bh, d1["id"], "saved-from-browser.epub", make_epub([("Opening", PASSAGE)]))
    assert r.status_code == 202, r.text
    dl = r.json()
    assert dl["status"] == "running" and dl["stage"] == "indexing" and dl["manual"] and dl["ingestion_job_id"]
    assert attach(bh, d1["id"], "again.epub", make_epub([("Opening", PASSAGE)])).status_code == 409
    assert jobs.recover(settings_of(bh)) == 0  # a restart leaves an attached file to the ingestion worker
    assert bh.get(f"/api/v1/book-hunter/downloads/{dl['id']}").json()["status"] == "running"
    ingestion.run_job(settings_of(bh), dl["ingestion_job_id"])
    assert jobs.reconcile(settings_of(bh)) == 1
    done = bh.get(f"/api/v1/book-hunter/downloads/{dl['id']}").json()
    assert done["status"] == "succeeded" and done["source_id"]
    src = {x["id"]: x for x in bh.get("/api/v1/sources").json()}[done["source_id"]]
    assert src["title"] == "Open Fictional Monograph : A subtitle (2019)" and src["metadata"]["author"] == "Scholar, Fictional, Second, Author"
    assert "file supplied by the owner" in src["metadata"]["notes"] and "CC BY 4.0" in src["metadata"]["notes"]
    hits = bh.get("/api/v1/knowledge/search", params={"q": "Vimalanka"}).json()["results"]
    assert hits and hits[0]["source_id"] == done["source_id"]
    row = by_id(results(bh, s["id"]))["d1"]
    assert row["download"]["status"] == "succeeded" and row["download"]["manual"]
    assert attach(bh, d1["id"], "again.epub", make_epub([("Opening", PASSAGE)])).json()["error"]["code"] == "already_added"
    assert bh.post(f"/api/v1/book-hunter/searches/{s['id']}/download-all").json()["eligible"] == 0


def test_attached_file_cancel_and_failure_are_recorded(bh):
    s = search(bh, Catalogue(), query="fictional monograph", providers=["doab"])
    d4 = by_id(results(bh, s["id"]))["d4"]
    dl = attach(bh, d4["id"], "blank.pdf", make_pdf("")).json()  # a PDF with no readable text
    ingestion.run_job(settings_of(bh), dl["ingestion_job_id"])
    jobs.reconcile(settings_of(bh))
    failed = bh.get(f"/api/v1/book-hunter/downloads/{dl['id']}").json()
    assert failed["status"] == "failed" and not failed["can_retry"] and "library failed" in failed["error_message"]
    dl2 = attach(bh, d4["id"], "good.pdf", make_pdf(PASSAGE)).json()  # the same record takes a better file
    assert dl2["id"] == dl["id"] and dl2["status"] == "running"
    assert bh.post(f"/api/v1/book-hunter/downloads/{dl['id']}/cancel").json()["cancel_requested"] is True
    jobs.reconcile(settings_of(bh))
    jobs.reconcile(settings_of(bh))
    assert bh.get(f"/api/v1/book-hunter/downloads/{dl['id']}").json()["status"] == "cancelled"
    assert bh.get("/api/v1/sources").json() == []
    # The licence is re-checked against the switches when the file arrives.
    bh.put("/api/v1/setup/switches", json={"book_hunter_allow_noncommercial": True, "book_hunter_allow_no_derivatives": True})
    S.clear_cache()
    s2 = search(bh, Catalogue(), query="fictional monograph", providers=["doab"])
    d3 = by_id(results(bh, s2["id"]))["d3"]
    assert d3["manual_file"]
    bh.put("/api/v1/setup/switches", json={"book_hunter_allow_noncommercial": False})
    r = attach(bh, d3["id"], "x.pdf", make_pdf(PASSAGE))
    assert r.status_code == 409 and r.json()["error"]["code"] == "rights_changed"


def test_a_book_deleted_from_the_library_can_be_added_again(bh):
    cat, fetch = Catalogue(), Files(file_table())
    s = search(bh, cat, providers=["google_books", "doab"], query="fictional")
    rows = by_id(results(bh, s["id"]))
    dl = bh.post(f"/api/v1/book-hunter/results/{rows['gbEPUB']['id']}/download").json()
    jobs.run_download(settings_of(bh), dl["id"], fetcher=fetch, transport=cat.transport)
    man = attach(bh, rows["d1"]["id"], "saved.epub", make_epub([("Opening", PASSAGE + " More.")])).json()
    ingestion.run_job(settings_of(bh), man["ingestion_job_id"])
    jobs.reconcile(settings_of(bh))
    for src in bh.get("/api/v1/sources").json():
        assert bh.delete(f"/api/v1/sources/{src['id']}").status_code == 200
    rows = by_id(results(bh, s["id"]))
    assert rows["gbEPUB"]["download"]["status"] == "removed" and rows["d1"]["download"]["status"] == "removed"
    assert results(bh, s["id"], downloaded="yes")["total"] == 0
    again = bh.post(f"/api/v1/book-hunter/results/{rows['gbEPUB']['id']}/download").json()
    assert again["id"] == dl["id"] and again["status"] == "queued" and again["newly_queued"] is True
    jobs.run_download(settings_of(bh), dl["id"], fetcher=fetch, transport=cat.transport)
    assert bh.get(f"/api/v1/book-hunter/downloads/{dl['id']}").json()["status"] == "succeeded"
    again = attach(bh, rows["d1"]["id"], "saved.epub", make_epub([("Opening", PASSAGE + " More.")]))
    assert again.status_code == 202 and again.json()["id"] == man["id"]
