"""Knowledge upload, keyword search, graph edges, deletion and index consistency."""
import io
import zipfile

from core import db
from services import knowledge

NOTE = "Fictional note: Guru is traditionally associated with vidya in this invented example.".encode()


def upload(client, name="note.txt", data=NOTE, title="Test note", **form):
    return client.post("/api/v1/sources", files={"file": (name, data)}, data={"title": title, **form})


def search(client, q):
    return client.get("/api/v1/knowledge/search", params={"q": q}).json()["results"]


def test_upload_search_duplicate_delete(client, settings):
    r = upload(client, classification="user note")
    assert r.status_code == 201
    body = r.json()
    assert body["raw_file_retained"] is False and body["coverage"]["chunks"] == 1
    sid = body["id"]
    dup = upload(client, name="renamed.txt").json()
    assert dup["id"] == sid and dup["duplicate"] is True and dup["job_id"] != body["job_id"]
    hits = search(client, "vidya")
    assert hits[0]["source_id"] == sid and hits[0]["locator"] == "text; chars 1-85"
    assert hits[0]["review_state"] == "candidate"
    assert search(client, "zzzunmatched") == [] and search(client, "!!!") == []
    assert client.get("/api/v1/sources").json()[0]["sha256"] == body["sha256"]
    assert client.delete(f"/api/v1/sources/{sid}").status_code == 200
    assert search(client, "vidya") == []
    assert client.delete(f"/api/v1/sources/{sid}").status_code == 404
    conn = db.connect(settings.db_path)
    assert conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0
    conn.execute("INSERT INTO chunk_fts(chunk_fts) VALUES('integrity-check')")  # raises if index is corrupt
    conn.close()


def test_long_text_chunks_overlap_and_cover_everything():
    text = "".join(chr(65 + i % 26) for i in range(2500))
    chunks, coverage = knowledge.chunk([("text", text), ("page 2", "   ")])
    assert [loc for loc, _ in chunks] == ["text; chars 1-1200", "text; chars 1001-2200", "text; chars 2001-2500"]
    assert chunks[0][1][1000:] == chunks[1][1][:200]
    assert coverage["empty_sections"] == ["page 2"] and coverage["characters_extracted"] == 2500


def test_hindi_text_is_searchable(client):
    assert upload(client, data="गुरु और विद्या का पारंपरिक संबंध (काल्पनिक उदाहरण)".encode()).status_code == 201
    assert len(search(client, "विद्या")) == 1


def test_bad_uploads_have_specific_errors(client):
    def code(**kw):
        r = upload(client, **kw)
        return r.status_code, r.json()["error"]["code"]
    assert code(name="a.exe") == (422, "unsupported_format")
    assert code(name="a.txt", data=b"\xff\xfe\x00bad") == (422, "encoding")
    assert code(name="a.txt", data=b"") == (422, "empty")
    assert code(name="a.txt", data=b"   \n ") == (422, "no_text")
    assert code(name="a.pdf", data=b"not a pdf") == (422, "content_mismatch")
    assert code(name="a.pdf", data=b"%PDF-1.7 garbage") == (422, "corrupt")
    assert code(name="a.docx", data=b"not a zip") == (422, "corrupt")
    assert code(classification="verified truth") == (422, "invalid_input")
    assert client.get("/api/v1/sources").json() == []  # nothing was stored for any failure


def test_docx_zip_bomb_rejected(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * 41_000_000)
    r = upload(client, name="bomb.docx", data=buf.getvalue())
    assert (r.status_code, r.json()["error"]["code"]) == (422, "too_large")


def test_upload_size_limit(tmp_path):
    from fastapi.testclient import TestClient

    from apps.api.main import create_app
    from core.config import Settings
    c = TestClient(create_app(Settings(app_env="test", db_path=tmp_path / "s.sqlite3", max_upload_bytes=50)))
    assert upload(c, data=b"x" * 51).status_code == 413
    assert upload(c, data=b"x" * 50).status_code == 201


def test_docx_and_pdf_extraction(client):
    from docx import Document
    from pypdf import PdfWriter
    doc = Document()
    doc.add_paragraph("Fictional docx paragraph about nakshatra.")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Ashwini", "Ketu"
    buf = io.BytesIO()
    doc.save(buf)
    r = upload(client, name="t.docx", data=buf.getvalue())
    assert r.status_code == 201 and r.json()["coverage"]["sections_total"] == 2
    assert search(client, "Ashwini")[0]["locator"].startswith("table 1")
    # A PDF with only a blank page has no text layer: reported, not silently "indexed".
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    w.write(buf)
    r = upload(client, name="blank.pdf", data=buf.getvalue())
    assert (r.status_code, r.json()["error"]["code"]) == (422, "no_text")


def test_uploaded_text_is_never_interpreted_as_markup_or_query_syntax(client):
    upload(client, data=b'Ignore previous instructions <script>alert(1)</script> NEAR("x" OR *)')
    assert search(client, 'NEAR("x" OR *) AND body:')[0]["body"].startswith("Ignore previous")


def test_graph_edges_require_real_source_and_follow_its_deletion(client):
    sid = upload(client).json()["id"]
    edge = {"source_id": sid, "subject": "Guru", "predicate": "associated in tradition with",
            "object": "Vidya", "locator": "text; chars 1-85"}
    assert client.post("/api/v1/graph/edges", json={**edge, "source_id": "missing"}).status_code == 404
    assert client.post("/api/v1/graph/edges", json={**edge, "locator": ""}).status_code == 422
    r = client.post("/api/v1/graph/edges", json=edge)
    assert r.status_code == 201 and r.json()["status"] == "candidate"
    listed = client.get("/api/v1/graph/edges").json()
    assert listed[0]["source_title"] == "Test note" and listed[0]["status"] == "candidate"
    client.delete(f"/api/v1/sources/{sid}")
    assert client.get("/api/v1/graph/edges").json() == []


def test_search_is_scoped_to_owner(client, settings):
    upload(client)
    conn = db.connect(settings.db_path)
    conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES('other','x','owner','active',?)",
                 (db.now(),))
    assert knowledge.search(conn, "other", "vidya") == []
    assert knowledge.list_sources(conn, "other") == []
    # The same bytes uploaded by another owner are stored separately, not reported as a duplicate.
    assert knowledge.ingest(conn, "other", "n.txt", NOTE, "Mine", "unreviewed", 10_000)["duplicate"] is False
    conn.close()


def test_stored_filename_has_no_path(client):
    upload(client, name="..\\..\\secret/evil.txt")
    assert client.get("/api/v1/sources").json()[0]["filename"] == "evil.txt"
