"""Place search for birth details: name -> latitude, longitude and IANA time zone.

Data: core/places.tsv, built from GeoNames (https://www.geonames.org, CC BY 4.0): world cities over
15,000 people and every Indian place over 1,000. Loaded once into memory; nothing leaves the machine.
Matching ignores case and accents and also works on the Devanagari name where GeoNames has one.
"""
from __future__ import annotations

import csv
import pathlib
import threading
import unicodedata

FILE = pathlib.Path(__file__).resolve().parents[1] / "core" / "places.tsv"
ATTRIBUTION = "Place data: GeoNames (geonames.org), CC BY 4.0"
_rows: list[tuple] | None = None
_lock = threading.Lock()


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).casefold().strip()


def _load() -> list[tuple]:
    global _rows
    with _lock:
        if _rows is None:
            rows = []
            if FILE.exists():
                with open(FILE, encoding="utf-8", newline="") as f:
                    for name, ascii_, hindi, state, cc, lat, lon, tz, pop in csv.reader(f, delimiter="\t"):
                        rows.append((_fold(ascii_ or name), _fold(name), hindi, name, state, cc, float(lat), float(lon), tz, int(pop)))
            _rows = rows  # already ordered by population, largest first
        return _rows


def search(q: str, limit: int = 8, country: str = "") -> list[dict]:
    """Places whose name starts with ``q`` (largest first), then places that contain it."""
    needle, raw = _fold(q), (q or "").strip()
    if len(needle) < 2:
        return []
    limit = max(1, min(limit, 20))
    starts, contains = [], []
    for r in _load():
        if country and r[5] != country:
            continue
        if r[0].startswith(needle) or r[1].startswith(needle) or (r[2] and r[2].startswith(raw)):
            starts.append(r)
            if len(starts) >= limit:
                break
        elif len(contains) < limit and (needle in r[0] or (r[2] and raw in r[2])):
            contains.append(r)
    out = (starts + contains)[:limit]
    return [{"name": r[3], "hindi": r[2] or None, "state": r[4] or None, "country": r[5], "latitude": r[6], "longitude": r[7],
             "timezone": r[8], "population": r[9],
             "label": ", ".join(x for x in (r[3], r[4], r[5]) if x)} for r in out]


def count() -> int:
    return len(_load())
