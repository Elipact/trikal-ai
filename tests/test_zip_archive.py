"""ZIP archives of documents: each member is read by its own format's reader; what is left out is listed; unsafe or
oversized archives are refused; one broken member does not stop the others."""
import io
import zipfile

import pytest

from core.errors import ApiError
from services import knowledge as K
from tests.test_office_formats import xlsx


def zipped(members: dict, compression=zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_members_are_read_with_their_own_readers_and_left_out_files_listed():
    data = zipped({
        "notes/shani.txt": "Shani rules Makara and Kumbha.",
        "notes/page.html": "<html><body><h1>Guru</h1><script>x()</script><p>Guru rules Dhanu.</p></body></html>",
        "tables/chart.xlsx": xlsx(),
        "inner.zip": zipped({"a.txt": "hidden"}),
        "photo.jpg": b"\xff\xd8\xff",
        "broken.pdf": b"%PDF-1.4 not really a pdf",
        "__MACOSX/._shani.txt": b"junk",
        "notes/": b"",
    })
    out = dict(K.extract("bundle.zip", data))
    assert out["notes/shani.txt › text"] == "Shani rules Makara and Kumbha."
    assert "Guru rules Dhanu." in out["notes/page.html › page text"] and "x()" not in out["notes/page.html › page text"]
    assert out["tables/chart.xlsx › sheet: Grahas"].startswith("Graha | Rashi | Degree")
    left = out["archive: files not read"].splitlines()
    assert "inner.zip: not read (archive inside an archive)" in left
    assert "photo.jpg: not read (format not supported)" in left
    assert any(x.startswith("broken.pdf: not read (") for x in left)
    assert not any("__MACOSX" in k or "__MACOSX" in v for k, v in out.items())


def test_zip_goes_through_the_isolated_parser():
    assert ".zip" in K.ISOLATED_SUFFIXES and ".zip" in K.SUPPORTED
    secs = K.extract_isolated("bundle.zip", zipped({"a.txt": "Rahu and Ketu"}))
    assert secs == [("a.txt › text", "Rahu and Ketu")]


@pytest.mark.parametrize("data,code", [
    (b"not a zip", "content_mismatch"),
    (b"PK\x03\x04garbage", "corrupt"),
    (zipped({"photo.jpg": b"x"}), "no_text"),
    (zipped({"../escape.txt": "x"}), "unsafe_archive"),
    (zipped({"bomb.txt": b"0" * 5_000_000}), "unsafe_archive"),        # ratio far above 200
])
def test_bad_archives_are_refused(data, code):
    with pytest.raises(ApiError) as e:
        K.extract("x.zip", data)
    assert e.value.code == code and e.value.status == 422


def test_entry_and_size_limits(monkeypatch):
    monkeypatch.setattr(K, "ZIP_MAX_ENTRIES", 2)
    with pytest.raises(ApiError) as e:
        K.extract("x.zip", zipped({"a.txt": "a", "b.txt": "b", "c.txt": "c"}))
    assert e.value.code == "too_large"
    monkeypatch.setattr(K, "ZIP_MAX_ENTRIES", 500)
    monkeypatch.setattr(K, "ZIP_MAX_MEMBER", 3)
    out = dict(K.extract("x.zip", zipped({"small.txt": "ok", "big.txt": "too big"}, zipfile.ZIP_STORED)))
    assert out["small.txt › text"] == "ok" and "big.txt: not read (larger than 0 MB)" in out["archive: files not read"]


def test_upload_of_a_zip_becomes_a_searchable_source(client):
    data = zipped({"lesson.txt": "Vimshottari dasha lasts one hundred twenty years."})
    r = client.post("/api/v1/sources", files={"file": ("lesson.zip", data)}, data={"title": "Lesson bundle"})
    assert r.status_code in (200, 201, 202), r.text
    hits = client.get("/api/v1/knowledge/search", params={"q": "Vimshottari hundred twenty"}).json()
    assert "lesson.txt" in str(hits)
