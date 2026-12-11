"""Western (tropical) astrology calculations, kept apart from the Vedic engine.

- Positions: Swiss Ephemeris (Moshier), tropical, apparent geocentric. Chiron needs asteroid files
  that this installation does not ship, so it is not offered.
- Houses: Swiss Ephemeris house systems. Placidus and Koch are undefined beyond about 66 degrees
  of latitude; Swiss Ephemeris then returns Porphyry, and that is reported.
- Aspects: the closest matching aspect within its orb (not the first in a list); applying or
  separating from both bodies' daily speeds. Default orbs are stated in ORBS.
- Part of Fortune and Spirit: day chart when the Sun is above the Ascendant-Descendant axis.
- Composite: short-arc midpoints. Davison: mean moment and the great-circle midpoint of the places.
- Secondary progressions: one day after birth for each year of life (tropical year 365.2422 days).
  Solar arc: the progressed Sun minus the natal Sun, added to every natal point, including the MC
  and Ascendant (the usual convention in Western software).
"""
from __future__ import annotations

import math

import swisseph as swe

from .constants import RASHIS_EN

BODIES = [("Sun", swe.SUN, "☉"), ("Moon", swe.MOON, "☽"), ("Mercury", swe.MERCURY, "☿"), ("Venus", swe.VENUS, "♀"),
          ("Mars", swe.MARS, "♂"), ("Jupiter", swe.JUPITER, "♃"), ("Saturn", swe.SATURN, "♄"),
          ("Uranus", swe.URANUS, "♅"), ("Neptune", swe.NEPTUNE, "♆"), ("Pluto", swe.PLUTO, "♇"),
          ("North Node", swe.MEAN_NODE, "☊"), ("Lilith", swe.MEAN_APOG, "⚸")]
HOUSE_SYSTEMS = {"placidus": b"P", "koch": b"K", "regiomontanus": b"R", "campanus": b"C", "porphyry": b"O",
                 "equal": b"E", "whole_sign": b"W", "alcabitius": b"B", "topocentric": b"T", "morinus": b"M",
                 "sripati": b"S"}
ASPECTS = [  # name, angle, default orb, major
    ("conjunction", 0.0, 8.0, True), ("opposition", 180.0, 8.0, True), ("trine", 120.0, 8.0, True),
    ("square", 90.0, 7.0, True), ("sextile", 60.0, 6.0, True), ("quincunx", 150.0, 3.0, False),
    ("semi-sextile", 30.0, 2.0, False), ("semi-square", 45.0, 2.0, False), ("sesquiquadrate", 135.0, 2.0, False),
    ("quintile", 72.0, 1.5, False), ("biquintile", 144.0, 1.5, False), ("septile", 360.0 / 7, 1.0, False),
]
ORBS = {a[0]: a[2] for a in ASPECTS}
ELEMENTS = ["Fire", "Earth", "Air", "Water"]
MODALITIES = ["Cardinal", "Fixed", "Mutable"]
TROPICAL_YEAR = 365.2422


def _norm(x: float) -> float:
    return x % 360.0


def _sep(a: float, b: float) -> float:
    return abs((b - a + 180.0) % 360.0 - 180.0)


def describe(lon: float) -> dict:
    s = int(_norm(lon) // 30)
    d = _norm(lon) - s * 30
    return {"sign": RASHIS_EN[s], "degree": f"{int(d):02d}°{int(round((d % 1) * 60)) % 60:02d}′",
            "element": ELEMENTS[s % 4], "modality": MODALITIES[s % 3]}


def positions(jd: float) -> list[dict]:
    out = []
    for name, body, glyph in BODIES:
        xx, _ = swe.calc_ut(jd, body, swe.FLG_MOSEPH | swe.FLG_SPEED)
        out.append({"name": name, "glyph": glyph, "longitude": _norm(xx[0]), "speed": xx[3],
                    "retrograde": xx[3] < 0 and name not in ("North Node", "Lilith"), **describe(xx[0])})
    return out


def houses(jd: float, lat: float, lon: float, system: str = "placidus") -> dict:
    if system not in HOUSE_SYSTEMS:
        raise ValueError(f"Unknown house system {system!r}")
    note = None
    try:
        cusps, ascmc = swe.houses_ex(jd, lat, lon, HOUSE_SYSTEMS[system])
    except swe.Error:
        cusps, ascmc = swe.houses_ex(jd, lat, lon, b"O")
        note = f"{system.capitalize()} is undefined at this latitude; Porphyry cusps are shown."
    return {"system": system, "cusps": [{"house": i + 1, "longitude": _norm(c), **describe(c)} for i, c in enumerate(cusps[:12])],
            "ascendant": _norm(ascmc[0]), "mc": _norm(ascmc[1]), "vertex": _norm(ascmc[3]), "note": note}


def house_of(lon: float, cusps: list[float]) -> int:
    for i in range(12):
        if (lon - cusps[i]) % 360.0 < (cusps[(i + 1) % 12] - cusps[i]) % 360.0:
            return i + 1
    return 12


def aspect_between(a: dict, b: dict, orbs: dict | None = None, majors_only: bool = False) -> dict | None:
    orbs = orbs or ORBS
    sep = _sep(a["longitude"], b["longitude"])
    best = None
    for name, angle, _, major in ASPECTS:
        if majors_only and not major:
            continue
        orb = abs(sep - angle)
        if orb <= orbs.get(name, 0) and (best is None or orb < best[1]):
            best = (name, orb, angle, major)
    if best is None:
        return None
    name, orb, angle, major = best
    applying = None
    if a.get("speed") is not None and b.get("speed") is not None:
        later = _sep(a["longitude"] + a["speed"] / 24, b["longitude"] + b["speed"] / 24)  # one hour on
        applying = abs(later - angle) < orb
    return {"a": a["name"], "b": b["name"], "aspect": name, "angle": round(angle, 4), "orb": round(orb, 3),
            "major": major, "applying": applying}


def aspects(points: list[dict], others: list[dict] | None = None, majors_only: bool = False) -> list[dict]:
    out = []
    pairs = ([(p, q) for i, p in enumerate(points) for q in points[i + 1:]] if others is None
             else [(p, q) for p in points for q in others])
    for p, q in pairs:
        if {p["name"], q["name"]} <= {"North Node", "Lilith"}:
            continue
        x = aspect_between(p, q, majors_only=majors_only)
        if x:
            out.append(x)
    return sorted(out, key=lambda x: x["orb"])


def balance(points: list[dict], asc: float | None = None) -> dict:
    """Counts of the ten planets (and the Ascendant if given) by element and modality."""
    names = {"Sun", "Moon", "Mercury", "Venus", "Mars", "Jupiter", "Saturn", "Uranus", "Neptune", "Pluto"}
    lons = [p["longitude"] for p in points if p["name"] in names] + ([asc] if asc is not None else [])
    el, mo = {e: 0 for e in ELEMENTS}, {m: 0 for m in MODALITIES}
    for lon in lons:
        d = describe(lon)
        el[d["element"]] += 1
        mo[d["modality"]] += 1
    return {"elements": el, "modalities": mo, "counted": len(lons)}


def lots(asc: float, sun: float, moon: float) -> dict:
    day = (sun - asc) % 360.0 > 180.0
    fortune = asc + moon - sun if day else asc + sun - moon
    spirit = asc + sun - moon if day else asc + moon - sun
    return {"sect": "day" if day else "night", "fortune": {"longitude": _norm(fortune), **describe(fortune)},
            "spirit": {"longitude": _norm(spirit), **describe(spirit)}}


def chart(jd: float, lat: float, lon: float, system: str = "placidus") -> dict:
    pts = positions(jd)
    h = houses(jd, lat, lon, system)
    cusps = [c["longitude"] for c in h["cusps"]]
    for p in pts:
        p["house"] = house_of(p["longitude"], cusps)
    angles = [{"name": "Ascendant", "longitude": h["ascendant"], "speed": None}, {"name": "MC", "longitude": h["mc"], "speed": None}]
    sun, moon = pts[0]["longitude"], pts[1]["longitude"]
    return {"zodiac": "tropical", "positions": pts, "houses": h, "aspects": aspects(pts + angles),
            "balance": balance(pts, h["ascendant"]), "lots": lots(h["ascendant"], sun, moon),
            "orbs": ORBS}


def composite(a: list[dict], b: list[dict]) -> list[dict]:
    out = []
    for p, q in zip(a, b):
        d = (q["longitude"] - p["longitude"]) % 360.0
        if d > 180.0:
            d -= 360.0
        m = _norm(p["longitude"] + d / 2)
        out.append({"name": p["name"], "glyph": p.get("glyph", ""), "longitude": m, **describe(m)})
    return out


def davison_place(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, float]:
    p1, p2, l1 = math.radians(lat1), math.radians(lat2), math.radians(lon1)
    dl = math.radians(lon2 - lon1)
    bx, by = math.cos(p2) * math.cos(dl), math.cos(p2) * math.sin(dl)
    pm = math.atan2(math.sin(p1) + math.sin(p2), math.hypot(math.cos(p1) + bx, by))
    lm = l1 + math.atan2(by, math.cos(p1) + bx)
    return math.degrees(pm), (math.degrees(lm) + 540.0) % 360.0 - 180.0


def progressions(jd_birth: float, jd_target: float, lat: float, lon: float) -> dict:
    years = (jd_target - jd_birth) / TROPICAL_YEAR
    pjd = jd_birth + years
    natal, prog = positions(jd_birth), positions(pjd)
    arc = (prog[0]["longitude"] - natal[0]["longitude"]) % 360.0
    nh = houses(jd_birth, lat, lon, "placidus")
    directed = [{"name": p["name"], "longitude": _norm(p["longitude"] + arc), **describe(p["longitude"] + arc)} for p in natal]
    directed += [{"name": "Ascendant", "longitude": _norm(nh["ascendant"] + arc), **describe(nh["ascendant"] + arc)},
                 {"name": "MC", "longitude": _norm(nh["mc"] + arc), **describe(nh["mc"] + arc)}]
    return {"age_years": round(years, 3), "progressed_julian_day": pjd, "secondary": prog, "solar_arc_degrees": round(arc, 4),
            "solar_arc_directed": directed,
            "aspects_progressed_to_natal": aspects(prog[:10], natal[:10], majors_only=True)}
