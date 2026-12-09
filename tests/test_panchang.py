"""Panchang rules, checked against sources that do not depend on this engine.

Independent references used:
- NASA JPL Horizons Sun/Moon longitudes (tests/fixtures/horizons_reference.json):
  tithi and karana depend only on Moon minus Sun, so they can be derived from JPL
  values without Swiss Ephemeris.
- Published astronomical instants: new moon of the 2024-04-08 total solar eclipse
  (18:21 UTC) and full moon of the 2000-01-21 total lunar eclipse (04:41 UTC).
- The civil calendar: 2000-01-01 was a Saturday.
Sunrise is only sanity-checked (Delhi, 2000-01-01, about 07:14 IST); nakshatra and
yoga end times have no independent reference yet.
"""
import json
import pathlib
from datetime import datetime, timedelta

import pytest

from astrology_engine import panchang as P
from astronomy_engine import ephemeris

DELHI = dict(tz_name="Asia/Kolkata", latitude=28.6139, longitude=77.2090)
FIXTURE = json.loads((pathlib.Path(__file__).parent / "fixtures" / "horizons_reference.json").read_text())


def at(y, m, d, hh, mm, tz="UTC", **kw):
    place = {**DELHI, **kw, "tz_name": tz}
    return P.build_panchang(datetime(y, m, d, hh, mm), **place)


def test_karana_sequence_covers_sixty_half_tithis():
    names = [P.karana_name(i) for i in range(60)]
    assert names[0] == "Kimstughna" and names[57:] == ["Shakuni", "Chatushpada", "Naga"]
    assert names[1:57] == P.MOVABLE_KARANAS * 8
    assert names[7] == "Vishti" and names[8] == "Bava"


def test_tithi_names():
    assert P.tithi_info(0) == {"number": 1, "paksha": "Shukla", "name": "Pratipada"}
    assert P.tithi_info(14) == {"number": 15, "paksha": "Shukla", "name": "Purnima"}
    assert P.tithi_info(15) == {"number": 16, "paksha": "Krishna", "name": "Pratipada"}
    assert P.tithi_info(29) == {"number": 30, "paksha": "Krishna", "name": "Amavasya"}
    assert len(P.YOGAS) == 27 and len(set(P.YOGAS)) == 27


def test_tithi_and_karana_match_jpl_horizons_longitudes():
    by_jd = {}
    for r in FIXTURE["records"]:
        by_jd.setdefault(r["jd_ut"], {})[r["body"]] = r["ecl_lon"]
    checked = 0
    for jd, bodies in by_jd.items():
        elong = (bodies["Moon"] - bodies["Sun"]) % 360.0
        if min(elong % 6.0, 6.0 - elong % 6.0) < 0.01:
            continue  # too close to a boundary for a 1-arcsecond reference to decide
        sun, moon = ephemeris.sun_moon_sidereal(jd)
        ours = (moon - sun) % 360.0
        assert int(ours / 12.0) == int(elong / 12.0)
        assert int(ours / 6.0) == int(elong / 6.0)
        checked += 1
    assert checked >= 3


def test_new_moon_of_2024_solar_eclipse():
    before, after = at(2024, 4, 8, 18, 0), at(2024, 4, 8, 18, 40)
    assert before["tithi"]["name"] == "Amavasya" and before["karana"]["name"] == "Naga"
    assert after["tithi"] == {**P.tithi_info(0), "ends": after["tithi"]["ends"]}
    assert after["karana"]["name"] == "Kimstughna"
    # Amavasya ends at the new moon itself: published instant 18:21 UTC.
    end = datetime.strptime(before["tithi"]["ends"]["utc"], "%Y-%m-%d %H:%M:%S UTC")
    assert abs(end - datetime(2024, 4, 8, 18, 21)) < timedelta(minutes=2)


def test_full_moon_of_2000_lunar_eclipse():
    before = at(2000, 1, 21, 4, 0)
    assert before["tithi"]["name"] == "Purnima"
    end = datetime.strptime(before["tithi"]["ends"]["utc"], "%Y-%m-%d %H:%M:%S UTC")
    assert abs(end - datetime(2000, 1, 21, 4, 41)) < timedelta(minutes=2)
    assert at(2000, 1, 21, 5, 30)["tithi"]["number"] == 16


def test_vara_changes_at_sunrise_not_midnight():
    noon = at(2000, 1, 1, 12, 0, tz="Asia/Kolkata")
    assert noon["vara"]["name"] == "Shanivara" and noon["vara"]["english"] == "Saturday"
    early = at(2000, 1, 1, 5, 0, tz="Asia/Kolkata")
    assert early["vara"]["name"] == "Shukravara" and early["vara"]["sunrise_date"] == "1999-12-31"
    assert "before sunrise" in early["vara_note"]


def test_delhi_sunrise_sanity():
    p = at(2000, 1, 1, 12, 0, tz="Asia/Kolkata")
    rise = datetime.strptime(p["sunrise"]["local"], "%Y-%m-%d %H:%M:%S")
    sset = datetime.strptime(p["sunset"]["local"], "%Y-%m-%d %H:%M:%S")
    assert abs(rise - datetime(2000, 1, 1, 7, 14)) < timedelta(minutes=3)
    assert rise < sset and timedelta(hours=10) < sset - rise < timedelta(hours=11)  # short winter day


def test_end_times_are_real_boundaries():
    p = at(2010, 6, 15, 9, 30, tz="Asia/Kolkata")
    for key in ("tithi", "nakshatra", "yoga", "karana"):
        end = datetime.strptime(p[key]["ends"]["utc"], "%Y-%m-%d %H:%M:%S UTC")
        just_before = at(end.year, end.month, end.day, end.hour, end.minute)  # truncated to the minute
        just_after_dt = end + timedelta(minutes=2)
        just_after = at(just_after_dt.year, just_after_dt.month, just_after_dt.day,
                        just_after_dt.hour, just_after_dt.minute)
        assert just_before[key]["number"] == p[key]["number"], key
        span = {"tithi": 30, "nakshatra": 27, "yoga": 27, "karana": 60}[key]
        assert just_after[key]["number"] == p[key]["number"] % span + 1, key
    # A karana is half a tithi: it ends no later than the tithi it belongs to.
    assert p["karana"]["ends"]["utc"] <= p["tithi"]["ends"]["utc"]


def test_nakshatra_matches_kundali_moon():
    from astrology_engine.kundali import build_kundali
    k = build_kundali(datetime(1990, 5, 15, 12, 0), **DELHI)
    p = P.build_panchang(datetime(1990, 5, 15, 12, 0), **DELHI)
    moon = next(g for g in k["grahas"] if g["name"] == "Chandra")
    assert p["nakshatra"]["name"] == moon["nakshatra"]["name"]


def test_polar_day_reports_missing_sunrise():
    assert ephemeris.next_sun_event(2460480.5, 80.0, 20.0, rise=True) is None  # late June, 80 N
    with pytest.raises(ValueError):
        P.build_panchang(datetime(2024, 6, 21, 12, 0), "UTC", 80.0, 20.0)


def test_panchang_api(client):
    body = {"date": "2000-01-01", "time": "12:00:00", "latitude": 28.6139, "longitude": 77.2090}
    r = client.post("/api/v1/panchang", json=body)
    assert r.status_code == 200
    p = r.json()
    assert p["category"] == "CALCULATED FACT" and p["vara"]["name"] == "Shanivara"
    assert p["settings"]["day_boundary"] == "sunrise to sunrise"
    assert client.post("/api/v1/panchang", json={**body, "latitude": 70}).status_code == 422
    amb = {**body, "date": "2024-11-03", "time": "01:30:00", "timezone": "America/New_York"}
    assert client.post("/api/v1/panchang", json=amb).json()["error"]["code"] == "ambiguous_local_time"
