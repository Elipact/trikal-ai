"""Knowledge Studio: extract -> chunk -> keyword index, with versioned sources.

Supported: UTF-8 TXT/MD/CSV/TSV/JSON/XML/YAML/SRT/VTT, HTML, text PDF, DOCX, EPUB.
No OCR, no semantic embeddings. Uploaded and fetched text is data to be
searched and cited; it is never treated as instructions.

Search covers only the latest version of each source. Earlier versions keep
their chunks (history is not destroyed) but are not returned by search.
"""
from __future__ import annotations

import hashlib
import html.parser
import io
import json
import pathlib
import re
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

from core import db
from core.errors import ApiError, invalid, not_found

TEXT_SUFFIXES = {".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".yaml", ".yml", ".srt", ".vtt"}
HTML_SUFFIXES = {".html", ".htm"}
FEED_SUFFIXES = {".rss", ".atom"}
MAX_FEED_ITEMS = 2000
ISOLATED_SUFFIXES = {".pdf", ".docx", ".epub", ".xlsx", ".pptx", ".zip"}  # parsed in a separate, time-limited process
MAX_EPUB_PART_BYTES = 20_000_000
SUPPORTED = sorted(TEXT_SUFFIXES | HTML_SUFFIXES | ISOLATED_SUFFIXES | FEED_SUFFIXES)
CLASSIFICATIONS = ("unreviewed", "classical text", "commentary", "research paper",
                   "expert lecture", "user note")
CHUNK_CHARS, CHUNK_STEP = 1200, 1000
MAX_PDF_PAGES = 2000
MAX_DOCX_EXPANDED = 40_000_000
MAX_DOCX_ENTRIES = 5000
PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]


class _HTMLText(html.parser.HTMLParser):
    """Visible text of an HTML page. Scripts, styles and templates are dropped, never run."""
    SKIP = {"script", "style", "noscript", "template", "svg", "head"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
             "blockquote", "pre", "table", "ul", "ol", "dt", "dd"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.depth:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    parser = _HTMLText()
    parser.feed(markup)
    parser.close()
    text = re.sub(r"[ \t\r\f\v]+", " ", "".join(parser.parts))
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise invalid("Text is not valid UTF-8", "file", "encoding") from exc


def _xml(data: bytes, kind: str = "EPUB"):
    import xml.etree.ElementTree as ET
    if b"<!ENTITY" in data or b"<!DOCTYPE" in data[:2000] and b"[" in data[:2000]:
        raise invalid(f"{kind} XML declares entities; refused", "file", "corrupt")
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise invalid(f"{kind} XML could not be read", "file", "corrupt") from exc


def _epub_sections(data: bytes) -> list[tuple[str, str]]:
    """Text of an EPUB's reading order (spine). Only XHTML/HTML parts listed in the package are read;
    nothing is written to disk and no path from the archive is trusted."""
    import posixpath
    from services.book_hunter.files import Rejected, check_epub_archive
    try:
        check_epub_archive(data)
    except Rejected as exc:
        raise invalid(exc.message, "file", "corrupt" if exc.code == "corrupt" else "unsafe_archive") from exc
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = set(z.namelist())

        def read(name: str) -> bytes:
            if name not in names:
                raise invalid(f"EPUB part {name[:80]} is missing", "file", "corrupt")
            if z.getinfo(name).file_size > MAX_EPUB_PART_BYTES:
                raise invalid("An EPUB part is too large", "file", "too_large")
            return z.read(name)

        container = _xml(read("META-INF/container.xml"))
        rootfile = next((e.get("full-path") for e in container.iter() if e.tag.endswith("rootfile")), None)
        if not rootfile:
            raise invalid("EPUB has no package file", "file", "corrupt")
        opf = _xml(read(rootfile))
        base = posixpath.dirname(rootfile)
        manifest = {e.get("id"): (e.get("href") or "", e.get("media-type") or "")
                    for e in opf.iter() if e.tag.endswith("}item") or e.tag == "item"}
        spine = [e.get("idref") for e in opf.iter() if e.tag.endswith("itemref") or e.tag == "itemref"]
        sections: list[tuple[str, str]] = []
        for n, idref in enumerate(spine, 1):
            href, media = manifest.get(idref, ("", ""))
            if not href or "html" not in media:
                continue
            path = posixpath.normpath(posixpath.join(base, urllib_unquote(href.split("#")[0])))
            if path.startswith("../") or path.startswith("/"):
                continue
            markup = read(path).decode("utf-8", "replace")
            heading = re.search(r"<h[1-3][^>]*>(.*?)</h[1-3]>", markup, re.S | re.I)
            label = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", heading.group(1))).strip() if heading else ""
            label = html.unescape(label)[:80] or posixpath.basename(path)[:80]
            text = html_to_text(markup)
            if text.strip():
                sections.append((f"part {n}: {label}", text))
        if not sections:
            raise invalid("No readable text was found in this EPUB", "file", "no_text")
        return sections


MAX_OFFICE_CELLS = 500_000
_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


class _Office:
    """A size-checked Office Open XML package (XLSX/PPTX): parts are read in memory, never extracted to disk,
    and relationship targets are resolved inside the package only."""

    def __init__(self, data: bytes, kind: str):
        import posixpath
        self.kind, self.pp = kind, posixpath
        try:
            self.z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise invalid(f"File does not look like a {kind}", "file", "content_mismatch") from exc
        infos = self.z.infolist()
        if len(infos) > MAX_DOCX_ENTRIES or sum(i.file_size for i in infos) > MAX_DOCX_EXPANDED:
            raise invalid(f"{kind} expands to too much data", "file", "too_large")
        self.names = set(self.z.namelist())

    def xml(self, name: str):
        if name not in self.names:
            raise invalid(f"{self.kind} part {name[:80]} is missing", "file", "corrupt")
        return _xml(self.z.read(name), self.kind)

    def rels(self, part: str) -> dict[str, tuple[str, str]]:
        """{relationship id: (target part path, type)} for one part."""
        d, f = self.pp.split(part)
        name = self.pp.join(d, "_rels", f + ".rels")
        if name not in self.names:
            return {}
        out = {}
        for e in self.xml(name).iter():
            if e.tag.endswith("Relationship") and e.get("TargetMode") != "External":
                target = self.pp.normpath(self.pp.join(d, e.get("Target") or ""))
                if not target.startswith(("../", "/")):
                    out[e.get("Id")] = (target, e.get("Type") or "")
        return out


def _col_index(ref: str) -> int:
    n = 0
    for ch in ref:
        if not ch.isalpha():
            break
        n = n * 26 + ord(ch.upper()) - 64
    return n - 1


def _xlsx_sections(data: bytes) -> list[tuple[str, str]]:
    """One section per worksheet, rows as 'a | b | c'. Formulas give their saved result, as Excel last
    calculated it; nothing is recalculated."""
    pkg = _Office(data, "XLSX")
    wb_rels = pkg.rels("xl/workbook.xml")
    shared: list[str] = []
    ss = next((t for t, ty in wb_rels.values() if ty.endswith("/sharedStrings")), None)
    if ss:
        for si in pkg.xml(ss):
            shared.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")))
    sections, cells = [], 0
    for sh in (e for e in pkg.xml("xl/workbook.xml").iter() if e.tag.endswith("}sheet")):
        target = wb_rels.get(sh.get(_REL_NS), ("", ""))[0]
        if not target or target not in pkg.names:
            continue
        rows = []
        for row in (e for e in pkg.xml(target).iter() if e.tag.endswith("}row")):
            values: dict[int, str] = {}
            for c in (e for e in row if e.tag.endswith("}c")):
                cells += 1
                if cells > MAX_OFFICE_CELLS:
                    raise invalid(f"XLSX has more than {MAX_OFFICE_CELLS} cells", "file", "too_large")
                kind = c.get("t", "n")
                v = next((e.text for e in c if e.tag.endswith("}v")), None)
                if kind == "s" and v is not None:
                    try:
                        text = shared[int(v)]
                    except (ValueError, IndexError):
                        text = ""
                elif kind == "inlineStr":
                    text = "".join(t.text or "" for t in c.iter() if t.tag.endswith("}t"))
                elif kind == "b":
                    text = {"1": "TRUE", "0": "FALSE"}.get(v or "", "")
                else:
                    text = v or ""
                if text.strip():
                    values[_col_index(c.get("r") or "") if c.get("r") else len(values)] = text.strip()
            if values:
                rows.append(" | ".join(values.get(i, "") for i in range(max(values) + 1)))
        if rows:
            sections.append((f"sheet: {(sh.get('name') or '')[:80]}", "\n".join(rows)))
    if not sections:
        raise invalid("No readable text was found in this XLSX", "file", "no_text")
    return sections


def _pptx_sections(data: bytes) -> list[tuple[str, str]]:
    """One section per slide in presentation order, with the speaker notes after the slide text."""
    pkg = _Office(data, "PPTX")
    pres_rels = pkg.rels("ppt/presentation.xml")
    sections = []

    def paragraphs(root) -> list[str]:
        out = []
        for para in (e for e in root.iter() if e.tag.endswith("}p") and "drawingml" in e.tag):
            line = "".join(t.text or "" for t in para.iter() if t.tag.endswith("}t")).strip()
            if line:
                out.append(line)
        return out

    slide_ids = [e for e in pkg.xml("ppt/presentation.xml").iter() if e.tag.endswith("}sldId")]
    for n, sid in enumerate(slide_ids, 1):
        target = pres_rels.get(sid.get(_REL_NS), ("", ""))[0]
        if not target or target not in pkg.names:
            continue
        lines = paragraphs(pkg.xml(target))
        notes = next((t for t, ty in pkg.rels(target).values() if ty.endswith("/notesSlide")), None)
        if notes and notes in pkg.names:
            said = [x for x in paragraphs(pkg.xml(notes)) if not x.isdigit()]   # drop the slide-number field
            if said:
                lines += ["Notes:"] + said
        if lines:
            sections.append((f"slide {n}", "\n".join(lines)))
    if not sections:
        raise invalid("No readable text was found in this PPTX", "file", "no_text")
    return sections


ZIP_MAX_ENTRIES = 500
ZIP_MAX_EXPANDED = 300_000_000
ZIP_MAX_MEMBER = 100_000_000
ZIP_MAX_RATIO = 200


def _zip_sections(data: bytes) -> list[tuple[str, str]]:
    """Documents inside a ZIP, each read by its own format's reader. Nothing is written to disk. Archives inside
    the archive, audio/video, encrypted members and unknown formats are not read; they are listed in a final
    section so the owner can see what was left out. A member that fails to parse does not stop the others."""
    if not data.startswith(b"PK\x03\x04"):
        raise invalid("File does not look like a ZIP archive", "file", "content_mismatch")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise invalid("The ZIP archive is corrupt", "file", "corrupt") from exc
    with z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > ZIP_MAX_ENTRIES:
            raise invalid(f"The ZIP has more than {ZIP_MAX_ENTRIES} files", "file", "too_large")
        if sum(i.file_size for i in infos) > ZIP_MAX_EXPANDED:
            raise invalid("The ZIP expands to too much data", "file", "too_large")
        for i in infos:
            n = i.filename.replace("\\", "/")
            if n.startswith("/") or ".." in n.split("/") or ":" in n:
                raise invalid("The ZIP contains an unsafe file path", "file", "unsafe_archive")
            if i.file_size > 1_000_000 and i.file_size / max(i.compress_size, 1) > ZIP_MAX_RATIO:
                raise invalid("The ZIP contains a suspiciously compressed file", "file", "unsafe_archive")
        sections, left_out = [], []
        for i in sorted(infos, key=lambda i: i.filename):
            name = i.filename.replace("\\", "/")
            base = name.rsplit("/", 1)[-1]
            if name.startswith("__MACOSX/") or base.startswith("."):
                continue
            suffix = pathlib.PurePosixPath(base).suffix.lower()
            if suffix not in SUPPORTED or suffix == ".zip":
                left_out.append(f"{name}: not read ({'archive inside an archive' if suffix == '.zip' else 'format not supported'})")
                continue
            if i.flag_bits & 0x1:
                left_out.append(f"{name}: not read (encrypted)")
                continue
            if i.file_size > ZIP_MAX_MEMBER:
                left_out.append(f"{name}: not read (larger than {ZIP_MAX_MEMBER // 1_000_000} MB)")
                continue
            try:
                parts = extract(base, z.read(i))
            except ApiError as exc:
                left_out.append(f"{name}: not read ({exc.message})")
                continue
            except Exception as exc:          # one bad member must not stop the rest
                left_out.append(f"{name}: not read (parser failed: {type(exc).__name__})")
                continue
            sections += [(f"{name[:120]} › {loc}", text) for loc, text in parts]
        if not any(text.strip() for _, text in sections):
            raise invalid("No readable document was found in this ZIP" + (": " + "; ".join(left_out[:5]) if left_out else ""),
                          "file", "no_text")
        if left_out:
            sections.append(("archive: files not read", "\n".join(left_out)))
        return sections


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def is_feed(data: bytes) -> bool:
    head = data[:3000].lstrip(b"\xef\xbb\xbf \t\r\n")
    m = re.search(rb"<(?![?!])([A-Za-z_][\w:.-]*)", head)
    return bool(m) and m.group(1).split(b":")[-1].lower() in (b"rss", b"feed", b"rdf")


def _feed_sections(data: bytes) -> list[tuple[str, str]]:
    """RSS 2.0, RSS 1.0 (RDF) and Atom: one section per item with its title, date, link and summary or content as
    text. Links are recorded, never fetched. Entity declarations are refused."""
    root = _xml(data, "Feed")
    kind = _local(root.tag)
    if kind not in ("rss", "feed", "rdf"):
        raise invalid("The XML is not an RSS or Atom feed", "file", "content_mismatch")
    items = [e for e in root.iter() if _local(e.tag) in ("item", "entry")]
    if len(items) > MAX_FEED_ITEMS:
        raise invalid(f"The feed has more than {MAX_FEED_ITEMS} items", "file", "too_large")

    def child(e, *names):
        for c in e:
            if _local(c.tag) in names:
                return c
        return None

    def text_of(c) -> str:
        if c is None:
            return ""
        raw = "".join(c.itertext()).strip()
        return html_to_text(raw) if "<" in raw else raw

    sections = []
    channel = child(root, "channel") if kind != "feed" else root
    if channel is not None:
        about = [x for x in (text_of(child(channel, "title")), text_of(child(channel, "description", "subtitle"))) if x]
        if about:
            sections.append(("feed", "\n".join(about)))
    for n, it in enumerate(items, 1):
        title = text_of(child(it, "title"))
        when = text_of(child(it, "pubdate", "published", "updated", "date"))
        link_el = child(it, "link")
        link = ((link_el.get("href") or link_el.text or "").strip() if link_el is not None else "")
        body = text_of(child(it, "content", "encoded")) or text_of(child(it, "description", "summary"))
        lines = [x for x in (title, when, ("Link: " + link) if link else "", body) if x]
        if lines:
            sections.append((f"item {n}: {title[:80] or '(no title)'}", "\n".join(lines)))
    if not any(loc.startswith("item") for loc, _ in sections):
        raise invalid("The feed has no items", "file", "no_text")
    return sections


def urllib_unquote(s: str) -> str:
    import urllib.parse
    return urllib.parse.unquote(s)


def extract(filename: str, data: bytes) -> list[tuple[str, str]]:
    """Return [(locator, text)] sections, parsing in this process."""
    suffix = pathlib.PurePath(filename).suffix.lower()
    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise invalid("File does not look like a PDF", "file", "content_mismatch")
        from pypdf import PdfReader
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise invalid("Encrypted PDFs are not supported", "file", "encrypted")
            if len(reader.pages) > MAX_PDF_PAGES:
                raise invalid(f"PDF has more than {MAX_PDF_PAGES} pages", "file", "too_large")
            return [(f"page {i + 1}", p.extract_text() or "") for i, p in enumerate(reader.pages)]
        except ApiError:
            raise
        except Exception as exc:  # pypdf raises many types on malformed files
            raise invalid(f"PDF could not be parsed ({type(exc).__name__})", "file", "corrupt") from exc
    if suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                infos = z.infolist()
                if len(infos) > MAX_DOCX_ENTRIES or sum(i.file_size for i in infos) > MAX_DOCX_EXPANDED:
                    raise invalid("DOCX expands to too much data", "file", "too_large")
            from docx import Document
            doc = Document(io.BytesIO(data))
        except ApiError:
            raise
        except Exception as exc:
            raise invalid(f"DOCX could not be parsed ({type(exc).__name__})", "file", "corrupt") from exc
        sections = [("paragraphs", "\n".join(p.text for p in doc.paragraphs))]
        for i, t in enumerate(doc.tables):
            sections.append((f"table {i + 1}",
                             "\n".join(" | ".join(c.text for c in r.cells) for r in t.rows)))
        return sections
    if suffix == ".epub":
        return _epub_sections(data)
    if suffix == ".xlsx":
        return _xlsx_sections(data)
    if suffix == ".pptx":
        return _pptx_sections(data)
    if suffix == ".zip":
        return _zip_sections(data)
    if suffix in FEED_SUFFIXES or (suffix == ".xml" and is_feed(data)):
        return _feed_sections(data)
    if suffix in HTML_SUFFIXES:
        return [("page text", html_to_text(_decode(data)))]
    if suffix in TEXT_SUFFIXES:
        return [("text", _decode(data))]
    raise invalid(f"Unsupported format {suffix or '(none)'}; supported: {', '.join(SUPPORTED)}",
                  "file", "unsupported_format")


def extract_isolated(filename: str, data: bytes, timeout: float = 60.0,
                     media_enabled: bool = False) -> list[tuple[str, str]]:
    """Like ``extract`` but PDF/DOCX are parsed in a child process with a time limit, so a
    crafted file that crashes or hangs the parser cannot take the server down. Audio and video
    go to ffmpeg (another process) when media handling is switched on."""
    suffix = pathlib.PurePath(filename).suffix.lower()
    from services import media
    if suffix in media.MEDIA_SUFFIXES:
        if not media_enabled:
            raise invalid("Audio and video files are switched off. Set ENABLE_MEDIA=true and restart the server "
                          "(needs ffmpeg; spoken words are not transcribed, only embedded subtitles and tags are read)",
                          "file", "media_disabled")
        return media.extract(filename, data, timeout)
    if suffix not in ISOLATED_SUFFIXES:
        return extract(filename, data)
    with tempfile.TemporaryDirectory(prefix="trikal-parse-") as tmp:
        path = pathlib.Path(tmp) / ("input" + suffix)
        path.write_bytes(data)
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "services.extract_worker", str(path), "input" + suffix],
                cwd=PROJECT_ROOT, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise invalid(f"Parsing took longer than {timeout:g} seconds and was stopped",
                          "file", "parser_timeout") from exc
    try:
        out = json.loads(proc.stdout.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise invalid("The parser process failed on this file", "file", "corrupt") from exc
    if "error" in out:
        raise invalid(out["error"]["message"], "file", out["error"]["code"])
    return [(loc, text) for loc, text in out["sections"]]


def chunk(sections: list[tuple[str, str]]) -> tuple[list[tuple[str, str]], dict]:
    chunks, empty, chars = [], [], 0
    for loc, body in sections:
        if not body.strip():
            empty.append(loc)
            continue
        chars += len(body)
        for start in range(0, len(body), CHUNK_STEP):
            end = min(start + CHUNK_CHARS, len(body))
            chunks.append((f"{loc}; chars {start + 1}-{end}", body[start:end]))
            if end == len(body):
                break
    coverage = {"sections_total": len(sections), "sections_with_text": len(sections) - len(empty),
                "empty_sections": empty, "characters_extracted": chars, "chunks": len(chunks),
                "ocr": "not implemented"}
    return chunks, coverage


def validate_metadata(title: str, classification: str) -> None:
    if classification not in CLASSIFICATIONS:
        raise invalid(f"classification must be one of {CLASSIFICATIONS}", "classification")
    if not title.strip() or len(title) > 300:
        raise invalid("title must be 1-300 characters", "title")


def validate_size(data: bytes, max_bytes: int) -> None:
    if len(data) > max_bytes:
        raise ApiError(413, "too_large", f"Maximum upload is {max_bytes} bytes", field="file")
    if not data:
        raise invalid("File is empty", "file", "empty")


def safe_filename(filename: str) -> str:
    return pathlib.PurePath(filename.replace("\\", "/")).name[:200]


def store(conn: sqlite3.Connection, owner_id: str, *, title: str, classification: str, filename: str,
          digest: str, byte_length: int | None, chunks: list[tuple[str, str]], coverage: dict,
          target_source_id: str | None = None, origin_url: str | None = None,
          object_id: str | None = None) -> dict:
    """Persist extracted chunks as a new source, or as the next version of an existing one."""
    existing = db.one(conn, "SELECT source_id FROM source_versions WHERE owner_id=? AND sha256=?",
                      (owner_id, digest))
    if existing:
        return {"id": existing["source_id"], "duplicate": True}
    if not chunks:
        raise invalid("No text could be extracted (scanned documents need OCR, which is not implemented)",
                      "file", "no_text")
    vid, ts = db.new_id(), db.now()
    suffix = pathlib.PurePath(filename).suffix.lower().lstrip(".")
    if target_source_id:
        if not db.one(conn, "SELECT 1 AS x FROM sources WHERE id=? AND owner_id=?",
                      (target_source_id, owner_id)):
            raise not_found("Source")
        sid = target_source_id
        version_no = conn.execute("SELECT MAX(version_no)+1 FROM source_versions WHERE source_id=?",
                                  (sid,)).fetchone()[0]
        conn.execute("UPDATE sources SET source_type=? WHERE id=?", (suffix, sid))
    else:
        sid, version_no = db.new_id(), 1
        conn.execute("INSERT INTO sources(id,owner_id,title,source_type,classification,created_at,origin_url) "
                     "VALUES(?,?,?,?,?,?,?)",
                     (sid, owner_id, title.strip(), suffix, classification, ts, origin_url))
    conn.execute("INSERT INTO source_versions(id,source_id,owner_id,version_no,sha256,filename,"
                 "byte_length,coverage,created_at,object_id,raw_object_retained) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                 (vid, sid, owner_id, version_no, digest, filename, byte_length, json.dumps(coverage), ts,
                  object_id, int(object_id is not None)))
    conn.executemany("INSERT INTO chunks(source_version_id,locator,body) VALUES(?,?,?)",
                     [(vid, loc, body) for loc, body in chunks])
    indexed = conn.execute(
        "SELECT COUNT(*) FROM chunk_fts WHERE rowid IN (SELECT id FROM chunks WHERE source_version_id=?)",
        (vid,)).fetchone()[0]
    if indexed != len(chunks):  # never report success while the index silently disagrees
        raise ApiError(500, "index_inconsistent", "Keyword index does not match stored chunks")
    from . import retrieval  # local import: retrieval imports this module
    if retrieval.index_version(conn, vid) != len(chunks):
        raise ApiError(500, "index_inconsistent", "Vector index does not match stored chunks")
    db.audit(conn, owner_id, "source.ingest", "source", sid,
             {"chunks": len(chunks), "type": suffix, "version_no": version_no})
    return {"id": sid, "version_id": vid, "version_no": version_no, "duplicate": False, "sha256": digest,
            "coverage": coverage, "status": "indexed; content is not fact-checked or reviewed",
            "raw_file_retained": object_id is not None}


def ingest(conn: sqlite3.Connection, owner_id: str, filename: str, data: bytes, title: str,
           classification: str, max_bytes: int) -> dict:
    """Direct in-process ingestion (no job record). The HTTP API uses services.ingestion instead."""
    validate_metadata(title, classification)
    validate_size(data, max_bytes)
    name = safe_filename(filename)
    chunks, coverage = chunk(extract(name, data))
    return store(conn, owner_id, title=title, classification=classification, filename=name,
                 digest=hashlib.sha256(data).hexdigest(), byte_length=len(data),
                 chunks=chunks, coverage=coverage)


_LATEST = "v.version_no=(SELECT MAX(version_no) FROM source_versions WHERE source_id=s.id)"


_SOURCE_LIST_SQL = f"""
        SELECT s.id, s.title, s.source_type, s.classification, s.review_state, s.created_at, s.origin_url, s.metadata,
               v.version_no AS latest_version, v.filename, v.sha256, v.byte_length, v.coverage,
               v.raw_object_retained
        FROM sources s JOIN source_versions v ON v.source_id=s.id
        WHERE s.owner_id=? AND {_LATEST}"""


def _source_row(s: dict) -> dict:
    s["metadata"] = json.loads(s.get("metadata") or "{}")
    s["coverage"] = json.loads(s["coverage"])
    s["raw_object_retained"] = bool(s["raw_object_retained"])
    return s


def list_sources(conn: sqlite3.Connection, owner_id: str) -> list[dict]:
    return [_source_row(s) for s in db.rows(conn, _SOURCE_LIST_SQL + " ORDER BY s.created_at DESC", (owner_id,))]


def page_sources(conn: sqlite3.Connection, owner_id: str, page_size: int, cursor: str | None) -> dict:
    from core import paging
    out = paging.page(conn, _SOURCE_LIST_SQL, (owner_id,), "s.created_at", "s.id", page_size, cursor)
    out["items"] = [_source_row(s) for s in out["items"]]
    return out


def get_source(conn: sqlite3.Connection, owner_id: str, source_id: str) -> dict:
    s = db.one(conn, "SELECT id, title, source_type, classification, review_state, created_at, origin_url "
                     "FROM sources WHERE id=? AND owner_id=?", (source_id, owner_id))
    if not s:
        raise not_found("Source")
    s["versions"] = db.rows(conn, """
        SELECT v.id AS version_id, v.version_no, v.sha256, v.filename, v.byte_length, v.coverage,
               v.raw_object_retained, v.created_at,
               (SELECT COUNT(*) FROM chunks c WHERE c.source_version_id=v.id) AS chunks
        FROM source_versions v WHERE v.source_id=? ORDER BY v.version_no DESC""", (source_id,))
    for v in s["versions"]:
        v["coverage"] = json.loads(v["coverage"])
        v["raw_object_retained"] = bool(v["raw_object_retained"])
        v["searchable"] = v["version_no"] == s["versions"][0]["version_no"]
    return s


def delete_source(conn: sqlite3.Connection, owner_id: str, source_id: str) -> dict:
    if not db.one(conn, "SELECT 1 AS x FROM sources WHERE id=? AND owner_id=?", (source_id, owner_id)):
        raise not_found("Source")
    object_ids = [r[0] for r in conn.execute(
        "SELECT object_id FROM source_versions WHERE source_id=? AND object_id IS NOT NULL", (source_id,))]
    conn.execute("DELETE FROM sources WHERE id=?", (source_id,))
    db.audit(conn, owner_id, "source.delete", "source", source_id)
    return {"deleted": source_id, "object_ids": object_ids}


def search(conn: sqlite3.Connection, owner_id: str, q: str, limit: int = 12) -> list[dict]:
    """Keyword (BM25) search over the latest version of the owner's sources. Lower rank = better."""
    tokens = re.findall(r"[^\W_]+", q, flags=re.UNICODE)[:20]
    if not tokens:
        return []
    query = " OR ".join('"' + t + '"' for t in tokens)
    return db.rows(conn, f"""
        SELECT c.id AS chunk_id, s.id AS source_id, s.title, s.classification, s.review_state,
               v.version_no, c.locator, c.body, bm25(chunk_fts) AS rank
        FROM chunk_fts JOIN chunks c ON c.id=chunk_fts.rowid
        JOIN source_versions v ON v.id=c.source_version_id
        JOIN sources s ON s.id=v.source_id
        WHERE chunk_fts MATCH ? AND s.owner_id=? AND {_LATEST} ORDER BY rank LIMIT ?""",
                   (query, owner_id, max(1, min(limit, 50))))


METADATA_FIELDS = {"subject": 40, "author": 200, "translator": 200, "edition": 200, "year": 20, "language": 60, "tradition": 100,
                   "notes": 2000}


def set_metadata(conn: sqlite3.Connection, owner_id: str, source_id: str, meta: dict) -> dict:
    """Book details the owner enters (author, edition, language, tradition...). Only these keys, as text."""
    if not db.one(conn, "SELECT 1 AS x FROM sources WHERE id=? AND owner_id=?", (source_id, owner_id)):
        raise not_found("Source")
    clean = {}
    for k, v in meta.items():
        if k not in METADATA_FIELDS:
            raise invalid(f"unknown field {k!r}; allowed: {sorted(METADATA_FIELDS)}", k)
        if v is None or str(v).strip() == "":
            continue
        if k == "subject":
            from services.ai_gateway import SUBJECTS
            if v not in SUBJECTS:
                raise invalid(f"subject must be one of {sorted(SUBJECTS)}", k)
        if len(str(v)) > METADATA_FIELDS[k]:
            raise invalid(f"{k} is longer than {METADATA_FIELDS[k]} characters", k)
        clean[k] = str(v).strip()
    conn.execute("UPDATE sources SET metadata=? WHERE id=?", (json.dumps(clean, ensure_ascii=False), source_id))
    db.audit(conn, owner_id, "source.metadata", "source", source_id, {"fields": sorted(clean)})
    return {"id": source_id, "metadata": clean}
