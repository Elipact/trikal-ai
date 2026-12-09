"""Text from scanned pages and photos, with the Tesseract OCR engine (owner approved, 2026-12-09).

- A PDF page whose embedded text is (nearly) empty is rendered to an image with pypdfium2 and read
  by Tesseract. Pages that already have text are not touched.
- Uploaded images (PNG, JPEG, TIFF, BMP, WebP) are read directly.
- Languages: Hindi, Sanskrit and English when installed (`hin+san+eng`), otherwise whatever is.
- Tesseract runs as a separate program for each page, with a time limit, no shell and a private
  temporary folder. Only files whose first bytes match a known image format are passed to it.
- OCR is never exact, especially for Sanskrit and old prints: the coverage report says which pages
  were read by OCR so the text can be checked against the book.
"""
from __future__ import annotations

import io
import os
import pathlib
import shutil
import subprocess
import tempfile
from functools import lru_cache

from core.errors import ApiError, invalid

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
PREFERRED = ["hin", "san", "eng"]
MIN_PAGE_CHARS = 20               # a PDF page with less text than this is treated as a scan
RENDER_DPI = 300
PAGE_TIMEOUT = 180.0
WINDOWS_PATHS = [r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                 os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe")]


def tessdata_dir() -> pathlib.Path | None:
    """Extra language files (e.g. hin, san) kept with the project data, if any were downloaded."""
    d = pathlib.Path(os.environ.get("TRIKAL_TESSDATA") or PROJECT_ROOT / "data" / "tessdata")
    return d if d.is_dir() and any(d.glob("*.traineddata")) else None


def tesseract() -> str | None:
    found = shutil.which("tesseract")
    if found:
        return found
    return next((p for p in WINDOWS_PATHS if os.path.isfile(p)), None)


def _base_args() -> list[str]:
    d = tessdata_dir()
    return ["--tessdata-dir", str(d)] if d else []


@lru_cache(maxsize=4)
def _languages(exe: str, extra: str) -> tuple[str, ...]:
    try:
        out = subprocess.run([exe, "--list-langs", *_base_args()], capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return ()
    lines = out.stdout.decode("utf-8", "replace").splitlines()
    return tuple(sorted(x.strip() for x in lines[1:] if x.strip() and x.strip() != "osd"))


def languages() -> list[str]:
    exe = tesseract()
    return list(_languages(exe, str(tessdata_dir()))) if exe else []


def available() -> bool:
    return bool(tesseract() and languages())


def lang_arg() -> str:
    have = languages()
    chosen = [x for x in PREFERRED if x in have] or have[:1]
    return "+".join(chosen)


def _looks_like_image(data: bytes) -> bool:
    head = data[:12]
    return (head.startswith(b"\x89PNG\r\n\x1a\n") or head.startswith(b"\xff\xd8\xff") or head[:4] in (b"II*\x00", b"MM\x00*")
            or head.startswith(b"BM") or (head[:4] == b"RIFF" and data[8:12] == b"WEBP"))


def _read_png(png: bytes, timeout: float = PAGE_TIMEOUT) -> str:
    exe = tesseract()
    if not exe:
        raise invalid("OCR is not installed on this server", "file", "ocr_missing")
    with tempfile.TemporaryDirectory(prefix="trikal-ocr-") as tmp:
        img = pathlib.Path(tmp) / "page.png"
        img.write_bytes(png)
        try:
            out = subprocess.run([exe, str(img), "stdout", "-l", lang_arg(), *_base_args()],
                                 capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired as exc:
            raise invalid(f"OCR of one page took longer than {timeout:g} seconds", "file", "ocr_timeout") from exc
    return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else ""


def read_image(data: bytes) -> str:
    if not _looks_like_image(data):
        raise invalid("The file does not look like a PNG, JPEG, TIFF, BMP or WebP image", "file", "content_mismatch")
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > 80_000_000:
                raise invalid("The image is too large to read", "file", "too_large")
            buf = io.BytesIO()
            im.convert("RGB").save(buf, format="PNG")
    except ApiError:
        raise
    except Exception as exc:
        raise invalid(f"The image could not be opened ({type(exc).__name__})", "file", "corrupt") from exc
    return _read_png(buf.getvalue())


def scanned_pages(sections: list[tuple[str, str]]) -> list[int]:
    out = []
    for loc, text in sections:
        if loc.startswith("page ") and loc[5:].isdigit() and len((text or "").strip()) < MIN_PAGE_CHARS:
            out.append(int(loc[5:]))
    return out


def read_pdf_pages(data: bytes, pages: list[int]) -> dict[int, str]:
    """1-based page numbers -> OCR text."""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(data)
    try:
        out = {}
        for n in pages:
            if not 1 <= n <= len(pdf):
                continue
            bitmap = pdf[n - 1].render(scale=RENDER_DPI / 72)
            buf = io.BytesIO()
            bitmap.to_pil().convert("L").save(buf, format="PNG")
            out[n] = _read_png(buf.getvalue())
        return out
    finally:
        pdf.close()
