"""Audio and video files (Phase 06, first slice): what can be read without a speech model.

With ffmpeg/ffprobe present and ENABLE_MEDIA on, an uploaded media file yields:
- the container's own description (format, duration, streams, embedded tags), and
- the text of any embedded text subtitle streams.
Spoken words are NOT transcribed: there is no speech-recognition model here. The ingestion
coverage report lists the speech as an empty section so that this is visible per source.

ffmpeg parses untrusted bytes, so: the file's leading bytes must match a known container
signature before ffmpeg is started (a text playlist renamed to .mp4 never reaches it); only the
`file` protocol is allowed, so a container cannot make ffmpeg fetch a URL; playlist-like formats
are refused; every run has a time limit, a temporary directory of its own and no shell.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import tempfile

from core.errors import invalid

MEDIA_SUFFIXES = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".mp4", ".mkv", ".webm", ".mov"}
TEXT_SUBTITLE_CODECS = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"}
REFUSED_FORMATS = ("hls", "applehttp", "concat", "dash", "sdp", "rtsp", "image2", "lavfi", "tty")
MAX_SUBTITLE_STREAMS = 8
TAG_KEYS = ("title", "artist", "album", "album_artist", "composer", "date", "genre", "comment", "description",
            "language")
NO_SPEECH = "spoken audio (not transcribed: no speech-recognition model is installed)"


def tools() -> dict:
    return {"ffprobe": shutil.which("ffprobe"), "ffmpeg": shutil.which("ffmpeg")}


def available() -> bool:
    t = tools()
    return bool(t["ffprobe"] and t["ffmpeg"])


def sniff(data: bytes) -> str | None:
    """Container family from the leading bytes, or None."""
    head = data[:16]
    if head.startswith(b"ID3") or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "mp3"
    if head.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return "wav"
    if head.startswith(b"fLaC"):
        return "flac"
    if head.startswith(b"OggS"):
        return "ogg"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "matroska"
    if data[4:8] == b"ftyp":
        return "isobmff"
    return None


EXPECTED = {".mp3": {"mp3"}, ".wav": {"wav"}, ".flac": {"flac"}, ".ogg": {"ogg"}, ".mkv": {"matroska"},
            ".webm": {"matroska"}, ".mp4": {"isobmff"}, ".m4a": {"isobmff"}, ".mov": {"isobmff"}}


def _run(args: list[str], timeout: float) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        raise invalid(f"Reading the media file took longer than {timeout:g} seconds and was stopped",
                      "file", "parser_timeout") from exc


def _clock(seconds: float) -> str:
    s = int(round(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def extract(filename: str, data: bytes, timeout: float = 60.0) -> list[tuple[str, str]]:
    suffix = pathlib.PurePath(filename).suffix.lower()
    if suffix not in MEDIA_SUFFIXES:
        raise invalid("Not a supported media format", "file", "unsupported_format")
    if sniff(data) not in EXPECTED[suffix]:
        raise invalid(f"File does not look like a {suffix} file", "file", "content_mismatch")
    t = tools()
    if not (t["ffprobe"] and t["ffmpeg"]):
        raise invalid("ffmpeg and ffprobe are not installed on this computer", "file", "media_tool_missing")

    with tempfile.TemporaryDirectory(prefix="trikal-media-") as tmp:
        path = pathlib.Path(tmp) / ("input" + suffix)
        path.write_bytes(data)
        probe = _run([t["ffprobe"], "-v", "error", "-protocol_whitelist", "file", "-print_format", "json",
                      "-show_format", "-show_streams", str(path)], timeout)
        try:
            info = json.loads(probe.stdout.decode("utf-8", "replace"))
            fmt, streams = info["format"], info.get("streams", [])
        except (ValueError, KeyError) as exc:
            raise invalid("The media file could not be read", "file", "corrupt") from exc
        names = str(fmt.get("format_name", ""))
        if any(bad in names.split(",") for bad in REFUSED_FORMATS):
            raise invalid("Playlist and stream-description formats are not accepted", "file", "unsupported_format")

        lines = ["Container: " + str(fmt.get("format_long_name") or names)]
        try:
            duration = float(fmt.get("duration"))
            lines.append(f"Duration: {_clock(duration)} ({duration:.1f} seconds)")
        except (TypeError, ValueError):
            duration = None
            lines.append("Duration: not stated by the container")
        for st in streams:
            tags = st.get("tags") or {}
            bits = [str(st.get("codec_type", "?")), str(st.get("codec_name", "?"))]
            if st.get("codec_type") == "video" and st.get("width"):
                bits.append(f"{st['width']}x{st['height']}")
            if st.get("codec_type") == "audio" and st.get("sample_rate"):
                bits.append(f"{st['sample_rate']} Hz, {st.get('channels', '?')} channel(s)")
            if tags.get("language"):
                bits.append("language " + str(tags["language"]))
            lines.append(f"Stream {st.get('index')}: " + ", ".join(bits))
        tags = {str(k).lower(): str(v) for k, v in (fmt.get("tags") or {}).items()}
        for key in TAG_KEYS:
            if tags.get(key, "").strip():
                lines.append(f"Tag {key}: {tags[key].strip()[:500]}")
        sections = [("container description", "\n".join(lines))]

        subs = [s for s in streams if s.get("codec_type") == "subtitle"]
        for st in subs[:MAX_SUBTITLE_STREAMS]:
            lang = (st.get("tags") or {}).get("language")
            label = f"subtitle stream {st.get('index')}" + (f" ({lang})" if lang else "")
            if st.get("codec_name") not in TEXT_SUBTITLE_CODECS:
                sections.append((label + " (picture-based subtitles: would need OCR)", ""))
                continue
            out = _run([t["ffmpeg"], "-v", "error", "-nostdin", "-protocol_whitelist", "file", "-i", str(path),
                        "-map", f"0:{st.get('index')}", "-f", "srt", "-"], timeout)
            sections.append((label, out.stdout.decode("utf-8", "replace") if out.returncode == 0 else ""))
        if any(s.get("codec_type") == "audio" for s in streams):
            sections.append((NO_SPEECH, ""))
        return sections
