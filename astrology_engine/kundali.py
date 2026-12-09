"""Janam Kundali builder: D1 (Rashi), D9 (Navamsa), Vimshottari Dasha.

Everything returned here is a calculated fact under the stated conventions.
No interpretation or prediction is produced by this module.
"""
from __future__ import annotations

from datetime import datetime

from astronomy_engine import ephemeris, time_conversion

from . import dasha
from .vargas import VARGAS, varga_sign
from . import aspects
from .constants import (EXALTATION, NAKSHATRAS, OWN_SIGNS, RASHIS, RASHIS_EN,
                        VIMSHOTTARI)


def rashi_index(longitude: float) -> int:
    return int((longitude % 360.0) // 30.0)


def navamsa_rashi_index(longitude: float) -> int:
    """D9 sign (standard Parashari Navamsa): each 3d20m part, counted from Mesha."""
    return varga_sign(9, longitude)


def nakshatra_index(longitude: float) -> int:
    """0-based nakshatra. Multiplying first keeps exact boundaries exact."""
    return int((longitude % 360.0) * 27.0 / 360.0) % 27


def pada_index(longitude: float) -> int:
    """0-based pada counted across the whole zodiac (0..107)."""
    return int((longitude % 360.0) * 108.0 / 360.0) % 108


def nakshatra_info(longitude: float) -> dict:
    lon = longitude % 360.0
    idx = nakshatra_index(lon)
    pada = pada_index(lon) % 4 + 1
    return {"index": idx + 1, "name": NAKSHATRAS[idx], "pada": pada,
            "lord": VIMSHOTTARI[idx % 9][0]}


def format_dms(deg: float) -> str:
    total = round(deg * 3600)
    d, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{d:02d}°{m:02d}'{s:02d}\""


def sign_dignity(name: str, rashi: int) -> str | None:
    if name not in EXALTATION:
        return None  # Rahu/Ketu dignity is school-dependent; not assigned.
    if rashi == EXALTATION[name]:
        return "exalted (uccha)"
    if rashi == (EXALTATION[name] + 6) % 12:
        return "debilitated (neecha)"
    if rashi in OWN_SIGNS[name]:
        return "own sign (swakshetra)"
    return None


def _point(longitude: float, lagna_rashi: int) -> dict:
    r = rashi_index(longitude)
    d9 = navamsa_rashi_index(longitude)
    return {
        "longitude": round(longitude, 6),
        "rashi_index": r + 1,
        "rashi": RASHIS[r],
        "rashi_en": RASHIS_EN[r],
        "degree_in_rashi": format_dms(longitude % 30.0),
        "nakshatra": nakshatra_info(longitude),
        "house": (r - lagna_rashi) % 12 + 1,
        "navamsa_rashi_index": d9 + 1,
        "navamsa_rashi": RASHIS[d9],
    }


def _sensitivity(jd: float, lat: float, lon: float, ayanamsha: str,
                 node_type: str, minutes: float) -> dict:
    """Which chart features change across the stated birth-time uncertainty."""
    if minutes <= 0:
        return {"uncertainty_minutes": 0, "checked": False,
                "note": "Birth time treated as exact; no sensitivity check run."}
    delta = minutes / 1440.0
    lagnas, moons = [], []
    for t in (jd - delta, jd, jd + delta):
        lagnas.append(ephemeris.sidereal_ascendant(t, lat, lon, ayanamsha))
        moons.append(ephemeris.sidereal_positions(t, ayanamsha, node_type)[1].longitude)
    stable = lambda vals: len(set(vals)) == 1  # noqa: E731
    return {
        "uncertainty_minutes": minutes,
        "checked": True,
        "lagna_rashi_stable": stable([rashi_index(x) for x in lagnas]),
        "navamsa_lagna_stable": stable([navamsa_rashi_index(x) for x in lagnas]),
        "moon_nakshatra_stable": stable([nakshatra_index(m) for m in moons]),
        "moon_pada_stable": stable([pada_index(m) for m in moons]),
        "lagna_range": [format_dms(lagnas[0] % 30) + " " + RASHIS[rashi_index(lagnas[0])],
                        format_dms(lagnas[2] % 30) + " " + RASHIS[rashi_index(lagnas[2])]],
        "note": "Checked at the earliest, stated and latest times only.",
    }


def build_kundali(
    local_datetime: datetime,
    tz_name: str,
    latitude: float,
    longitude: float,
    ayanamsha: str = "lahiri",
    node_type: str = "mean",
    birth_time_uncertainty_minutes: float = 0.0,
    fold: int | None = None,
) -> dict:
    utc = time_conversion.local_to_utc(local_datetime, tz_name, fold)
    jd = time_conversion.julian_day_ut(utc)

    lagna_lon = ephemeris.sidereal_ascendant(jd, latitude, longitude, ayanamsha)
    lagna_rashi = rashi_index(lagna_lon)
    lagna = _point(lagna_lon, lagna_rashi)

    positions = ephemeris.sidereal_positions(jd, ayanamsha, node_type)
    grahas = []
    for p in positions:
        g = {"name": p.name, "english": p.english, **_point(p.longitude, lagna_rashi)}
        g["latitude"] = round(p.latitude, 6)
        g["speed_deg_per_day"] = round(p.speed, 6)
        # Nodes are always retrograde in mean motion; flag only true planets.
        g["retrograde"] = p.retrograde if p.name not in ("Rahu", "Ketu") else None
        g["dignity"] = sign_dignity(p.name, rashi_index(p.longitude))
        grahas.append(g)

    def houses(key: str, lagna_sign_1based: int) -> list[dict]:
        out = []
        for h in range(12):
            sign = (lagna_sign_1based - 1 + h) % 12
            out.append({"house": h + 1, "rashi_index": sign + 1, "rashi": RASHIS[sign],
                        "grahas": [g["name"] for g in grahas if g[key] == sign + 1]})
        return out

    moon = next(g for g in grahas if g["name"] == "Chandra")

    sign_of = {g["name"]: g["rashi_index"] - 1 for g in grahas}
    drishti = aspects.drishti_table(sign_of, sign_of, lagna_rashi)

    vargas = {}
    for n, (vname, method) in sorted(VARGAS.items()):
        v_lagna = varga_sign(n, lagna_lon)
        placed = {p.name: varga_sign(n, p.longitude) for p in positions}
        vargas[f"D{n}"] = {
            "name": vname, "method": method,
            "lagna_rashi_index": v_lagna + 1, "lagna_rashi": RASHIS[v_lagna],
            "placements": {name: s + 1 for name, s in placed.items()},
            "houses": [{"house": h + 1, "rashi_index": (v_lagna + h) % 12 + 1,
                        "rashi": RASHIS[(v_lagna + h) % 12],
                        "grahas": [name for name, s in placed.items() if s == (v_lagna + h) % 12]}
                       for h in range(12)],
        }

    return {
        "category": "CALCULATED FACT",
        "input": {
            "local_datetime": local_datetime.isoformat(sep=" "),
            "timezone": tz_name,
            "fold": fold,
            "utc_offset_hours": time_conversion.utc_offset_hours(local_datetime, tz_name, fold),
            "utc_datetime": utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "julian_day_ut": round(jd, 6),
            "latitude": latitude,
            "longitude": longitude,
        },
        "settings": {
            "zodiac": "sidereal",
            "ayanamsha": ayanamsha,
            "ayanamsha_value": format_dms(ephemeris.ayanamsha_value(jd, ayanamsha)),
            "node_type": node_type,
            "house_system": "whole sign (rashi = bhava)",
            "navamsa_method": "standard Parashari D9",
            "ephemeris": ephemeris.EPHEMERIS_NAME,
        },
        "lagna": lagna,
        "grahas": grahas,
        "d1_houses": houses("rashi_index", lagna["rashi_index"]),
        "d9_houses": houses("navamsa_rashi_index", lagna["navamsa_rashi_index"]),
        "graha_drishti": {
            "convention": "Parashari full sign aspects in D1: every graha aspects the 7th sign from itself; "
                          "Mangala also the 4th and 8th, Guru the 5th and 9th, Shani the 3rd and 10th. "
                          "Partial aspects are not modelled; aspects of Rahu and Ketu are not assigned.",
            "table": drishti},
        "vargas": vargas,
        "varga_school": "Parashari Shodashavarga (standard rules; other schools' variants not implemented)",
        "vimshottari_dasha": dasha.vimshottari(moon["longitude"], utc),
        "yogini_dasha": dasha.yogini(moon["longitude"], utc),
        "birth_time_sensitivity": _sensitivity(
            jd, latitude, longitude, ayanamsha, node_type, birth_time_uncertainty_minutes),
        "not_calculated": [
            "Varga variants of other schools", "Vimshopaka Bala", "Shadbala / Ashtakavarga",
            "Yogas and Doshas", "Combustion", "Partial aspects and Rahu/Ketu aspects",
            "Degree-level dignity (Moolatrikona, exact exaltation degree)",
            "Any interpretation or prediction",
        ],
    }
