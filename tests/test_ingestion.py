"""Phase 03: ingestion jobs, isolated parsing, source versions, original retention, URL safety."""
import io
import pathlib

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from core import db
from core.config import Settings
from services import ingestion, knowledge, safe_fetch

NOTE = b"Fictional note about nakshatra and tithi for the ingestion tests."


def queue(client, name="note.txt", data=NOTE, headers=None, **form):
    return client.post("/api/v1/ingestion-jobs/upload", files={"file": (name, data)},
                       data={"title": "Queued note", **form}, headers=headers or {})


def search(client, q):
    return client.get("/api/v1/knowledge/search", params={"q": q}).json()["results"]


def objects_on_disk(settings) -> list[pathlib.Path]:
    root = settings.db_path.parent / "objects"
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


# ---- jobs -----------------------------------------------------------------

def test_queued_upload_runs_through_recorded_stages(client, settings):
    r = queue(client)
    assert r.status_code == 202
    job = r.json()
    assert job["status"] == "queued" and job["attempts"] == 0
    assert search(client, "nakshatra") == []                     # nothing indexed until the job runs
    assert len(objects_on_disk(settings)) == 1                   # bytes wait on disk for the worker
    assert ingestion.run_pending(settings) == 1
    done = client.get(f"/api/v1/ingestion-jobs/{job['id']}").json()
    assert done["status"] == "succeeded" and done["stage"] == "published" and done["attempts"] == 1
    assert [s["stage"] for s in done["steps"]] == ["validate", "extract", "chunk", "index", "publish"]
    assert all(s["status"] == "ok" for s in done["steps"])
    assert done["coverage"]["chunks"] == 1 and done["source_id"]
    assert search(client, "nakshatra")[0]["source_id"] == done["source_id"]
    assert objects_on_disk(settings) == []                       # original not kept by default
    assert client.get("/api/v1/ingestion-jobs").json()[0]["id"] == job["id"]
    assert ingestion.run_pending(settings) == 0


def test_inline_upload_also_leaves_a_job_record(client):
    r = client.post("/api/v1/sources", files={"file": ("n.txt", NOTE)}, data={"title": "Inline"})
    assert r.status_code == 201
    job = client.get(f"/api/v1/ingestion-jobs/{r.json()['job_id']}").json()
    assert job["status"] == "succeeded" and job["source_id"] == r.json()["id"]


def test_idempotency_key_returns_the_same_job(client, settings):
    a = queue(client, headers={"Idempotency-Key": "abc-1"}).json()
    b = queue(client, headers={"Idempotency-Key": "abc-1"}).json()
    c = queue(client, data=b"different bytes", headers={"Idempotency-Key": "abc-2"}).json()
    assert a["id"] == b["id"] and b["idempotent_replay"] is True and c["id"] != a["id"]
    assert len(client.get("/api/v1/ingestion-jobs").json()) == 2


def test_permanent_failure_is_reported_not_retryable_and_bytes_are_dropped(client, settings):
    job = queue(client, name="broken.pdf", data=b"%PDF-1.7 not really a pdf").json()
    ingestion.run_pending(settings)
    done = client.get(f"/api/v1/ingestion-jobs/{job['id']}").json()
    assert (done["status"], done["error_code"], done["retryable"], done["can_retry"]) == \
        ("failed", "corrupt", False, False)
    assert done["steps"][-1] == {**done["steps"][-1], "stage": "extract", "status": "failed"}
    assert objects_on_disk(settings) == [] and client.get("/api/v1/sources").json() == []
    r = client.post(f"/api/v1/ingestion-jobs/{job['id']}/retry")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_retryable"


def test_unexpected_error_is_retryable_and_retry_succeeds(client, settings, monkeypatch):
    job = queue(client).json()
    real = knowledge.chunk
    monkeypatch.setattr(knowledge, "chunk", lambda sections: 1 / 0)
    ingestion.run_pending(settings)
    failed = client.get(f"/api/v1/ingestion-jobs/{job['id']}").json()
    assert (failed["status"], failed["error_code"], failed["can_retry"]) == ("failed", "internal_error", True)
    assert "ZeroDivisionError" in failed["error_message"] and "Traceback" not in failed["error_message"]
    assert len(objects_on_disk(settings)) == 1                   # kept so a retry is possible
    monkeypatch.setattr(knowledge, "chunk", real)
    assert client.post(f"/api/v1/ingestion-jobs/{job['id']}/retry").status_code == 202
    ingestion.run_pending(settings)
    done = client.get(f"/api/v1/ingestion-jobs/{job['id']}").json()
    assert done["status"] == "succeeded" and done["attempts"] == 2
    assert {s["attempt"] for s in done["steps"]} == {1, 2}
    assert objects_on_disk(settings) == []


def test_retry_limit(client, settings, monkeypatch):
    job = queue(client).json()
    monkeypatch.setattr(knowledge, "chunk", lambda sections: 1 / 0)
    for _ in range(3):
        ingestion.run_pending(settings)
        client.post(f"/api/v1/ingestion-jobs/{job['id']}/retry")
    last = client.get(f"/api/v1/ingestion-jobs/{job['id']}").json()
    assert last["attempts"] == 3 and last["status"] == "failed" and last["can_retry"] is False
    assert client.post(f"/api/v1/ingestion-jobs/{job['id']}/retry").json()["error"]["code"] == "retry_limit"


def test_cancel_queued_job(client, settings):
    job = queue(client).json()
    r = client.post(f"/api/v1/ingestion-jobs/{job['id']}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert objects_on_disk(settings) == [] and ingestion.run_pending(settings) == 0
    assert client.post(f"/api/v1/ingestion-jobs/{job['id']}/cancel").status_code == 409
    assert client.get("/api/v1/ingestion-jobs/nope").status_code == 404


def test_cancel_requested_while_running_stops_before_indexing(client, settings, monkeypatch):
    job = queue(client).json()
    real = knowledge.extract_isolated

    def extract_then_cancel(*a, **k):
        conn = db.connect(settings.db_path)
        ingestion.cancel(conn, settings, db.local_owner_id(conn), job["id"])
        conn.commit()
        conn.close()
        return real(*a, **k)
    monkeypatch.setattr(knowledge, "extract_isolated", extract_then_cancel)
    ingestion.run_pending(settings)
    done = client.get(f"/api/v1/ingestion-jobs/{job['id']}").json()
    assert done["status"] == "cancelled" and done["steps"][-1]["status"] == "skipped"
    assert client.get("/api/v1/sources").json() == [] and objects_on_disk(settings) == []


def test_interrupted_job_is_requeued_on_restart(client, settings):
    job = queue(client).json()
    conn = db.connect(settings.db_path)
    conn.execute("UPDATE ingestion_jobs SET status='running', attempts=1 WHERE id=?", (job["id"],))
    conn.commit()
    conn.close()
    assert ingestion.recover_interrupted(settings) == 1
    ingestion.run_pending(settings)
    assert client.get(f"/api/v1/ingestion-jobs/{job['id']}").json()["status"] == "succeeded"


def test_background_worker_drains_the_queue(tmp_path):
    import time
    settings = Settings(app_env="test", db_path=tmp_path / "w.sqlite3", enable_worker=True)
    with TestClient(create_app(settings)) as c:                  # lifespan starts the worker thread
        assert c.get("/api/v1/system/status").json()["background_worker"] == "running"
        job = queue(c).json()
        for _ in range(100):
            status = c.get(f"/api/v1/ingestion-jobs/{job['id']}").json()["status"]
            if status in ("succeeded", "failed"):
                break
            time.sleep(0.1)
        assert status == "succeeded"


# ---- isolated parser ------------------------------------------------------

def test_pdf_and_docx_are_parsed_in_a_child_process(monkeypatch):
    from docx import Document
    doc = Document()
    doc.add_paragraph("Isolated paragraph about karana.")
    buf = io.BytesIO()
    doc.save(buf)
    calls = []
    real = knowledge.subprocess.run
    monkeypatch.setattr(knowledge.subprocess, "run", lambda *a, **k: calls.append(a[0]) or real(*a, **k))
    sections = knowledge.extract_isolated("x.docx", buf.getvalue())
    assert sections[0] == ("paragraphs", "Isolated paragraph about karana.")
    assert len(calls) == 1 and calls[0][1:3] == ["-m", "services.extract_worker"]
    knowledge.extract_isolated("x.txt", b"plain text needs no child process")
    assert len(calls) == 1


def test_parser_timeout_is_a_clean_error(monkeypatch):
    def hang(*a, **k):
        raise knowledge.subprocess.TimeoutExpired(cmd="x", timeout=k["timeout"])
    monkeypatch.setattr(knowledge.subprocess, "run", hang)
    with pytest.raises(Exception) as e:
        knowledge.extract_isolated("x.pdf", b"%PDF-1.7", timeout=2)
    assert e.value.code == "parser_timeout"


def test_parser_crash_is_a_clean_error(monkeypatch):
    class Dead:
        stdout = b""
    monkeypatch.setattr(knowledge.subprocess, "run", lambda *a, **k: Dead())
    with pytest.raises(Exception) as e:
        knowledge.extract_isolated("x.pdf", b"%PDF-1.7")
    assert e.value.code == "corrupt"


def test_html_text_extraction_drops_scripts_and_markup(client):
    page = b"""<html><head><title>T</title><style>p{color:red}</style></head><body>
      <h1>Panchang notes</h1><script>alert('never run')</script>
      <p>Fictional paragraph about <b>yoga</b> &amp; karana.</p></body></html>"""
    r = client.post("/api/v1/sources", files={"file": ("page.html", page)}, data={"title": "Page"})
    assert r.status_code == 201
    hit = search(client, "karana")[0]
    assert hit["locator"].startswith("page text") and "yoga & karana" in hit["body"]
    assert "alert" not in hit["body"] and "<" not in hit["body"] and "color" not in hit["body"]


# ---- versions and retained originals --------------------------------------

def test_new_version_replaces_search_results_and_keeps_history(client):
    sid = client.post("/api/v1/sources", files={"file": ("v1.txt", b"first edition mentions ashwini")},
                      data={"title": "Versioned"}).json()["id"]
    r = client.post(f"/api/v1/sources/{sid}/versions", files={"file": ("v2.txt", b"second edition mentions bharani")})
    assert r.status_code == 201 and r.json()["id"] == sid and r.json()["version_no"] == 2
    assert search(client, "ashwini") == []                       # stale text no longer returned
    assert search(client, "bharani")[0]["version_no"] == 2
    src = client.get(f"/api/v1/sources/{sid}").json()
    assert [(v["version_no"], v["searchable"], v["chunks"]) for v in src["versions"]] == [(2, True, 1), (1, False, 1)]
    assert len(client.get("/api/v1/sources").json()) == 1
    assert client.get("/api/v1/sources").json()[0]["latest_version"] == 2
    # Same bytes again: reported as a duplicate, no third version.
    again = client.post(f"/api/v1/sources/{sid}/versions", files={"file": ("v2.txt", b"second edition mentions bharani")})
    assert again.json()["duplicate"] is True
    assert len(client.get(f"/api/v1/sources/{sid}").json()["versions"]) == 2
    assert client.post("/api/v1/sources/nope/versions", files={"file": ("a.txt", b"x")}).status_code == 404


def test_original_is_kept_only_with_a_rights_note_and_deleted_with_the_source(client, settings):
    files = {"file": ("mine.txt", b"my own fictional notes on dasha")}
    r = client.post("/api/v1/sources", files=files, data={"title": "Mine", "retain_original": "true"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "rights_note_required"
    r = client.post("/api/v1/sources", files=files,
                    data={"title": "Mine", "retain_original": "true", "rights_note": "my own notes"})
    assert r.status_code == 201 and r.json()["raw_file_retained"] is True
    sid = r.json()["id"]
    assert len(objects_on_disk(settings)) == 1
    got = client.get(f"/api/v1/sources/{sid}/original")
    assert got.status_code == 200 and got.content == b"my own fictional notes on dasha"
    assert client.delete(f"/api/v1/sources/{sid}").status_code == 200
    assert objects_on_disk(settings) == []
    conn = db.connect(settings.db_path)
    assert conn.execute("SELECT COUNT(*) FROM objects").fetchone()[0] == 0
    conn.close()


def test_original_not_available_unless_retained(client):
    sid = client.post("/api/v1/sources", files={"file": ("n.txt", NOTE)}, data={"title": "N"}).json()["id"]
    assert client.get(f"/api/v1/sources/{sid}/original").status_code == 404


# ---- URL ingestion: SSRF protection ---------------------------------------

@pytest.mark.parametrize("address,public", [
    ("93.184.216.34", True), ("2606:2800:220:1:248:1893:25c8:1946", True),
    ("127.0.0.1", False), ("10.0.0.5", False), ("172.16.3.4", False), ("192.168.1.1", False),
    ("169.254.169.254", False),            # cloud metadata service
    ("100.64.0.1", False),                 # carrier-grade NAT
    ("0.0.0.0", False), ("224.0.0.1", False), ("255.255.255.255", False),
    ("::1", False), ("fe80::1", False), ("fc00::1", False),
    ("::ffff:127.0.0.1", False), ("::ffff:10.0.0.1", False), ("not-an-ip", False),
])
def test_address_classification(address, public):
    assert safe_fetch.is_public_address(address) is public


@pytest.mark.parametrize("url,code", [
    ("ftp://example.org/a", "scheme_not_allowed"), ("file:///etc/passwd", "scheme_not_allowed"),
    ("gopher://example.org/", "scheme_not_allowed"), ("http://user:pw@example.org/", "credentials_in_url"),
    ("http://example.org:8080/", "port_not_allowed"), ("https://example.org:22/", "port_not_allowed"),
    ("http:///nohost", "invalid_url"), ("http://[bad/", "invalid_url"),
])
def test_url_rules(url, code):
    with pytest.raises(safe_fetch.FetchError) as e:
        safe_fetch.parse_url(url)
    assert e.value.code == code


class FakeNet:
    """Stands in for DNS and sockets. Records every connection that would have been made."""

    def __init__(self, dns: dict, pages: dict):
        self.dns, self.pages, self.connections = dns, pages, []

    def resolve(self, host, port):
        return self.dns.get(host, [])

    def connect(self, target, ip, max_bytes, timeout):
        self.connections.append((target.url, ip))
        status, headers, body = self.pages.get(target.url, (404, {}, b""))
        return safe_fetch.Response(status, headers, body[:max_bytes], len(body) > max_bytes)

    def fetch(self, url, max_bytes=10_000):
        return safe_fetch.fetch(url, max_bytes, resolver=self.resolve, connector=self.connect)


HTML = (200, {"content-type": "text/html; charset=utf-8"}, b"<p>Fictional public page about muhurta</p>")


def expect(net, url, code):
    with pytest.raises(safe_fetch.FetchError) as e:
        net.fetch(url)
    assert e.value.code == code
    return e.value


def test_fetch_public_page_connects_only_to_the_checked_address():
    net = FakeNet({"example.org": ["93.184.216.34"]}, {"https://example.org/a": HTML})
    result = net.fetch("https://example.org/a")
    assert result.suffix == ".html" and b"muhurta" in result.data
    assert net.connections == [("https://example.org/robots.txt", "93.184.216.34"),
                               ("https://example.org/a", "93.184.216.34")]


def test_private_targets_are_refused_before_any_connection():
    for host, ips in {"intranet.example": ["10.1.2.3"], "localhost": ["127.0.0.1"],
                      "meta.example": ["169.254.169.254"], "six.example": ["::1"]}.items():
        net = FakeNet({host: ips}, {})
        expect(net, f"http://{host}/", "address_not_public")
        assert net.connections == []
    for literal in ("http://127.0.0.1/", "http://169.254.169.254/latest/meta-data/", "http://[::1]/"):
        net = FakeNet({}, {})
        net.resolve = lambda host, port: [host]                  # IP literals resolve to themselves
        expect(net, literal, "address_not_public")
        assert net.connections == []


def test_host_with_one_private_address_among_public_ones_is_refused():
    net = FakeNet({"mixed.example": ["93.184.216.34", "192.168.0.10"]}, {})
    expect(net, "http://mixed.example/", "address_not_public")
    assert net.connections == []


def test_redirect_to_private_address_is_refused():
    net = FakeNet({"example.org": ["93.184.216.34"], "inside.example": ["10.0.0.7"]},
                  {"http://example.org/go": (302, {"location": "http://inside.example/secret"}, b"")})
    expect(net, "http://example.org/go", "address_not_public")
    assert all("inside.example" not in url for url, _ in net.connections)


def test_dns_rebinding_cannot_swap_the_address_between_check_and_connect():
    answers = iter([["93.184.216.34"], ["93.184.216.34"], ["10.0.0.9"]])
    net = FakeNet({}, {"http://rebind.example/": HTML})
    net.resolve = lambda host, port: next(answers)
    expect(net, "http://rebind.example/", "address_not_public")   # third lookup turns private: refused
    assert all(ip == "93.184.216.34" for _, ip in net.connections)


def test_redirect_rules_and_limits():
    dns = {"example.org": ["93.184.216.34"]}
    loop = {f"http://example.org/{i}": (302, {"location": f"/{i + 1}"}, b"") for i in range(6)}
    expect(FakeNet(dns, loop), "http://example.org/0", "too_many_redirects")
    expect(FakeNet(dns, {"http://example.org/x": (302, {"location": "file:///etc/passwd"}, b"")}),
           "http://example.org/x", "scheme_not_allowed")
    ok = FakeNet(dns, {"http://example.org/a": (301, {"location": "https://example.org/b"}, b""),
                       "https://example.org/b": HTML})
    assert ok.fetch("http://example.org/a").final_url == "https://example.org/b"


def test_response_rules():
    dns = {"example.org": ["93.184.216.34"]}
    page = "http://example.org/p"
    expect(FakeNet(dns, {page: (200, {"content-type": "application/zip"}, b"PK")}), page, "unsupported_content_type")
    expect(FakeNet(dns, {page: (200, {"content-type": "text/html"}, b"x" * 20_000)}), page, "too_large")
    expect(FakeNet(dns, {page: (403, {}, b"")}), page, "access_denied")
    expect(FakeNet(dns, {page: (404, {}, b"")}), page, "http_error")
    assert expect(FakeNet(dns, {page: (503, {}, b"")}), page, "server_error").retryable is True
    assert expect(FakeNet({}, {}), page, "dns_failure").retryable is True


def test_robots_txt_disallow_is_respected():
    robots = (200, {"content-type": "text/plain"}, b"User-agent: *\nDisallow: /private/\n")
    net = FakeNet({"example.org": ["93.184.216.34"]},
                  {"http://example.org/robots.txt": robots, "http://example.org/private/x": HTML,
                   "http://example.org/open": HTML})
    expect(net, "http://example.org/private/x", "robots_disallowed")
    assert ("http://example.org/private/x", "93.184.216.34") not in net.connections
    assert net.fetch("http://example.org/open").data


def test_url_ingestion_is_off_by_default(client):
    r = client.post("/api/v1/ingestion-jobs/url", json={"url": "https://example.org/a", "title": "T"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "feature_disabled"
    assert client.get("/api/v1/system/status").json()["url_ingestion"].startswith("disabled")


@pytest.fixture()
def url_client(tmp_path):
    settings = Settings(app_env="test", db_path=tmp_path / "u.sqlite3", enable_url_ingestion=True)
    return TestClient(create_app(settings)), settings


def test_url_job_end_to_end_with_a_fake_network(url_client):
    client, settings = url_client
    net = FakeNet({"example.org": ["93.184.216.34"]}, {"https://example.org/notes/muhurta": HTML})
    r = client.post("/api/v1/ingestion-jobs/url", json={"url": "https://example.org/notes/muhurta", "title": "Web page"})
    assert r.status_code == 202
    ingestion.run_pending(settings, fetcher=lambda url, max_bytes: net.fetch(url, max_bytes))
    done = client.get(f"/api/v1/ingestion-jobs/{r.json()['id']}").json()
    assert done["status"] == "succeeded" and done["filename"] == "muhurta.html"
    assert [s["stage"] for s in done["steps"]] == ["validate", "acquire", "extract", "chunk", "index", "publish"]
    src = client.get(f"/api/v1/sources/{done['source_id']}").json()
    assert src["origin_url"] == "https://example.org/notes/muhurta"
    assert "muhurta" in search(client, "muhurta")[0]["body"]
    assert objects_on_disk(settings) == []                       # fetched copy is not kept


def test_url_job_failures_are_recorded_with_retryability(url_client):
    client, settings = url_client
    for url, code in (("ftp://example.org/x", "scheme_not_allowed"), ("http://example.org:81/", "port_not_allowed")):
        r = client.post("/api/v1/ingestion-jobs/url", json={"url": url, "title": "T"})
        assert r.status_code == 422 and r.json()["error"]["code"] == code
    private = FakeNet({"inside.example": ["192.168.1.20"]}, {})
    j1 = client.post("/api/v1/ingestion-jobs/url", json={"url": "http://inside.example/admin", "title": "T"}).json()
    ingestion.run_pending(settings, fetcher=lambda u, m: private.fetch(u, m))
    d1 = client.get(f"/api/v1/ingestion-jobs/{j1['id']}").json()
    assert (d1["status"], d1["error_code"], d1["can_retry"]) == ("failed", "address_not_public", False)
    assert private.connections == []
    down = FakeNet({"example.org": ["93.184.216.34"]}, {"http://example.org/p": (503, {}, b"")})
    j2 = client.post("/api/v1/ingestion-jobs/url", json={"url": "http://example.org/p", "title": "T"}).json()
    ingestion.run_pending(settings, fetcher=lambda u, m: down.fetch(u, m))
    d2 = client.get(f"/api/v1/ingestion-jobs/{j2['id']}").json()
    assert (d2["status"], d2["error_code"], d2["can_retry"]) == ("failed", "server_error", True)


def test_job_record_can_be_deleted_once_finished(client, settings):
    job = queue(client).json()
    r = client.delete(f"/api/v1/ingestion-jobs/{job['id']}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "still_active"
    ingestion.run_pending(settings)
    assert client.delete(f"/api/v1/ingestion-jobs/{job['id']}").status_code == 200
    assert client.get("/api/v1/ingestion-jobs").json() == []
    assert len(client.get("/api/v1/sources").json()) == 1          # the source it produced is untouched


def test_racing_uploads_of_the_same_file_and_key_do_not_fail(client, settings, monkeypatch):
    """Two requests with the same Idempotency-Key and bytes can both pass the 'already exists?' checks before either
    commits. Simulate that: the second request skips the replay check and the object check, then must reuse the
    first job and object instead of failing with a unique-constraint error (seen as HTTP 500 on 2026-12-12)."""
    first = queue(client, headers={"Idempotency-Key": "race-1"}).json()
    real_one = ingestion.db.one
    monkeypatch.setattr(ingestion, "_existing_for_key", lambda conn, owner, key, _real=ingestion._existing_for_key:
                        None if not getattr(ingestion, "_race_done", False) else _real(conn, owner, key))

    def one(conn, sql, params=()):
        if sql.startswith("SELECT id, storage_key FROM objects"):
            return None
        return real_one(conn, sql, params)
    monkeypatch.setattr(ingestion.db, "one", one)
    ingestion._race_done = False
    orig_insert = ingestion._insert_job

    def insert(*a, **k):
        ingestion._race_done = True
        return orig_insert(*a, **k)
    monkeypatch.setattr(ingestion, "_insert_job", insert)
    second = queue(client, headers={"Idempotency-Key": "race-1"})
    del ingestion._race_done
    assert second.status_code in (200, 201, 202), second.text
    assert second.json()["id"] == first["id"]
    assert len(client.get("/api/v1/ingestion-jobs").json()) == 1
