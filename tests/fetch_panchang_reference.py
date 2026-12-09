"""Fetch independent reference values for Panchang instants from NASA JPL Horizons.

For a few generic date/place cases this script takes the instants our engine
computes (sunrise, sunset, and the end of the running tithi, karana, nakshatra
and yoga) and asks JPL Horizons what the sky looked like at exactly those
instants:
  - the Sun's airless (unrefracted) elevation as seen from the place, and
  - the apparent geocentric ecliptic longitudes of the Sun and the Moon.
The answers are written to tests/fixtures/panchang_reference.json and checked
in tests/test_reference_checks.py.

Only generic dates and city-level coordinates are sent; no personal data.
Run from the project root:
    .venv/Scripts/python -m tests.fetch_panchang_reference
"""
from __future__ import annotations

import json
import pathlib
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from astrology_engine import panchang as P
from astronomy_engine import ephemeris, time_conversion

API = "https://ssd.jpl.nasa.gov/api/horizons.api"
# (label, local date-time, IANA zone, latitude, east longitude) - generic, not anyone's birth data.
CASES = [
    ("Delhi 2000-01-01", datetime(2000, 1, 1, 12, 0), "Asia/Kolkata", 28.6139, 77.2090),
    ("Chennai 2010-06-15", datetime(2010, 6, 15, 9, 30), "Asia/Kolkata", 13.0827, 80.2707),
    ("Mumbai 1975-11-20", datetime(1975, 11, 20, 18, 0), "Asia/Kolkata", 19.0760, 72.8777),
    ("London 2024-03-20", datetime(2024, 3, 20, 12, 0), "Europe/London", 51.5074, -0.1278),
]
ANGAS = {"tithi": 12.0, "karana": 6.0, "nakshatra": 360.0 / 27.0, "yoga": 360.0 / 27.0}


def engine_instants(local: datetime, tz: str, lat: float, lon: float) -> dict:
    """Julian Days (UT) of the events, computed by our engine with Lahiri ayanamsha."""
    jd = time_conversion.julian_day_ut(time_conversion.local_to_utc(local, tz))
    midnight = time_conversion.local_to_utc_lenient(local.replace(hour=0, minute=0), tz)
    sunrise = ephemeris.next_sun_event(time_conversion.julian_day_ut(midnight), lat, lon, rise=True)
    sunset = ephemeris.next_sun_event(sunrise, lat, lon, rise=False)

    def elong(t):
        s, m = ephemeris.sun_moon_sidereal(t)
        return (m - s) % 360.0

    def moon(t):
        return ephemeris.sun_moon_sidereal(t)[1]

    def total(t):
        s, m = ephemeris.sun_moon_sidereal(t)
        return (m + s) % 360.0

    angle = {"tithi": elong, "karana": elong, "nakshatra": moon, "yoga": total}
    ends = {name: P._end_of_segment(angle[name], jd, span) for name, span in ANGAS.items()}
    return {"sunrise": sunrise, "sunset": sunset, **ends}


def horizons(params: dict) -> list[list[float]]:
    base = {"format": "text", "OBJ_DATA": "NO", "MAKE_EPHEM": "YES", "EPHEM_TYPE": "OBSERVER",
            "CSV_FORMAT": "YES", "ANG_FORMAT": "DEG"}
    url = API + "?" + urllib.parse.urlencode({**base, **params})
    with urllib.request.urlopen(url, timeout=90) as resp:
        text = resp.read().decode()
    if "$$SOE" not in text:
        raise RuntimeError(f"Unexpected Horizons response:\n{text[:2000]}")
    rows = []
    for line in text.split("$$SOE")[1].split("$$EOE")[0].strip().splitlines():
        nums = []
        for field in line.split(",")[1:]:  # first field is the calendar date
            try:
                nums.append(float(field.strip()))
            except ValueError:
                pass
        rows.append(nums)
    return rows


def tlist(jds: list[float]) -> str:
    return "'" + " ".join(f"{j:.9f}" for j in jds) + "'"


def main() -> None:
    sun_events, segment_ends = [], []
    for label, local, tz, lat, lon in CASES:
        inst = engine_instants(local, tz, lat, lon)
        rows = horizons({"COMMAND": "'10'", "CENTER": "'coord@399'", "COORD_TYPE": "'GEODETIC'",
                         "SITE_COORD": f"'{lon},{lat},0'", "TLIST": tlist([inst["sunrise"], inst["sunset"]]),
                         "QUANTITIES": "'4'", "APPARENT": "'AIRLESS'"})
        for kind, row in zip(("sunrise", "sunset"), rows):
            sun_events.append({"case": label, "latitude": lat, "longitude": lon, "kind": kind,
                               "jd_ut": inst[kind], "jpl_azimuth_deg": row[-2],
                               "jpl_airless_elevation_deg": row[-1]})
            print(label, kind, inst[kind], row[-2:])
        # Horizons returns rows in ascending time order and may repeat equal instants,
        # so query the distinct instants sorted and map the answers back by instant.
        jds = sorted({inst[a] for a in ANGAS})
        geo = {"CENTER": "'500@399'", "TLIST": tlist(jds), "QUANTITIES": "'31'"}
        sun = dict(zip(jds, horizons({"COMMAND": "'10'", **geo})))
        moon = dict(zip(jds, horizons({"COMMAND": "'301'", **geo})))
        if len(sun) != len(jds) or len(moon) != len(jds):
            raise RuntimeError("Horizons returned an unexpected number of rows")
        for anga in ANGAS:
            s, m = sun[inst[anga]], moon[inst[anga]]
            segment_ends.append({"case": label, "anga": anga, "jd_ut": inst[anga],
                                 "jpl_sun_ecl_lon": s[-2], "jpl_moon_ecl_lon": m[-2]})
            print(label, anga, inst[anga], s[-2], m[-2])
    out = pathlib.Path(__file__).parent / "fixtures" / "panchang_reference.json"
    out.write_text(json.dumps({
        "source": "NASA JPL Horizons API (https://ssd.jpl.nasa.gov/api/horizons.api), observer tables. "
                  "Sun events: topocentric (coord@399, geodetic, 0 km), quantity 4, airless elevation. "
                  "Segment ends: geocentric (500@399), quantity 31, apparent ecliptic longitude of date.",
        "fetched": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "note": "jd_ut values are instants computed by this project's engine; the JPL values describe "
                "the sky at those instants. If the engine's instants change, regenerate this file.",
        "cases": [{"label": c[0], "local": c[1].isoformat(sep=" "), "timezone": c[2],
                   "latitude": c[3], "longitude": c[4]} for c in CASES],
        "sun_events": sun_events, "segment_ends": segment_ends,
    }, indent=1))
    print("wrote", out)


if __name__ == "__main__":
    main()
