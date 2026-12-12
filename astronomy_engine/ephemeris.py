"""Planetary longitudes and ascendant via Swiss Ephemeris.

Uses the built-in Moshier analytical ephemeris (no data files needed).
Accuracy is checked against NASA JPL Horizons in tests/test_astronomy.py.
"""
from __future__ import annotations

import functools
import threading
from dataclasses import dataclass

import swisseph as swe

EPHEMERIS_NAME = f"Swiss Ephemeris {swe.version} (Moshier mode)"

# (Sanskrit name, English name, Swiss Ephemeris body id)
PLANETS = [
    ("Surya", "Sun", swe.SUN),
    ("Chandra", "Moon", swe.MOON),
    ("Mangala", "Mars", swe.MARS),
    ("Budha", "Mercury", swe.MERCURY),
    ("Guru", "Jupiter", swe.JUPITER),
    ("Shukra", "Venus", swe.VENUS),
    ("Shani", "Saturn", swe.SATURN),
]

AYANAMSHAS = {
    "lahiri": swe.SIDM_LAHIRI,
    "raman": swe.SIDM_RAMAN,
    "kp": swe.SIDM_KRISHNAMURTI,
    "kp_new": swe.SIDM_KRISHNAMURTI_VP291,
    "true_chitra": swe.SIDM_TRUE_CITRA,
    "yukteshwar": swe.SIDM_YUKTESHWAR,
    "jn_bhasin": swe.SIDM_JN_BHASIN,
}
AYANAMSHA_NOTES = {
    "lahiri": "Chitrapaksha (Indian Calendar Reform Committee); the default",
    "raman": "B. V. Raman",
    "kp": "Krishnamurti (old KP)",
    "kp_new": "Krishnamurti new (Senthilathiban, VP291)",
    "true_chitra": "Spica (Chitra) held at exactly 180 degrees",
    "yukteshwar": "Sri Yukteshwar",
    "jn_bhasin": "J. N. Bhasin",
}

# Swiss Ephemeris keeps the sidereal mode in global state. Every function that sets it and then
# calculates holds this lock, so two requests with different ayanamshas cannot mix.
SWE_LOCK = threading.RLock()


def locked(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        with SWE_LOCK:
            return fn(*args, **kwargs)
    return wrapper

NODE_TYPES = {"mean": swe.MEAN_NODE, "true": swe.TRUE_NODE}


@dataclass(frozen=True)
class BodyPosition:
    name: str
    english: str
    longitude: float  # degrees, 0..360
    latitude: float
    speed: float  # degrees/day in longitude
    retrograde: bool


def _norm(deg: float) -> float:
    return deg % 360.0


def _sid_mode(ayanamsha: str) -> None:
    try:
        swe.set_sid_mode(AYANAMSHAS[ayanamsha])
    except KeyError as exc:
        raise ValueError(f"Unsupported ayanamsha: {ayanamsha!r}") from exc


def tropical_longitude(jd_ut: float, body: int) -> tuple[float, float, float]:
    """Apparent geocentric tropical (longitude, latitude, speed)."""
    xx, _ = swe.calc_ut(jd_ut, body, swe.FLG_MOSEPH | swe.FLG_SPEED)
    return _norm(xx[0]), xx[1], xx[3]


@locked
def ayanamsha_value(jd_ut: float, ayanamsha: str = "lahiri") -> float:
    _sid_mode(ayanamsha)
    return swe.get_ayanamsa_ut(jd_ut)


@locked
def sidereal_positions(
    jd_ut: float, ayanamsha: str = "lahiri", node_type: str = "mean"
) -> list[BodyPosition]:
    """Sidereal positions of the nine Grahas (Ketu = Rahu + 180 degrees)."""
    if node_type not in NODE_TYPES:
        raise ValueError(f"Unsupported node type: {node_type!r}")
    _sid_mode(ayanamsha)
    flags = swe.FLG_MOSEPH | swe.FLG_SPEED | swe.FLG_SIDEREAL
    out: list[BodyPosition] = []
    for name, english, body in PLANETS:
        xx, _ = swe.calc_ut(jd_ut, body, flags)
        out.append(BodyPosition(name, english, _norm(xx[0]), xx[1], xx[3], xx[3] < 0))
    xx, _ = swe.calc_ut(jd_ut, NODE_TYPES[node_type], flags)
    rahu = _norm(xx[0])
    out.append(BodyPosition("Rahu", "North Node", rahu, 0.0, xx[3], xx[3] < 0))
    out.append(BodyPosition("Ketu", "South Node", _norm(rahu + 180.0), 0.0, xx[3], xx[3] < 0))
    return out


@locked
def sidereal_ascendant(
    jd_ut: float, latitude: float, longitude: float, ayanamsha: str = "lahiri"
) -> float:
    """Sidereal longitude of the ascendant (Lagna). East longitude positive."""
    if not -66.0 <= latitude <= 66.0:
        raise ValueError("Latitude must be within +/-66 degrees for a reliable ascendant")
    if not -180.0 <= longitude <= 180.0:
        raise ValueError("Longitude must be within +/-180 degrees")
    _sid_mode(ayanamsha)
    _, ascmc = swe.houses_ex(jd_ut, latitude, longitude, b"W", swe.FLG_SIDEREAL)
    return _norm(ascmc[0])


@locked
def sidereal_quadrant_cusps(
    jd_ut: float, latitude: float, longitude: float, ayanamsha: str = "lahiri"
) -> dict:
    """Sidereal Lagna, MC and the twelve Porphyry cusps (each quadrant between Lagna, MC, Descendant
    and IC split into three equal parts). Porphyry cusps are the bhava madhyas of Sripati's method."""
    if not -66.0 <= latitude <= 66.0:
        raise ValueError("Latitude must be within +/-66 degrees for a reliable ascendant")
    _sid_mode(ayanamsha)
    cusps, ascmc = swe.houses_ex(jd_ut, latitude, longitude, b"O", swe.FLG_SIDEREAL)
    return {"cusps": [_norm(c) for c in cusps[:12]], "ascendant": _norm(ascmc[0]), "mc": _norm(ascmc[1])}


@locked
def sun_moon_sidereal(jd_ut: float, ayanamsha: str = "lahiri") -> tuple[float, float]:
    """Sidereal longitudes (Sun, Moon) in degrees."""
    _sid_mode(ayanamsha)
    flags = swe.FLG_MOSEPH | swe.FLG_SIDEREAL
    return (_norm(swe.calc_ut(jd_ut, swe.SUN, flags)[0][0]),
            _norm(swe.calc_ut(jd_ut, swe.MOON, flags)[0][0]))


SUN_EVENT_PRESSURE_HPA, SUN_EVENT_TEMPERATURE_C = 1013.25, 15.0
SUN_EVENT_CONVENTION = ("upper limb of the Sun on the sea-level horizon, with atmospheric refraction "
                        "for 1013.25 hPa and 15 C (Sun's centre about 50 arcminutes below the horizon)")


def next_sun_event(jd_ut: float, latitude: float, longitude: float, rise: bool) -> float | None:
    """Julian Day (UT) of the next sunrise (or sunset) after ``jd_ut``.

    Returns None when the Sun does not rise/set there (polar day or night).
    """
    rsmi = swe.CALC_RISE if rise else swe.CALC_SET
    res, tret = swe.rise_trans(jd_ut, swe.SUN, rsmi, (longitude, latitude, 0.0),
                               SUN_EVENT_PRESSURE_HPA, SUN_EVENT_TEMPERATURE_C, swe.FLG_MOSEPH)
    return tret[0] if res == 0 else None


def next_sun_transit(jd_ut: float, latitude: float, longitude: float) -> float | None:
    """Julian Day (UT) of the Sun's next upper meridian transit (local apparent noon) after ``jd_ut``."""
    res, tret = swe.rise_trans(jd_ut, swe.SUN, swe.CALC_MTRANSIT, (longitude, latitude, 0.0),
                               SUN_EVENT_PRESSURE_HPA, SUN_EVENT_TEMPERATURE_C, swe.FLG_MOSEPH)
    return tret[0] if res == 0 else None


def next_moon_event(jd_ut: float, latitude: float, longitude: float, rise: bool) -> float | None:
    """Julian Day (UT) of the next moonrise (or moonset) after ``jd_ut``; same convention as the
    Sun's (upper limb on the horizon, standard refraction). None when there is no such event."""
    rsmi = swe.CALC_RISE if rise else swe.CALC_SET
    res, tret = swe.rise_trans(jd_ut, swe.MOON, rsmi, (longitude, latitude, 0.0),
                               SUN_EVENT_PRESSURE_HPA, SUN_EVENT_TEMPERATURE_C, swe.FLG_MOSEPH)
    return tret[0] if res == 0 else None


_BODY_BY_NAME = {name: body for name, _, body in PLANETS}


@locked
def sidereal_longitude(jd_ut: float, name: str, ayanamsha: str = "lahiri",
                       node_type: str = "mean") -> tuple[float, float]:
    """(sidereal longitude, speed in degrees/day) of one Graha by its Sanskrit name."""
    _sid_mode(ayanamsha)
    flags = swe.FLG_MOSEPH | swe.FLG_SPEED | swe.FLG_SIDEREAL
    if name in ("Rahu", "Ketu"):
        if node_type not in NODE_TYPES:
            raise ValueError(f"Unsupported node type: {node_type!r}")
        xx, _ = swe.calc_ut(jd_ut, NODE_TYPES[node_type], flags)
        return _norm(xx[0] + (180.0 if name == "Ketu" else 0.0)), xx[3]
    if name not in _BODY_BY_NAME:
        raise ValueError(f"Unknown Graha: {name!r}")
    xx, _ = swe.calc_ut(jd_ut, _BODY_BY_NAME[name], flags)
    return _norm(xx[0]), xx[3]
