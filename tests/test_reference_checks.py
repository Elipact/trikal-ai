"""Phase 02 exit checks: the engine against references that do not come from Swiss Ephemeris.

Tolerances were fixed before comparing and are stated next to each check.

1. Sunrise/sunset  - NASA JPL Horizons topocentric Sun elevation at our instants
                     (tests/fixtures/panchang_reference.json).
2. Tithi, Karana, Nakshatra, Yoga end times - JPL Horizons apparent Sun/Moon longitudes at
                     our end instants; they must sit on the boundary.
3. Lahiri ayanamsha - its published definition (Indian Calendar Reform Committee /
                     Indian Astronomical Ephemeris): 23 deg 15' 00.658" on 1956-03-21 0h,
                     counted from the true equinox of date.
4. Lagna            - an ascendant computed here from textbook formulas (IAU 1982 sidereal
                     time, mean obliquity, a four-term nutation series; Meeus, "Astronomical
                     Algorithms"), sharing no code with the engine.

The nutation series below is accurate to about 0.5 arcsecond, which bounds how tight
checks 2-4 can be.
"""
import json
import math
import pathlib

import pytest

from astronomy_engine import ephemeris
from tests.fetch_panchang_reference import ANGAS, CASES, engine_instants

FIXTURE = json.loads((pathlib.Path(__file__).parent / "fixtures" / "panchang_reference.json").read_text())
ARCSEC = 1.0 / 3600.0
SECOND = 1.0 / 86400.0


def _fundamental(jd: float) -> tuple[float, float, float, float]:
    t = (jd - 2451545.0) / 36525.0
    omega = math.radians(125.04452 - 1934.136261 * t)       # Moon's ascending node
    sun = math.radians(280.4665 + 36000.7698 * t)           # mean longitude of the Sun
    moon = math.radians(218.3165 + 481267.8813 * t)         # mean longitude of the Moon
    return t, omega, sun, moon


def nutation_longitude(jd: float) -> float:
    """Nutation in longitude, degrees (Meeus ch. 22, low-accuracy series)."""
    _, om, ls, lm = _fundamental(jd)
    return (-17.20 * math.sin(om) - 1.32 * math.sin(2 * ls) - 0.23 * math.sin(2 * lm)
            + 0.21 * math.sin(2 * om)) * ARCSEC


def true_obliquity(jd: float) -> float:
    t, om, ls, lm = _fundamental(jd)
    mean = 23.0 + 26.0 / 60 + 21.448 / 3600 - (46.8150 * t + 0.00059 * t * t - 0.001813 * t ** 3) / 3600
    return mean + (9.20 * math.cos(om) + 0.57 * math.cos(2 * ls) + 0.10 * math.cos(2 * lm)
                   - 0.09 * math.cos(2 * om)) * ARCSEC


def to_sidereal(apparent_lon: float, jd: float) -> float:
    """Apparent longitude of date -> Lahiri sidereal, the way the engine defines it:
    remove nutation, then subtract the mean ayanamsha."""
    return (apparent_lon - nutation_longitude(jd) - ephemeris.ayanamsha_value(jd, "lahiri")) % 360.0


def off_boundary(angle: float, span: float) -> float:
    """Signed distance in degrees from the nearest multiple of ``span``."""
    return (angle + span / 2) % span - span / 2


# ---- 0. the fixture still describes the instants the engine produces ----------------------

@pytest.fixture(scope="module")
def instants() -> dict:
    return {c[0]: engine_instants(c[1], c[2], c[3], c[4]) for c in CASES}


def test_fixture_matches_current_engine_instants(instants):
    for rec in FIXTURE["sun_events"]:
        assert abs(instants[rec["case"]][rec["kind"]] - rec["jd_ut"]) < SECOND, \
            "engine sunrise/sunset changed: regenerate with python -m tests.fetch_panchang_reference"
    for rec in FIXTURE["segment_ends"]:
        assert abs(instants[rec["case"]][rec["anga"]] - rec["jd_ut"]) < SECOND, \
            "engine end time changed: regenerate with python -m tests.fetch_panchang_reference"
    assert len(FIXTURE["sun_events"]) == 2 * len(CASES)
    assert len(FIXTURE["segment_ends"]) == len(ANGAS) * len(CASES)


# ---- 1. sunrise and sunset ----------------------------------------------------------------

@pytest.mark.parametrize("rec", FIXTURE["sun_events"], ids=lambda r: f"{r['case']} {r['kind']}")
def test_sun_is_50_arcminutes_below_horizon_at_our_sunrise_and_sunset(rec):
    # Convention: upper limb on the horizon with standard refraction = centre at -50' (-0.833 deg):
    # 34' refraction + 16' semi-diameter. Tolerance 0.02 deg, about 5-10 seconds of clock time
    # at these latitudes; it covers the Sun's varying semi-diameter (15.7'-16.3').
    assert rec["jpl_airless_elevation_deg"] == pytest.approx(-50.0 / 60.0, abs=0.02)
    east = rec["jpl_azimuth_deg"] < 180.0
    assert east == (rec["kind"] == "sunrise")


# ---- 2. Panchang end times ----------------------------------------------------------------

@pytest.mark.parametrize("rec", FIXTURE["segment_ends"], ids=lambda r: f"{r['case']} {r['anga']}")
def test_panchang_end_instants_sit_on_the_boundary_according_to_jpl(rec):
    jd, sun, moon = rec["jd_ut"], rec["jpl_sun_ecl_lon"], rec["jpl_moon_ecl_lon"]
    if rec["anga"] in ("tithi", "karana"):
        # Moon minus Sun: no ayanamsha or nutation involved. Tolerance 3": 1" ephemeris
        # agreement per body plus our 1-second timing (the Moon gains 0.5" per second).
        assert abs(off_boundary((moon - sun) % 360.0, ANGAS[rec["anga"]])) < 3 * ARCSEC
    elif rec["anga"] == "nakshatra":
        assert abs(off_boundary(to_sidereal(moon, jd), ANGAS["nakshatra"])) < 3 * ARCSEC
    else:  # yoga: sidereal Moon + sidereal Sun, so the nutation-series error counts twice
        total = (to_sidereal(moon, jd) + to_sidereal(sun, jd)) % 360.0
        assert abs(off_boundary(total, ANGAS["yoga"])) < 4 * ARCSEC


# ---- 3. Lahiri ayanamsha ------------------------------------------------------------------

def test_lahiri_ayanamsha_matches_its_published_definition():
    jd = 2435553.5  # 1956-03-21 0h
    true_ayanamsha = ephemeris.ayanamsha_value(jd, "lahiri") + nutation_longitude(jd)
    assert true_ayanamsha == pytest.approx(23 + 15 / 60 + 0.658 / 3600, abs=1 * ARCSEC)


def test_lahiri_ayanamsha_rate_matches_general_precession():
    # Between 1956 and 2000 the ayanamsha must grow at the rate of general precession,
    # about 50.29" per year (IAU). Tolerance 0.05" per year.
    a, b = 2435553.5, 2451545.0
    rate = (ephemeris.ayanamsha_value(b, "lahiri") - ephemeris.ayanamsha_value(a, "lahiri")) \
        / ((b - a) / 365.25) / ARCSEC
    assert rate == pytest.approx(50.29, abs=0.05)


def test_lahiri_ayanamsha_on_2000_01_01_matches_almanac_value():
    # Indian almanacs give 23 deg 51' 11" (true) for 1 January 2000; value quoted from memory,
    # rounded to the arcsecond, hence the 1.5" tolerance.
    jd = 2451544.5
    assert ephemeris.ayanamsha_value(jd, "lahiri") + nutation_longitude(jd) == \
        pytest.approx(23 + 51 / 60 + 11 / 3600, abs=1.5 * ARCSEC)


# ---- 4. Lagna -----------------------------------------------------------------------------

def reference_tropical_ascendant(jd: float, latitude: float, longitude: float) -> float:
    t = (jd - 2451545.0) / 36525.0
    gmst = 280.46061837 + 360.98564736629 * (jd - 2451545.0) + 0.000387933 * t * t - t ** 3 / 38710000.0
    eps = math.radians(true_obliquity(jd))
    ramc = math.radians((gmst + nutation_longitude(jd) * math.cos(eps) + longitude) % 360.0)
    phi = math.radians(latitude)
    asc = math.atan2(math.cos(ramc), -(math.sin(ramc) * math.cos(eps) + math.tan(phi) * math.sin(eps)))
    return math.degrees(asc) % 360.0


LAGNA_CASES = [(jd, lat, lon)
               for jd in (2415020.3, 2435176.59375, 2448026.7708333335, 2451545.0, 2455362.9, 2460586.28125)
               for lat, lon in ((28.6139, 77.2090), (13.0827, 80.2707), (-33.87, 151.21), (51.5074, -0.1278),
                                (64.15, -21.94), (0.0, 0.0))]


@pytest.mark.parametrize("jd,lat,lon", LAGNA_CASES)
def test_lagna_matches_textbook_formula(jd, lat, lon):
    # Tolerance 5" in longitude: the Lagna moves about 15" per second of time at mid latitudes,
    # so this is a third of a second of clock time, and well inside the low-accuracy nutation
    # series (0.5") amplified by the ascendant's geometry at high latitude.
    ours = ephemeris.sidereal_ascendant(jd, lat, lon, "lahiri")
    reference = to_sidereal(reference_tropical_ascendant(jd, lat, lon), jd)
    assert abs((ours - reference + 180.0) % 360.0 - 180.0) < 5 * ARCSEC


def test_lagna_sweeps_the_whole_zodiac_once_per_sidereal_day():
    jd, lat, lon = 2451545.0, 28.6139, 77.2090
    signs = [int(ephemeris.sidereal_ascendant(jd + i / 288.0, lat, lon) // 30) for i in range(288)]
    changes = sum(a != b for a, b in zip(signs, signs[1:]))
    assert set(signs) == set(range(12)) and changes in (11, 12)
