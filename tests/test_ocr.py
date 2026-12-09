"""OCR of scanned PDF pages and images. The "scans" are made here: text drawn on an image, saved as
an image-only PDF. Tests that need Tesseract are skipped where it is not installed."""
import io
import os

import pytest

from services import ocr

FONT = next((f for f in (r"C:\Windows\Fonts\arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf") if os.path.exists(f)), None)
needs_ocr = pytest.mark.skipif(not (ocr.available() and FONT), reason="Tesseract or a font is not installed")


def picture(text: str):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (1700, 400), "white")
    ImageDraw.Draw(im).text((60, 150), text, fill="black", font=ImageFont.truetype(FONT, 56))
    return im


def test_scanned_page_detection_and_image_signatures():
    secs = [("page 1", "Plenty of real embedded text on this page."), ("page 2", "  "), ("page 3", "p.3"), ("table 1", "")]
    assert ocr.scanned_pages(secs) == [2, 3]
    assert ocr._looks_like_image(b"\x89PNG\r\n\x1a\nrest") and ocr._looks_like_image(b"\xff\xd8\xff\xe0")
    assert not ocr._looks_like_image(b"%PDF-1.7") and not ocr._looks_like_image(b"#!/bin/sh")


def test_a_non_image_is_refused_before_tesseract_runs(monkeypatch):
    monkeypatch.setattr(ocr, "_read_png", lambda *a, **k: pytest.fail("tesseract was started"))
    from core.errors import ApiError
    with pytest.raises(ApiError) as e:
        ocr.read_image(b"plain text pretending to be an image")
    assert e.value.code == "content_mismatch"


@needs_ocr
def test_scanned_pdf_is_read_by_ocr_through_the_upload(client):
    buf = io.BytesIO()
    picture("Fictional scan: Surya rules Simha").save(buf, format="PDF")
    r = client.post("/api/v1/sources", files={"file": ("scan.pdf", buf.getvalue())}, data={"title": "Fictional scan"})
    assert r.status_code == 201, r.text
    cov = r.json()["coverage"]
    assert cov["ocr"].startswith("read 1 scanned page") and cov["chunks"] == 1
    hits = client.get("/api/v1/knowledge/search", params={"q": "Simha"}).json()["results"]
    assert hits and "(OCR)" in hits[0]["locator"]


@needs_ocr
def test_image_upload_is_read(client):
    buf = io.BytesIO()
    picture("Fictional note: Chandra rules Karka").save(buf, format="PNG")
    r = client.post("/api/v1/sources", files={"file": ("note.png", buf.getvalue())}, data={"title": "Fictional photo"})
    assert r.status_code == 201, r.text
    hits = client.get("/api/v1/knowledge/search", params={"q": "Karka"}).json()["results"]
    assert hits and hits[0]["locator"].startswith("image (OCR)")
