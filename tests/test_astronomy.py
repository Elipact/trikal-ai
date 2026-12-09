"""Astronomy engine verified against NASA JPL Horizons reference values."""
import json
import pathlib
from datetime import datetime, timezone

import pytest

from astronomy_engine import ephemeris, time_conversion

FIXTURE = json.loads(
    (pathlib.Path(__file__).parent / "fixtures" / "horizons_reference.json").read_text())
BODY_IDS = {english: body for _, english, body in ephemeris.PLANETS}
TOLERANCE_DEG = 2.0 / 3600.0  # 2 arcseconds


@pytest.mark.parametrize("rec", FIXTURE["records"],
                         ids=lambda r: f"{r['body']}@{r['jd_ut']}")
def test_tropical_longitude_matches_horizons(rec):
    lon, lat, _ = ephemeris.tropical_longitude(rec["jd_ut"], BODY_IDS[rec["body"]])
    diff = (lon - rec["ecl_lon"] + 180.0) % 360.0 - 180.0
    assert abs(diff) < TOLERANCE_DEG
    assert abs(lat - rec["ecl_lat"]) < TOLERANCE_DEG


def test_julian_day_j2000():
    dt = datetime(2000, 1, 1, 12, 0, tzinfo=timezone.utc)
    assert time_conversion.julian_day_ut(dt) == pytest.approx(2451545.0)


def test_ist_conversion():
    utc = time_conversion.local_to_utc(datetime(1990, 5, 15, 12, 0), "Asia/Kolkata")
    assert (utc.hour, utc.minute) == (6, 30)


def test_historical_india_war_time_offset():
    # IANA records +06:30 for India during 1942-1945.
    assert time_conversion.utc_offset_hours(datetime(1943, 6, 1, 12, 0), "Asia/Kolkata") == 6.5


def test_unknown_timezone_rejected():
    with pytest.raises(time_conversion.TimeConversionError):
        time_conversion.local_to_utc(datetime(2000, 1, 1), "Mars/Olympus")


def test_lahiri_ayanamsha_at_j2000():
    # Lahiri (Chitrapaksha) ayanamsha at J2000 is about 23 deg 51 min.
    assert ephemeris.ayanamsha_value(2451545.0, "lahiri") == pytest.approx(23.85, abs=0.02)


def test_sidereal_equals_tropical_minus_ayanamsha():
    jd = 2451545.0
    sid = {p.english: p.longitude for p in ephemeris.sidereal_positions(jd)}
    ay = ephemeris.ayanamsha_value(jd, "lahiri")
    for english, body in BODY_IDS.items():
        trop, _, _ = ephemeris.tropical_longitude(jd, body)
        diff = (trop - ay - sid[english] + 180.0) % 360.0 - 180.0
        assert abs(diff) < 0.01


def test_ketu_opposite_rahu():
    pos = {p.name: p.longitude for p in ephemeris.sidereal_positions(2451545.0, node_type="true")}
    assert (pos["Ketu"] - pos["Rahu"]) % 360.0 == pytest.approx(180.0)


def test_ascendant_near_sun_at_sunrise():
    # Delhi, 2000-01-01: sunrise is about 07:14 IST (01:44 UT). At sunrise the
    # Sun sits on the ascendant, so the two longitudes should nearly coincide.
    jd = time_conversion.julian_day_ut(datetime(2000, 1, 1, 1, 44, tzinfo=timezone.utc))
    asc = ephemeris.sidereal_ascendant(jd, 28.6139, 77.2090)
    sun = ephemeris.sidereal_positions(jd)[0].longitude
    assert abs((asc - sun + 180.0) % 360.0 - 180.0) < 3.0
