"""KP, further Vedic calculations and Western charts (v0.32)."""
import math
import random
import threading
from datetime import date, time
from fractions import Fraction

import pytest

from astrology_engine import extras, kp, western
from astronomy_engine import ephemeris
from services import charts

BIRTH = {"birth_date": "1990-05-15", "birth_time": "10:30:00", "timezone": "Asia/Kolkata", "latitude": 28.61,
         "longitude": 77.21}
PARTNER = {**BIRTH, "birth_date": "1992-08-21", "birth_time": "05:40:00", "latitude": 25.59, "longitude": 85.14}


def natal(**kw):
    b = {"birth_date": date(1990, 5, 15), "birth_time": time(10, 30), "timezone": "Asia/Kolkata", "latitude": 28.61,
         "longitude": 77.21, "fold": None, "ayanamsha": "lahiri", "node_type": "mean", "birth_time_uncertainty_minutes": 0,
         "birth_time_accuracy": "exact", **kw}
    return charts.calculate(b)


# ---- KP ----------------------------------------------------------------------------------------

def test_kp_has_249_contiguous_divisions_on_whole_arcseconds():
    d = kp.divisions()
    assert len(d) == 249 and d[0]["start_deg"] == 0 and d[-1]["end_deg"] == 360
    assert all(abs(d[i]["end_deg"] - d[i + 1]["start_deg"]) < 1e-12 for i in range(248))
    assert all(Fraction(x["start_deg"]).limit_denominator(3600) * 3600 % 1 == 0 for x in d)
    # 27 x 9 subs plus the six that straddle a sign boundary
    assert sum(1 for i in range(248) if d[i]["sub_lord"] == d[i + 1]["sub_lord"] and d[i]["star_lord"] == d[i + 1]["star_lord"]) == 6


def test_kp_divisions_that_a_common_typed_table_gets_wrong():
    d = kp.divisions()
    assert d[171]["start_dms"] == "05°33′20″ Dhanu"
    assert d[201]["start_dms"] == "20°26′40″ Makara"
    assert d[212]["start_dms"] == "06°40′00″ Kumbha"


def test_kp_lords_match_hand_worked_values():
    # Ashwini (Ketu): first sub is Ketu for 7/120 of 13°20' = 46'40"; the next is Shukra
    assert kp.lords(0.0)["sub_lord"] == "Ketu" and kp.lords(0.77)["sub_lord"] == "Ketu"
    assert kp.lords(0.78)["sub_lord"] == "Shukra"
    # Last part of Revati (Budha's star) belongs to the sub of Shani, the last in the sequence from Budha
    x = kp.lords(359.9999)
    assert x["nakshatra"] == "Revati" and x["star_lord"] == "Budha" and x["sub_lord"] == "Shani"
    for div in kp.divisions():
        assert kp.lords((div["start_deg"] + div["end_deg"]) / 2)["sub_lord"] == div["sub_lord"]


def test_kp_horary_puts_the_ascendant_at_the_division_start():
    for n in (1, 50, 172, 249):
        h = kp.horary_cusps(n, 2461386.0, 28.61, "kp")
        assert h["check_lagna_error_arcsec"] < 0.01
        assert kp.lords(h["cusps"][0] + 1e-6)["sub_lord"] == h["division"]["sub_lord"]
    with pytest.raises(ValueError):
        kp.horary_cusps(250, 2461386.0, 28.61)


def test_cuspal_house_and_significators():
    cusps = [i * 30.0 + 5 for i in range(12)]
    assert kp.house_of(5.0, cusps) == 1 and kp.house_of(4.99, cusps) == 12 and kp.house_of(40.0, cusps) == 2
    g = [{"name": "Surya", "longitude": 10.0}, {"name": "Ketu", "longitude": 3.0}, {"name": "Mangala", "longitude": 100.0}]
    sig = kp.significators(g, cusps)
    # Surya at 10° is in Ashwini (Ketu's star); Ketu is in house 12 -> A = [12]
    assert sig["planet_wise"]["Surya"]["A"] == [12] and sig["planet_wise"]["Surya"]["B"] == [1]


def test_kp_route_and_ruling_planets(client):
    r = client.post("/api/v1/kp", json={"birth": BIRTH})
    assert r.status_code == 200, r.text
    j = r.json()
    assert len(j["planets"]) == 9 and len(j["cusps"]) == 12 and j["house_system"] == "Placidus"
    assert j["ruling_planets_at_birth"]["items"][0]["planet"] == "Mangala"  # 15 May 1990 was a Tuesday
    assert client.post("/api/v1/kp", json={"birth": {**BIRTH, "birth_time_accuracy": "unknown"}}).json()["warning"]
    h = client.post("/api/v1/kp/horary", json={"number": 172, "date": "2026-12-11", "time": "10:00:00", "latitude": 28.61,
                                                "longitude": 77.21})
    assert h.status_code == 200 and h.json()["cusps"][0]["sub_lord"] == "Rahu"
    assert client.post("/api/v1/kp/horary", json={"number": 0, "date": "2026-12-11", "time": "10:00:00", "latitude": 28.61,
                                                   "longitude": 77.21}).status_code == 422
    assert client.get("/api/v1/kp/divisions").json()["count"] == 249


# ---- further Vedic calculations -------------------------------------------------------------------

def test_ashtakavarga_tables_and_totals():
    assert {p: sum(len(v) for v in t.values()) for p, t in extras.AV.items()} == extras.AV_TOTALS
    rnd = random.Random(7)
    for _ in range(5):
        k = natal(birth_date=date(rnd.randint(1900, 2100), rnd.randint(1, 12), rnd.randint(1, 28)),
                  birth_time=time(rnd.randint(0, 23), rnd.randint(0, 59)))
        av = extras.ashtakavarga(k)
        assert av["sarvashtakavarga"]["total"] == 337
        assert all(av["bhinnashtakavarga"][p]["total"] == extras.AV_TOTALS[p] for p in extras.AV)
        assert sorted(av["sarvashtakavarga"]["by_house"]) == sorted(av["sarvashtakavarga"]["by_sign"])


def test_upagraha_identities():
    k = natal()
    up = {u["name"]: u["longitude"] for u in extras.upagrahas(k, "lahiri")["upagrahas"]}
    sun = next(g["longitude"] for g in k["grahas"] if g["name"] == "Surya")
    assert (up["Upaketu"] - (sun - 30)) % 360 == pytest.approx(0, abs=1e-9)
    assert (up["Dhuma"] + up["Vyatipata"]) % 360 == pytest.approx(0, abs=1e-9)
    assert (up["Parivesha"] - up["Vyatipata"]) % 360 == pytest.approx(180)
    # Mandi is later in the same eighth of the day as Gulika, so it lies ahead of it by less than ~40 degrees
    assert 0 < (up["Mandi"] - up["Gulika"]) % 360 < 40


def test_arudha_rules():
    k = natal()
    al = extras.arudhas(k)
    assert al[0]["rashi"] == "Vrishabha"  # Lagna Karka, lord Chandra in Dhanu: 6th from Karka, 6th again = Vrishabha
    for a in al:  # never the house itself or its 7th
        assert a["house_from_lagna"] not in (a["house"], (a["house"] + 5) % 12 + 1)


def test_tarabala_chandrabala_and_states():
    assert extras.tarabala(1, 1)["tara"] == "Janma" and extras.tarabala(1, 10)["tara"] == "Janma"
    assert extras.tarabala(5, 7) == {"count": 3, "tara": "Vipat", "favourable_in_tradition": False}
    assert extras.tarabala(27, 1)["count"] == 2
    assert extras.chandrabala(1, 6)["favourable_in_tradition"] and not extras.chandrabala(1, 8)["favourable_in_tradition"]
    fake = {"grahas": [{"name": "Surya", "longitude": 3.0}, {"name": "Budha", "longitude": 15.0, "retrograde": True},
                       {"name": "Shukra", "longitude": 14.0, "retrograde": False}, *[{"name": n, "longitude": 200.0} for n in
                                                                                    ("Chandra", "Mangala", "Guru", "Shani")]]}
    c = {x["graha"]: x for x in extras.combustion(fake)}
    assert c["Budha"]["limit"] == 12 and c["Budha"]["combust"] and not c["Shukra"]["combust"]


def test_kaal_sarp_definition():
    base = [{"name": "Rahu", "longitude": 10.0}, {"name": "Ketu", "longitude": 190.0}]
    inside = {"grahas": base + [{"name": n, "longitude": 20.0 + i * 20} for i, n in enumerate(extras.SEVEN)]}
    assert extras.kaal_sarp(inside)["present"]
    inside["grahas"][-1]["longitude"] = 250.0
    assert not extras.kaal_sarp(inside)["present"]


def test_moon_phase_matches_the_cosine_rule_and_known_dates():
    p = extras.moon_phase(2460409.264)  # 2024-04-08 18:21 UT, new moon of the total solar eclipse
    assert p["phase"] == "New Moon" and p["illuminated_percent"] < 1
    q = extras.moon_phase(2460748.788)  # 2025-03-14 06:55 UT, full moon of the lunar eclipse
    assert q["phase"] == "Full Moon" and q["illuminated_percent"] > 99
    for jd in (2451545.0, 2455000.3, 2460000.7):
        x = extras.moon_phase(jd)
        assert x["illuminated_percent"] == pytest.approx(50 * (1 - math.cos(math.radians(x["elongation"]))), abs=1.0)


def test_extras_route_and_panchang_moon_phase(client):
    r = client.post("/api/v1/charts/extras", json=BIRTH)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ashtakavarga"]["sarvashtakavarga"]["total"] == 337 and len(j["arudha"]) == 12
    assert {u["name"] for u in j["upagrahas"]["upagrahas"]} >= {"Gulika", "Mandi", "Dhuma", "Upaketu"}
    p = client.post("/api/v1/panchang", json={"date": "2026-12-11", "time": "09:00:00", "latitude": 25.59, "longitude": 85.14})
    assert p.json()["moon_phase"]["waxing"] is True


# ---- Western ------------------------------------------------------------------------------------

def test_western_positions_at_j2000():
    pos = {p["name"]: p for p in western.positions(2451545.0)}
    assert pos["Sun"]["sign"] == "Capricorn" and pos["Sun"]["longitude"] == pytest.approx(280.37, abs=0.01)
    assert pos["Moon"]["sign"] == "Scorpio"


def test_house_systems_against_their_definitions():
    jd, lat, lon = 2451545.0, 28.61, 77.21
    eq = western.houses(jd, lat, lon, "equal")
    asc = eq["ascendant"]
    assert all(c["longitude"] == pytest.approx((asc + 30 * i) % 360, abs=1e-6) for i, c in enumerate(eq["cusps"]))
    ws = western.houses(jd, lat, lon, "whole_sign")
    assert ws["cusps"][0]["longitude"] == pytest.approx(asc // 30 * 30)
    po = western.houses(jd, lat, lon, "porphyry")
    mc = po["mc"]
    quad = (asc - mc) % 360
    assert po["cusps"][10]["longitude"] == pytest.approx((mc + quad / 3) % 360, abs=1e-6)
    pl = western.houses(jd, lat, lon, "placidus")
    assert pl["cusps"][0]["longitude"] == pytest.approx(asc) and pl["cusps"][9]["longitude"] == pytest.approx(mc)
    assert western.houses(jd, 70.0, 20.0, "placidus")["note"]


def test_aspects_pick_the_closest_and_know_applying():
    a = {"name": "A", "longitude": 0.0, "speed": 1.0}
    b = {"name": "B", "longitude": 119.0, "speed": 0.0}
    x = western.aspect_between(a, b)
    assert x["aspect"] == "trine" and x["orb"] == pytest.approx(1.0) and x["applying"] is False
    b["longitude"] = 121.0
    assert western.aspect_between(a, b)["applying"] is True
    assert western.aspect_between(a, {"name": "C", "longitude": 51.5, "speed": 0})["aspect"] == "septile"
    assert western.aspect_between(a, {"name": "D", "longitude": 100.0, "speed": 0}) is None


def test_lots_composite_and_davison():
    lots = western.lots(asc=0.0, sun=270.0, moon=100.0)  # Sun in the upper half: day chart
    assert lots["sect"] == "day" and lots["fortune"]["longitude"] == pytest.approx(190.0)
    assert western.lots(asc=0.0, sun=90.0, moon=100.0)["sect"] == "night"
    c = western.composite([{"name": "Sun", "longitude": 350.0}], [{"name": "Sun", "longitude": 20.0}])
    assert c[0]["longitude"] == pytest.approx(5.0)
    lat, lon = western.davison_place(0, 179, 0, -179)
    assert lat == pytest.approx(0) and abs(lon) == pytest.approx(180)
    lat, lon = western.davison_place(10, 20, 10, 20)
    assert (lat, lon) == (pytest.approx(10), pytest.approx(20))


def test_progressions_follow_a_day_for_a_year():
    jd = 2451545.0
    p = western.progressions(jd, jd + 30 * western.TROPICAL_YEAR, 28.61, 77.21)
    assert p["age_years"] == pytest.approx(30) and p["progressed_julian_day"] == pytest.approx(jd + 30)
    assert 28 < p["solar_arc_degrees"] < 32


def test_western_routes(client):
    w = client.post("/api/v1/western", json={"birth": BIRTH, "house_system": "koch"})
    assert w.status_code == 200 and w.json()["houses"]["system"] == "koch" and len(w.json()["positions"]) == 12
    s = client.post("/api/v1/western/synastry", json={"a": BIRTH, "b": PARTNER})
    assert s.status_code == 200 and len(s.json()["composite"]) == 10 and "score" not in s.json()
    p = client.post("/api/v1/western/progressions", json={"birth": BIRTH, "target_date": "2026-12-11"})
    assert p.status_code == 200 and 36 < p.json()["age_years"] < 37
    assert client.post("/api/v1/western/progressions", json={"birth": BIRTH, "target_date": "1980-01-01"}).status_code == 422
    assert client.post("/api/v1/western", json={"birth": BIRTH, "house_system": "astrology"}).status_code == 422


# ---- concurrency ------------------------------------------------------------------------------------

def test_parallel_requests_with_different_ayanamshas_do_not_mix():
    jd = 2451545.0
    ref = {a: ephemeris.sidereal_positions(jd, a)[1].longitude for a in ("lahiri", "kp_new", "true_chitra")}
    bad = []

    def run(a):
        for _ in range(400):
            if abs(ephemeris.sidereal_positions(jd, a)[1].longitude - ref[a]) > 1e-9:
                bad.append(a)
    ts = [threading.Thread(target=run, args=(a,)) for a in list(ref) * 2]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not bad and len({round(v, 6) for v in ref.values()}) == 3
