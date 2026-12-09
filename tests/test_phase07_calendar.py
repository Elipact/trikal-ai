"""Phase 07: hora, lunar month (adhika), tithi at sunrises, eclipses, Varshaphal, Yogini dasha.

Independent references, quoted from memory of published almanacs and eclipse catalogues (not
fetched from a stored file):
  Adhika masa: Shravana 2023 (about 18 July - 16 August), Jyeshtha 2026 (about 17 May - 15 June).
  Paush Purnima: 25 January 2024.
  Eclipses (greatest, UTC): 2024-03-25 07:13 penumbral lunar; 2024-04-08 18:17 total solar;
  2024-09-18 02:44 partial lunar; 2024-10-02 18:45 annular solar; 2025-03-14 06:59 total lunar;
  2025-03-29 10:47 partial solar; 2025-09-07 18:12 total lunar; 2025-09-21 19:42 partial solar.
"""
from datetime import date, datetime, timedelta, timezone

import pytest

from astrology_engine import dasha, panchang as P, transits as T
from astronomy_engine import ephemeris, time_conversion

DELHI = (28.6139, 77.2090)
BIRTH = {"birth_date": "2000-01-01", "birth_time": "12:00:00", "timezone": "Asia/Kolkata",
         "latitude": DELHI[0], "longitude": DELHI[1]}


def jd(*a):
    return time_conversion.julian_day_ut(datetime(*a, tzinfo=timezone.utc))


def utc(j):
    return P._jd_to_utc(j).replace(tzinfo=None)


# ---- lunar month --------------------------------------------------------------------------------

@pytest.mark.parametrize("when,name,adhika", [
    ((2023, 7, 25), "Shravana", True), ((2023, 8, 25), "Shravana", False),
    ((2026, 5, 25), "Jyeshtha", True), ((2026, 6, 25), "Jyeshtha", False),
    ((2024, 1, 25), "Pausha", False), ((2024, 4, 20), "Chaitra", False),
])
def test_lunar_month_and_adhika_months_match_published_years(when, name, adhika):
    m = P.lunar_month(jd(*when))
    assert (m["name"], m["adhika"]) == (name, adhika)


def test_adhika_month_boundaries():
    m = P.lunar_month(jd(2023, 7, 25))
    assert abs(utc(m["start_jd"]) - datetime(2023, 7, 18)) < timedelta(days=1)
    assert abs(utc(m["end_jd"]) - datetime(2023, 8, 16)) < timedelta(days=1)
    # the new moon really is a new moon: elongation zero to well under a second of motion
    sun, moon = ephemeris.sun_moon_sidereal(m["start_jd"])
    assert abs((moon - sun + 180) % 360 - 180) < 0.001


def test_twelve_or_thirteen_months_a_year_and_names_in_order():
    names, t = [], jd(2023, 1, 1)
    for _ in range(13):
        m = P.lunar_month(t)
        names.append((m["name"], m["adhika"]))
        t = m["end_jd"] + 1
    plain = [n for n, a in names if not a]
    idx = [P.MASAS.index(n) for n in plain]
    assert all((b - a) % 12 == 1 for a, b in zip(idx, idx[1:]))
    assert sum(a for _, a in names) == 1                         # 2023 had one adhika month


# ---- hora and tithi at sunrise -----------------------------------------------------------------

def test_hora_sequence_and_the_next_days_lord():
    p = P.build_panchang(datetime(2024, 1, 25, 12), "Asia/Kolkata", *DELHI)   # a Thursday
    h = p["hora"]
    assert len(h) == 24 and h[0]["lord"] == "Guru" and h[0]["start"] == p["sunrise"]
    assert h[11]["end"] == p["sunset"] and h[12]["start"] == p["sunset"] and h[23]["end"] == p["next_sunrise"]
    order = P.HORA_ORDER
    assert all(order.index(b["lord"]) == (order.index(a["lord"]) + 1) % 7 for a, b in zip(h, h[1:]))
    # the 25th hora would belong to Friday's lord: 24 steps along the seven-fold order
    assert order[(order.index("Guru") + 24) % 7] == "Shukra"
    assert sum(x["contains_requested_time"] for x in h) == 1
    assert "no hora is judged" in p["hora_note"]


def test_every_weekday_starts_with_its_own_lord():
    for day in range(22, 29):                                      # 22-28 January 2024, Monday-Sunday
        p = P.build_panchang(datetime(2024, 1, day, 12), "Asia/Kolkata", *DELHI)
        assert p["hora"][0]["lord"] == P.VARA_LORDS[date(2024, 1, day).weekday()]


def test_paush_purnima_and_kshaya_vriddhi_flags():
    p = P.build_panchang(datetime(2024, 1, 25, 12), "Asia/Kolkata", *DELHI)
    assert p["lunar_month"]["name"] == "Pausha" and p["tithi_at_sunrises"]["at_sunrise"]["name"] == "Purnima"
    seen = {"vriddhi": 0, "kshaya": 0, "plain": 0}
    for i in range(60):
        d = datetime(2024, 1, 1, 12) + timedelta(days=i)
        s = P.build_panchang(d, "Asia/Kolkata", *DELHI)["tithi_at_sunrises"]
        gap = (s["at_next_sunrise"]["number"] - s["at_sunrise"]["number"]) % 30
        assert gap in (0, 1, 2)
        assert s["vriddhi"] == (gap == 0) and (s["kshaya_tithi"] is not None) == (gap == 2)
        seen["vriddhi" if gap == 0 else "kshaya" if gap == 2 else "plain"] += 1
    # two lunar months: about 59 tithis over 60 sunrises, so kshaya days roughly match vriddhi days plus one or two
    assert seen["kshaya"] >= 1 and seen["vriddhi"] >= 1 and seen["plain"] > 40


def test_panchang_api_has_the_new_fields(client):
    r = client.post("/api/v1/panchang", json={"date": "2023-07-25", "time": "12:00:00", "timezone": "Asia/Kolkata",
                                              "latitude": DELHI[0], "longitude": DELHI[1]}).json()
    assert r["lunar_month"]["name"] == "Shravana" and r["lunar_month"]["adhika"] is True
    assert len(r["hora"]) == 24 and r["tithi_at_sunrises"]["at_sunrise"]["paksha"] in ("Shukla", "Krishna")
    assert not any("Hora" in x or "Kshaya" in x for x in r["not_calculated"])


# ---- eclipses -----------------------------------------------------------------------------------

PUBLISHED = [((2024, 3, 25, 7, 13), "Chandra", "penumbral"), ((2024, 4, 8, 18, 17), "Surya", "total"),
             ((2024, 9, 18, 2, 44), "Chandra", "partial"), ((2024, 10, 2, 18, 45), "Surya", "annular"),
             ((2025, 3, 14, 6, 59), "Chandra", "total"), ((2025, 3, 29, 10, 47), "Surya", "partial"),
             ((2025, 9, 7, 18, 12), "Chandra", "total"), ((2025, 9, 21, 19, 42), "Surya", "partial")]


def test_eclipses_match_published_catalogue():
    got = T.eclipses(jd(2024, 1, 1), jd(2026, 1, 1))
    assert len(got) == len(PUBLISHED)
    for e, (when, body, kind) in zip(got, PUBLISHED):
        assert (e["body"], e["eclipse_type"]) == (body, kind)
        assert abs(utc(e["jd_ut"]) - datetime(*when)) < timedelta(minutes=5), e["utc"]


def test_eclipse_geometry():
    for e in T.eclipses(jd(2024, 1, 1), jd(2026, 1, 1)):
        sun, moon = ephemeris.sun_moon_sidereal(e["jd_ut"])
        sep = abs((moon - sun + 180) % 360 - 180)
        assert sep < 1.0 if e["body"] == "Surya" else sep > 179.0   # new moon for solar, full moon for lunar


def test_calendar_lists_eclipses_with_houses(client):
    c = client.post("/api/v1/transits/calendar", json={"birth": BIRTH, "year": 2024}).json()
    ecl = [e for e in c["events"] if e["kind"] == "eclipse"]
    assert [(e["graha"], e["eclipse_type"]) for e in ecl] == [(b, k) for _, b, k in PUBLISHED[:4]]
    # 2024-04-08 solar eclipse: Sun in Meena (sidereal) -> 6th from natal Moon in Tula, 1st from Lagna Meena
    tse = ecl[1]
    assert tse["rashi"] == "Meena" and (tse["house_from_moon"], tse["house_from_lagna"]) == (6, 1)
    assert any("visible" in x for x in c["not_calculated"])


# ---- Varshaphal ---------------------------------------------------------------------------------

def test_solar_return_matches_the_natal_sun_and_recurs_every_sidereal_year(client):
    r = [client.post("/api/v1/varshaphal", json={"birth": BIRTH, "year": y}).json() for y in (2024, 2025)]
    for v in r:
        assert v["category"] == "CALCULATED FACT"
        assert abs(v["return_sun_longitude"] - v["natal_sun_longitude"]) < 1e-5
    a = datetime.strptime(r[0]["return_moment"]["utc"], "%Y-%m-%d %H:%M:%S UTC")
    b = datetime.strptime(r[1]["return_moment"]["utc"], "%Y-%m-%d %H:%M:%S UTC")
    assert abs((b - a).total_seconds() / 86400 - 365.2564) < 0.02
    assert a.date() in (date(2023, 12, 31), date(2024, 1, 1), date(2024, 1, 2))


def test_muntha_advances_one_sign_a_year(client):
    # natal Lagna Meena: 24 completed years -> Meena again; 25 -> Mesha
    v24 = client.post("/api/v1/varshaphal", json={"birth": BIRTH, "year": 2024}).json()
    v25 = client.post("/api/v1/varshaphal", json={"birth": BIRTH, "year": 2025}).json()
    assert (v24["years_completed"], v24["muntha"]["rashi"]) == (24, "Meena")
    assert (v25["years_completed"], v25["muntha"]["rashi"]) == (25, "Mesha")
    lagna = v25["varsha_lagna"]["rashi_index"]
    assert v25["muntha"]["house_from_varsha_lagna"] == (1 - lagna) % 12 + 1
    assert any("Varsheshwara" in x for x in v25["not_calculated"])


def test_varshaphal_place_and_validation(client):
    mum = client.post("/api/v1/varshaphal", json={"birth": BIRTH, "year": 2024, "latitude": 19.076, "longitude": 72.8777,
                                                  "timezone": "Asia/Kolkata"}).json()
    dl = client.post("/api/v1/varshaphal", json={"birth": BIRTH, "year": 2024}).json()
    assert mum["return_moment"]["utc"] == dl["return_moment"]["utc"]          # the moment does not depend on place
    assert mum["place"]["latitude"] == 19.076
    for bad in ({"year": 2000}, {"year": 1999}, {"year": 2121}, {"year": 2024, "latitude": 80}, {"year": 2024, "x": 1}):
        assert client.post("/api/v1/varshaphal", json={"birth": BIRTH, **bad}).status_code == 422
    leap = {**BIRTH, "birth_date": "2000-02-29"}
    v = client.post("/api/v1/varshaphal", json={"birth": leap, "year": 2023}).json()
    assert v["return_moment"]["utc"][:7] in ("2023-02", "2023-03")


# ---- Yogini dasha -------------------------------------------------------------------------------

def moon_in(nak_number, fraction=0.5):
    return (nak_number - 1 + fraction) * 360 / 27


@pytest.mark.parametrize("nak,first", [(1, "Bhramari"), (6, "Mangala"), (7, "Pingala"), (13, "Sankata"),
                                       (15, "Pingala"), (27, "Ulka")])
def test_first_yogini_from_the_birth_nakshatra(nak, first):
    assert dasha.yogini(moon_in(nak), datetime(2000, 1, 1))["birth_yogini"] == first


def test_yogini_balance_cycle_and_sub_periods():
    birth = datetime(2000, 1, 1, 6, 30)
    y = dasha.yogini(196.7117, birth)                    # Swati, 75.3% elapsed, Pingala (2 years)
    assert (y["birth_nakshatra_number"], y["birth_yogini"]) == (15, "Pingala")
    assert y["balance_at_birth_years"] == pytest.approx(2 * (1 - (196.7117 - 14 * 360 / 27) / (360 / 27)), abs=1e-4)
    m = y["mahadashas"]
    assert len(m) == 24 and sum(x["years"] for x in m[:8]) == 36
    first_end = datetime.strptime(m[0]["end"], "%Y-%m-%d %H:%M UTC")
    assert abs((first_end - birth).total_seconds() / 86400 / 365.25 - y["balance_at_birth_years"]) < 0.001
    for p in m:
        assert p["antardashas"][0]["yogini"] == p["yogini"]
        assert p["antardashas"][0]["start"] == p["start"] and p["antardashas"][-1]["end"] == p["end"]
        s = datetime.strptime(p["antardashas"][1]["start"], "%Y-%m-%d %H:%M UTC")
        e = datetime.strptime(p["antardashas"][1]["end"], "%Y-%m-%d %H:%M UTC")
        nxt = dasha.YOGINIS[[n for n, _, _ in dasha.YOGINIS].index(p["yogini"]) + 1 if p["yogini"] != "Sankata" else 0]
        assert abs((e - s).total_seconds() / 86400 - p["years"] * nxt[2] / 36 * 365.25) < 0.002
    assert "not yet compared" in y["verification"]


def test_kundali_includes_yogini(client):
    k = client.post("/api/v1/charts/calculate", json=BIRTH).json()
    assert k["yogini_dasha"]["birth_yogini"] == "Pingala"
