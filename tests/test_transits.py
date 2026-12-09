"""Transit engine checks.

Independent references: sidereal (Lahiri) sign-ingress dates of Saturn and Jupiter as
published in Indian almanacs and widely reported:
  Saturn -> Makara 2020-01-24; -> Kumbha 2022-04-29; back to Makara 2022-07-12 (retrograde);
  -> Kumbha 2023-01-17; -> Meena 2025-03-29.
  Jupiter -> Mesha 2023-04-22; -> Vrishabha 2024-05-01; -> Mithuna 2025-05-14.
Published dates are calendar days in Indian time and almanacs differ slightly in ayanamsha,
so the tolerance is 1.5 days. These dates are quoted from memory of published almanacs,
not fetched from a stored source file.
"""
from datetime import datetime, timedelta, timezone

import pytest

from astrology_engine import transits as T
from astronomy_engine import time_conversion

ME, VR, MI, KA, SI, KN, TU, VS, DH, MK, KU, MN = range(12)
TOL = timedelta(days=1.5)


def jd(y, m, d):
    return time_conversion.julian_day_ut(datetime(y, m, d, tzinfo=timezone.utc))


def when(event):
    return T.jd_to_utc(event["jd_ut"]).replace(tzinfo=None)


def test_house_counting_is_inclusive():
    assert T.house_from(KU, KU) == 1 and T.house_from(MN, KU) == 2 and T.house_from(MK, KU) == 12
    assert T.house_from(ME, MN) == 2 and T.house_from(MN, ME) == 12


def test_saturn_ingresses_match_published_dates():
    ev = T.sign_ingresses("Shani", jd(2019, 6, 1), jd(2025, 12, 1))
    got = [(e["to_rashi"], e["motion"], when(e)) for e in ev]
    expected = [("Makara", "direct", datetime(2020, 1, 24)), ("Kumbha", "direct", datetime(2022, 4, 29)),
                ("Makara", "retrograde", datetime(2022, 7, 12)), ("Kumbha", "direct", datetime(2023, 1, 17)),
                ("Meena", "direct", datetime(2025, 3, 29))]
    assert [(g[0], g[1]) for g in got] == [(e[0], e[1]) for e in expected], got
    for g, e in zip(got, expected):
        assert abs(g[2] - e[2]) < TOL, (g, e)


def test_jupiter_ingresses_match_published_dates():
    ev = [e for e in T.sign_ingresses("Guru", jd(2023, 1, 1), jd(2025, 6, 30))]
    got = {e["to_rashi"]: when(e) for e in ev if e["motion"] == "direct"}
    for rashi, date in (("Mesha", datetime(2023, 4, 22)), ("Vrishabha", datetime(2024, 5, 1)),
                        ("Mithuna", datetime(2025, 5, 14))):
        assert abs(got[rashi] - date) < TOL, (rashi, got[rashi])


def test_ingress_instant_is_a_real_boundary():
    for e in T.sign_ingresses("Mangala", jd(2024, 1, 1), jd(2024, 12, 31)):
        before = T._sign(e["jd_ut"] - 1e-4, "Mangala", "lahiri", "mean")
        after = T._sign(e["jd_ut"] + 1e-4, "Mangala", "lahiri", "mean")
        assert (before + 1, after + 1) == (e["from_rashi_index"], e["to_rashi_index"])


def test_sun_makes_twelve_ingresses_a_year_and_moon_about_thirteen_per_month_cycle():
    assert len(T.sign_ingresses("Surya", jd(2024, 1, 1), jd(2025, 1, 1))) == 12
    moon = T.sign_ingresses("Chandra", jd(2024, 1, 1), jd(2024, 1, 1) + 27.3217 * 3)
    assert len(moon) in (35, 36, 37)  # three sidereal months = 36 sign changes
    assert all(e["motion"] == "direct" for e in moon)


def test_mean_node_always_moves_backward():
    ev = T.sign_ingresses("Rahu", jd(2020, 1, 1), jd(2026, 1, 1))
    assert len(ev) >= 3 and all(e["motion"] == "retrograde" for e in ev)
    gaps = [(b["jd_ut"] - a["jd_ut"]) / 365.25 for a, b in zip(ev, ev[1:])]
    assert all(abs(g - 18.6 / 12) < 0.02 for g in gaps)  # 18.6-year nodal cycle / 12 signs


def test_snapshot_houses_and_ketu_opposition():
    rows = {r["name"]: r for r in T.snapshot(jd(2024, 1, 1), KU, ME)}
    assert rows["Shani"]["rashi"] == "Kumbha" and rows["Shani"]["house_from_moon"] == 1
    assert rows["Shani"]["house_from_lagna"] == 11
    assert (rows["Ketu"]["longitude"] - rows["Rahu"]["longitude"]) % 360 == pytest.approx(180.0)
    assert rows["Rahu"]["retrograde"] is None and isinstance(rows["Surya"]["retrograde"], bool)


@pytest.mark.parametrize("moon,sade,dhaiya", [
    (KU, "peak", None), (MN, "rising", None), (MK, "setting", None),
    (VS, None, "Kantaka"), (KA, None, "Ashtama"), (SI, None, None), (ME, None, None),
])
def test_saturn_status_on_2024_01_01(moon, sade, dhaiya):
    s = T.saturn_status(KU, moon)  # Saturn was in Kumbha on 2024-01-01
    assert s["sade_sati"] == bool(sade) and s["dhaiya"] == bool(dhaiya)
    if sade:
        assert s["sade_sati_phase"].startswith(sade)
    if dhaiya:
        assert s["dhaiya_type"].startswith(dhaiya)


def test_sade_sati_spans_for_kumbha_moon():
    periods = T.saturn_periods(KU, jd(2019, 1, 1), jd(2030, 1, 1))
    spans = T.sade_sati_spans(periods)
    fmt = "%Y-%m-%d %H:%M:%S UTC"
    # The 2022 retrograde dip Kumbha -> Makara -> Kumbha stays inside the three signs: one span.
    # In 2027 Saturn enters Mesha (outside), returns to Meena, and leaves for good in Feb 2028,
    # so strictly by sign position there is a second short span. Published almanac dates:
    # Mesha 2027-06-03, back to Meena 2027-10-20, Mesha 2028-02-23.
    assert len(spans) == 2
    assert abs(datetime.strptime(spans[0]["from_utc"], fmt) - datetime(2020, 1, 24)) < TOL
    assert abs(datetime.strptime(spans[0]["to_utc"], fmt) - datetime(2027, 6, 3)) < TOL
    assert abs(datetime.strptime(spans[1]["from_utc"], fmt) - datetime(2027, 10, 20)) < TOL
    assert abs(datetime.strptime(spans[1]["to_utc"], fmt) - datetime(2028, 2, 23)) < TOL
    assert not any(s["starts_at_window_edge"] or s["ends_at_window_edge"] for s in spans)
    # Periods tile the window with no gaps.
    assert all(a["to_utc"] == b["from_utc"] for a, b in zip(periods, periods[1:]))


def test_window_edges_are_flagged_not_reported_as_ingresses():
    periods = T.saturn_periods(KU, jd(2024, 1, 1), jd(2024, 6, 1))
    assert len(periods) == 1 and periods[0]["starts_at_window_edge"] and periods[0]["ends_at_window_edge"]
    span = T.sade_sati_spans(periods)[0]
    assert span["starts_at_window_edge"] and span["ends_at_window_edge"]


BIRTH = {"birth_date": "2000-01-01", "birth_time": "12:00:00", "timezone": "Asia/Kolkata",
         "latitude": 28.6139, "longitude": 77.2090}


def test_transit_api(client):
    r = client.post("/api/v1/transits", json={"birth": BIRTH, "transit_date": "2024-01-01", "horizon_years": 5})
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["category"] == "CALCULATED FACT" and t["natal_reference"]["moon_rashi"] == "Tula"
    saturn = next(p for p in t["positions"] if p["name"] == "Shani")
    # Natal Moon in Tula; Saturn in Kumbha is the 5th from it: neither Sade Sati nor Dhaiya.
    assert saturn["rashi"] == "Kumbha" and saturn["house_from_moon"] == 5
    assert t["saturn_now"] == {"saturn_house_from_moon": 5, "sade_sati": False, "sade_sati_phase": None,
                               "dhaiya": False, "dhaiya_type": None}
    assert t["ingresses"]["Shani"][0]["to_rashi"] == "Meena"
    assert t["ingresses"]["Shani"][0]["utc"].startswith("2025-03-29")
    assert "jd_ut" not in t["ingresses"]["Shani"][0]
    assert t["saturn_periods"][0]["starts_at_window_edge"] is True
    assert "no effect" in t["label_note"]


def test_transit_api_validation(client):
    def code(**kw):
        r = client.post("/api/v1/transits", json={"birth": BIRTH, "transit_date": "2024-01-01", **kw})
        return r.status_code, r.json()["error"]["code"]
    assert code(horizon_years=61) == (422, "invalid_input")
    assert code(transit_date="2190-01-01", horizon_years=20) == (422, "unsupported_date")
    assert code(transit_timezone="Nope/Zone") == (422, "unknown_timezone")
    assert code(transit_date="2024-03-10", transit_time="02:30:00",
                transit_timezone="America/New_York") == (422, "nonexistent_local_time")


# ---- transit-to-natal aspects and the running Dasha -----------------------------------------
# Hand derivation for the fictional birth (Lagna Meena; natal Guru and Shani in Mesha, Chandra in
# Tula, Surya and Budha in Dhanu, Shukra in Vrishchika) on 2024-01-01, when Shani is in Kumbha and
# Guru in Mesha (see the published ingress dates above):
#   Shani from Kumbha: 3rd Mesha (house 2: natal Guru, Shani), 7th Simha (house 6), 10th Vrishchika (house 9: Shukra)
#   Guru from Mesha:   5th Simha (house 6), 7th Tula (house 8: Chandra), 9th Dhanu (house 10: Surya, Budha)

def test_transit_drishti_matches_hand_derivation(client):
    t = client.post("/api/v1/transits", json={"birth": BIRTH, "transit_date": "2024-01-01", "horizon_years": 1}).json()
    rows = {r["graha"]: [(a["count_from_graha"], a["rashi"], a["house"], sorted(a["grahas"])) for a in r["aspects"]]
            for r in t["transit_drishti"]["table"]}
    assert rows["Shani"] == [(3, "Mesha", 2, ["Guru", "Shani"]), (7, "Simha", 6, []), (10, "Vrishchika", 9, ["Shukra"])]
    assert rows["Guru"] == [(5, "Simha", 6, []), (7, "Tula", 8, ["Chandra"]), (9, "Dhanu", 10, ["Budha", "Surya"])]
    assert set(rows) == {"Surya", "Chandra", "Budha", "Shukra", "Mangala", "Guru", "Shani"}   # no Rahu/Ketu rows
    assert "natal" in t["transit_drishti"]["convention"]
    assert not any("transiting and natal" in x for x in t["not_calculated"])


def test_running_dasha_five_levels_nest_and_follow_the_proportions(client):
    r = client.post("/api/v1/dasha/running", json={"birth": BIRTH, "at_date": "2024-01-01"})
    assert r.status_code == 200, r.text
    d = r.json()
    levels = d["levels"]
    assert [x["level"] for x in levels] == ["mahadasha", "antardasha", "pratyantardasha", "sookshmadasha", "pranadasha"]
    years = {"Ketu": 7, "Shukra": 20, "Surya": 6, "Chandra": 10, "Mangala": 7, "Rahu": 18, "Guru": 16, "Shani": 19, "Budha": 17}
    # each level lasts parent x lord-years / 120, to within the minute the dates are printed at
    expected = years[levels[0]["lord"]] * 365.25
    for lv in levels:
        if lv is not levels[0]:
            expected = expected * years[lv["lord"]] / 120
        assert abs(lv["duration_days"] - expected) < 0.002, lv
    for outer, inner in zip(levels, levels[1:]):
        assert outer["start"] <= inner["start"] and inner["end"] <= outer["end"]
    for lv in levels:
        assert lv["start"] <= "2024-01-01 12:00 UTC" < lv["end"]
    # agrees with the three-level table of the Kundali
    from astrology_engine.kundali import build_kundali
    k = build_kundali(datetime(2000, 1, 1, 12, 0), "Asia/Kolkata", 28.6139, 77.2090)
    maha = next(m for m in k["vimshottari_dasha"]["mahadashas"] if m["start"] <= "2024-01-01 12:00 UTC" < m["end"])
    antar = next(a for a in maha["antardashas"] if a["start"] <= "2024-01-01 12:00 UTC" < a["end"])
    prat = next(p for p in antar["pratyantardashas"] if p["start"] <= "2024-01-01 12:00 UTC" < p["end"])
    for row, ref in zip(levels, (maha, antar, prat)):
        assert (row["lord"], row["start"], row["end"]) == (ref["lord"], ref["start"], ref["end"])


def test_running_dasha_states_how_far_birth_time_error_moves_it(client):
    d = client.post("/api/v1/dasha/running", json={"birth": BIRTH, "at_date": "2024-01-01"}).json()
    # Birth Mahadasha is Rahu (18 years); the Moon covers one nakshatra (13.333 degrees) in about a day,
    # so one minute of birth time is roughly 18 x 365.25 / 1440 = 4.6 days, scaled by the Moon's speed that day.
    assert 3.5 < d["shift_days_per_minute_of_birth_time_error"] < 5.5
    by = {x["level"]: x for x in d["levels"]}
    assert by["mahadasha"]["resolvable"] is True and by["pranadasha"]["resolvable"] is False
    wide = client.post("/api/v1/dasha/running",
                       json={"birth": {**BIRTH, "birth_time_uncertainty_minutes": 30}, "at_date": "2024-01-01"}).json()
    marks = [x["resolvable"] for x in wide["levels"]]
    assert marks[0] is True and marks[-2:] == [False, False]
    assert marks == sorted(marks, reverse=True)          # once a level is too short, deeper ones are too


def test_running_dasha_refuses_moments_outside_the_cycle(client):
    for when in ("1999-12-31", "2150-01-01"):
        r = client.post("/api/v1/dasha/running", json={"birth": BIRTH, "at_date": when})
        assert r.status_code == 422 and r.json()["error"]["field"] == "at_date"
    t = client.post("/api/v1/transits", json={"birth": BIRTH, "transit_date": "1990-01-01", "horizon_years": 1}).json()
    assert t["running_dasha"]["available"] is False and "before the birth" in t["running_dasha"]["reason"]


def test_running_dasha_at_a_boundary_belongs_to_the_period_that_starts(client):
    from astrology_engine import dasha
    from datetime import datetime as DT
    birth = DT(2000, 1, 1, 6, 30)
    table = dasha.vimshottari(196.7117, birth)
    second = table["mahadashas"][1]
    at = DT.strptime(second["start"], "%Y-%m-%d %H:%M UTC")
    # printed dates are rounded down to the minute, so step one minute in to be past the true boundary
    out = dasha.running(196.7117, birth, at + timedelta(minutes=1))
    assert out["levels"][0]["lord"] == second["lord"] and out["levels"][1]["lord"] == second["lord"]
    assert [x["lord"] for x in out["levels"][1:]] == [second["lord"]] * 4


# ---- stations and the transit calendar --------------------------------------------------------
# Independent reference: retrograde and direct dates for 2024 as published in almanacs and
# astronomy calendars (quoted from memory, not fetched from a stored file; tolerance 1.5 days):
#   Mercury: retrograde Apr 1, direct Apr 25; retrograde Aug 5, direct Aug 28; retrograde Nov 26, direct Dec 15
#   Saturn:  retrograde Jun 29, direct Nov 15.   Jupiter: retrograde Oct 9, direct Feb 4 2025.
#   Mars:    retrograde Dec 6-7, direct Feb 24 2025.   Venus: no station in 2024.

def near(event, y, m, d):
    return abs(when(event) - datetime(y, m, d, 12)) <= TOL


def test_stations_match_published_2024_dates():
    a, b = jd(2024, 1, 10), jd(2025, 3, 1)
    mercury = T.stations("Budha", a, b)
    assert [e["turns"] for e in mercury[:6]] == ["retrograde", "direct"] * 3
    for e, (m, d) in zip(mercury, [(4, 1), (4, 25), (8, 5), (8, 28), (11, 26), (12, 15)]):
        assert near(e, 2024, m, d), e["utc"]
    saturn = T.stations("Shani", a, jd(2025, 1, 1))
    assert [e["turns"] for e in saturn] == ["retrograde", "direct"]
    assert near(saturn[0], 2024, 6, 29) and near(saturn[1], 2024, 11, 15)
    jupiter = T.stations("Guru", a, b)
    assert near(jupiter[0], 2024, 10, 9) and near(jupiter[1], 2025, 2, 4)
    mars = T.stations("Mangala", a, b)
    assert near(mars[0], 2024, 12, 7) and near(mars[1], 2025, 2, 24)
    assert T.stations("Shukra", jd(2024, 1, 1), jd(2025, 1, 1)) == []


def test_a_station_is_a_real_change_of_direction():
    from astronomy_engine import ephemeris
    for e in T.stations("Shani", jd(2024, 1, 1), jd(2025, 1, 1)):
        before = ephemeris.sidereal_longitude(e["jd_ut"] - 0.5, "Shani", "lahiri", "mean")[1]
        after = ephemeris.sidereal_longitude(e["jd_ut"] + 0.5, "Shani", "lahiri", "mean")[1]
        assert (before > 0) == (e["turns"] == "retrograde") and (after < 0) == (e["turns"] == "retrograde")
    with pytest.raises(ValueError):
        T.stations("Surya", jd(2024, 1, 1), jd(2025, 1, 1))
    with pytest.raises(ValueError):
        T.stations("Shani", jd(2025, 1, 1), jd(2024, 1, 1))


def test_transit_calendar_for_a_year(client):
    r = client.post("/api/v1/transits/calendar", json={"birth": BIRTH, "year": 2024})
    assert r.status_code == 200, r.text
    c = r.json()
    ev = c["events"]
    assert c["category"] == "CALCULATED FACT" and c["moon_included"] is False
    assert [e["utc"] for e in ev] == sorted(e["utc"] for e in ev)
    assert all(e["utc"].startswith("2024-") for e in ev) and "jd_ut" not in ev[0]
    ing = [e for e in ev if e["kind"] == "ingress"]
    assert sum(e["graha"] == "Surya" for e in ing) == 12
    assert not any(e["graha"] == "Chandra" and e["kind"] != "eclipse" for e in ev)
    assert not any(e["graha"] == "Shani" for e in ing)                  # Shani stays in Kumbha all of 2024
    guru = [e for e in ing if e["graha"] == "Guru"]
    # Natal Moon Tula, Lagna Meena: Vrishabha is the 8th from Tula and the 3rd from Meena.
    assert len(guru) == 1 and guru[0]["utc"].startswith("2024-05-01") and guru[0]["rashi"] == "Vrishabha"
    assert (guru[0]["house_from_moon"], guru[0]["house_from_lagna"]) == (8, 3)
    st = [(e["graha"], e["turns"]) for e in ev if e["kind"] == "station"]
    assert st.count(("Budha", "retrograde")) == 3 and ("Shani", "retrograde") in st and ("Shukra", "direct") not in st
    assert "no meaning" in c["note"]


def test_transit_calendar_month_moon_and_validation(client):
    may = client.post("/api/v1/transits/calendar", json={"birth": BIRTH, "year": 2024, "month": 5}).json()
    assert all(e["utc"].startswith("2024-05") for e in may["events"])
    assert any(e["graha"] == "Guru" and e["kind"] == "ingress" for e in may["events"])
    dec = client.post("/api/v1/transits/calendar", json={"birth": BIRTH, "year": 2024, "month": 12}).json()
    assert dec["period"]["to_utc"].startswith("2025-01-01") and all(e["utc"].startswith("2024-12") for e in dec["events"])
    moon = client.post("/api/v1/transits/calendar",
                       json={"birth": BIRTH, "year": 2024, "month": 5, "include_moon": True}).json()
    n = sum(e["graha"] == "Chandra" for e in moon["events"])
    assert 13 <= n <= 15                                                # about one sign every 2.3 days
    for bad in ({"year": 1799}, {"year": 2200}, {"year": 2024, "month": 13}, {"year": 2024, "month": 0},
                {"year": 2024, "extra": 1}):
        assert client.post("/api/v1/transits/calendar", json={"birth": BIRTH, **bad}).status_code == 422
