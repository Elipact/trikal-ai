"""Phase 06 (first slice): audio/video containers through ffmpeg. The media files are generated
here with ffmpeg itself (a one-second tone, an invented subtitle track); nothing is downloaded.
The whole file is skipped when ffmpeg is not installed."""
import subprocess

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from core.config import Settings
from core.errors import ApiError
from services import knowledge, media

pytestmark = pytest.mark.skipif(not media.available(), reason="ffmpeg/ffprobe not installed")

SRT = ("1\n00:00:00,000 --> 00:00:01,000\nInvented subtitle line about a fictional zebra.\n\n"
       "2\n00:00:01,000 --> 00:00:02,000\nSecond invented line.\n")


def make(tmp_path, name, *args):
    out = tmp_path / name
    cmd = [media.tools()["ffmpeg"], "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", *args, str(out)]
    done = subprocess.run(cmd, capture_output=True, timeout=120)
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    return out.read_bytes()


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("media")
    (tmp / "sub.srt").write_text(SRT, encoding="utf-8")
    return {
        "tone.mp3": make(tmp, "tone.mp3", "-metadata", "title=Fictional tone", "-metadata", "artist=Nobody"),
        "tone.wav": make(tmp, "tone.wav"),
        "talk.mkv": make(tmp, "talk.mkv", "-i", str(tmp / "sub.srt"), "-map", "0:a", "-map", "1:s", "-c:a", "flac",
                         "-c:s", "srt", "-metadata:s:s:0", "language=eng"),
    }


def SEARCH(client, q):
    out = client.get("/api/v1/knowledge/search", params={"q": q}).json()
    return out["results"] if isinstance(out, dict) else out


def test_signatures():
    assert media.sniff(b"ID3\x04rest") == "mp3" and media.sniff(b"RIFF\x00\x00\x00\x00WAVEfmt ") == "wav"
    assert media.sniff(b"\x1a\x45\xdf\xa3....") == "matroska" and media.sniff(b"\x00\x00\x00\x18ftypmp42") == "isobmff"
    assert media.sniff(b"#EXTM3U\n#EXT-X-VERSION:3\n") is None and media.sniff(b"") is None


def test_container_description_and_tags(files):
    sections = dict(media.extract("tone.mp3", files["tone.mp3"]))
    text = sections["container description"]
    assert "Duration: 0:00:02" in text and "audio, mp3" in text
    assert "Tag title: Fictional tone" in text and "Tag artist: Nobody" in text
    assert sections[media.NO_SPEECH] == ""                       # speech is listed and empty, never invented
    assert "not transcribed" in media.NO_SPEECH


def test_embedded_subtitles_become_text(files):
    sections = media.extract("talk.mkv", files["talk.mkv"])
    names = [n for n, _ in sections]
    sub = next(t for n, t in sections if n.startswith("subtitle stream"))
    assert any("(eng)" in n for n in names)
    assert "fictional zebra" in sub and "Second invented line." in sub
    assert names[0] == "container description" and names[-1] == media.NO_SPEECH


def test_disguised_and_wrong_files_never_reach_ffmpeg(files, monkeypatch):
    called = []
    monkeypatch.setattr(media, "_run", lambda *a, **k: called.append(a) or (_ for _ in ()).throw(AssertionError("ffmpeg was started")))
    playlist = b"#EXTM3U\n#EXTINF:1,\nfile:///C:/Windows/win.ini\n"
    for name, data in (("clip.mp4", playlist), ("clip.mkv", b"plain text"), ("tone.mp3", files["tone.wav"]),
                       ("tone.wav", files["tone.mp3"]), ("empty.mp3", b"")):
        with pytest.raises(ApiError) as e:
            media.extract(name, data)
        assert e.value.code == "content_mismatch", name
    with pytest.raises(ApiError) as e:
        media.extract("notes.txt", b"hello")
    assert e.value.code == "unsupported_format" and called == []


def test_a_truncated_file_is_reported_not_guessed(files):
    with pytest.raises(ApiError) as e:
        media.extract("talk.mkv", files["talk.mkv"][:40])
    assert e.value.code == "corrupt"


def test_media_is_off_unless_switched_on(files):
    with pytest.raises(ApiError) as e:
        knowledge.extract_isolated("tone.mp3", files["tone.mp3"])
    assert e.value.code == "media_disabled" and "not transcribed" in e.value.message
    assert knowledge.extract_isolated("tone.mp3", files["tone.mp3"], media_enabled=True)[0][0] == "container description"


def test_upload_search_and_coverage_through_the_api(files, tmp_path):
    off = TestClient(create_app(Settings(app_env="test", db_path=tmp_path / "off.sqlite3")))
    assert "off" in off.get("/api/v1/system/status").json()["media_ingestion"]
    r = off.post("/api/v1/sources", files={"file": ("talk.mkv", files["talk.mkv"])}, data={"title": "Fictional talk"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "media_disabled"
    assert off.get("/api/v1/sources").json() == []

    on = TestClient(create_app(Settings(app_env="test", db_path=tmp_path / "on.sqlite3", enable_media=True)))
    assert on.get("/api/v1/system/status").json()["media_ingestion"].startswith("on: container description")
    r = on.post("/api/v1/sources", files={"file": ("talk.mkv", files["talk.mkv"])}, data={"title": "Fictional talk"})
    assert r.status_code in (200, 201), r.text
    cov = r.json()["coverage"]
    assert media.NO_SPEECH in cov["empty_sections"]              # the coverage report names what is missing
    assert cov["sections_with_text"] == 2
    hits = SEARCH(on, "zebra")
    assert hits and "subtitle stream" in hits[0]["locator"]
