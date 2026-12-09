"""Checks on downloaded bytes before they reach the ingestion pipeline. Fail closed."""
from __future__ import annotations

import io
import zipfile

ALLOWED_TYPES = {
    "pdf": {"application/pdf", "application/octet-stream", "binary/octet-stream", "application/x-pdf"},
    "epub": {"application/epub+zip", "application/zip", "application/octet-stream", "binary/octet-stream"},
    "txt": {"text/plain", "application/octet-stream"},
}
SUFFIX = {"pdf": ".pdf", "epub": ".epub", "txt": ".txt"}
EPUB_MAX_ENTRIES = 5000
EPUB_MAX_EXPANDED = 400_000_000
EPUB_MAX_RATIO = 200  # expanded / compressed, per entry


class Rejected(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def check_epub_archive(data: bytes) -> None:
    """Structure and zip-bomb checks for an EPUB. Raises Rejected."""
    if not data.startswith(b"PK\x03\x04"):
        raise Rejected("bad_signature", "The file is not a ZIP/EPUB container")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            if len(infos) > EPUB_MAX_ENTRIES:
                raise Rejected("epub_too_many_entries", "The EPUB has too many files inside")
            if sum(i.file_size for i in infos) > EPUB_MAX_EXPANDED:
                raise Rejected("epub_too_large", "The EPUB expands to too much data")
            names = set()
            for i in infos:
                n = i.filename
                if n.startswith(("/", "\\")) or ".." in n.replace("\\", "/").split("/") or ":" in n:
                    raise Rejected("epub_unsafe_path", "The EPUB contains an unsafe file path")
                if i.compress_size and i.file_size / max(i.compress_size, 1) > EPUB_MAX_RATIO and i.file_size > 1_000_000:
                    raise Rejected("epub_bomb", "The EPUB contains a suspiciously compressed file")
                names.add(n)
            if "mimetype" not in names or "META-INF/container.xml" not in names:
                raise Rejected("epub_invalid", "The ZIP is not an EPUB (mimetype or container.xml missing)")
            if z.read("mimetype")[:64].strip() != b"application/epub+zip":
                raise Rejected("epub_invalid", "The EPUB mimetype entry is wrong")
    except zipfile.BadZipFile as exc:
        raise Rejected("corrupt", "The EPUB archive is corrupt") from exc


def validate(data: bytes, file_format: str, content_type: str, max_bytes: int) -> None:
    """Size, declared type and file signature. Raises Rejected."""
    fmt = (file_format or "").casefold()
    if fmt not in ALLOWED_TYPES:
        raise Rejected("unsupported_format", "Only PDF, EPUB and TXT files are accepted")
    if not data:
        raise Rejected("empty", "The downloaded file is empty")
    if len(data) > max_bytes:
        raise Rejected("too_large", f"The file is larger than {max_bytes} bytes")
    if content_type and content_type not in ALLOWED_TYPES[fmt]:
        raise Rejected("content_type_mismatch",
                       f"The server sent {content_type}, not a {fmt.upper()} file (often a login or error page)")
    if fmt == "pdf" and not data.startswith(b"%PDF-"):
        raise Rejected("bad_signature", "The file does not start like a PDF")
    if fmt == "epub":
        check_epub_archive(data)
    if fmt == "txt":
        if b"\x00" in data[:65536]:
            raise Rejected("bad_signature", "The text file contains binary data")
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise Rejected("encoding", "The text file is not UTF-8") from exc
