"""Moonrise/moonset (Phase 07), name and date number sums (Phase 10), savings over ranges (Phase 14)."""
from datetime import date, datetime, timedelta, timezone

import pytest
import swisseph as swe

from astrology_engine import numerology as N
from astronomy_engine import ephemeris, time_conversion
from services import simulation

DELHI = (28.6139, 77.2090)


def jd(y, m, d, h=0):
    return time_conversion.julian_day_ut(datetime(y, m, d, h, tzinfo=timezone.utc))


# ---- moonrise and moonset ----------------------------------------------------------------------

def moon_true_altitude(at: float) -> float:
    """Topocentric true altitude of the Moon's centre, by a different library route than rise_trans."""
    swe.set_topo(DELHI[1], DELHI[0], 0.0)
    xx, _ = swe.calc_ut(at, swe.MOON, swe.FLG_MOSEPH | swe.FLG_TOPOCTR | swe.FLG_EQUATORIAL)
    return swe.azalt(at, swe.EQU2HOR, (DELHI[1], DELHI[0], 0.0), 1013.25, 15.0, (xx[0], xx[1], xx[2]))[1]


def test_moon_is_on_the_horizon_at_the_reported_times():
    # Upper limb on the horizon with standard refraction: the centre is about 34' + 15.5' = 0.83 degrees below.
    for day in (3, 11, 19, 27):
        for rise in (True, False):
            at = ephemeris.next_moon_event(jd(2024, 1, day), *DELHI, rise)
            assert -1.1 < moon_true_altitude(at) < -0.55, (day, rise)
            before, after = moon_true_altitude(at - 0.01), moon_true_altitude(at + 0.01)
            assert (after > before) is rise


def test_successive_moonrises_are_a_lunar_day_apart():
    t, gaps = jd(2024, 1, 1), []
    for _ in range(12):
        nxt = ephemeris.next_moon_event(t + 0.01, *DELHI, True)
        gaps.append((nxt - t) * 24)
        t = nxt
    assert all(24.2 < g < 25.5 for g in gaps[1:]), gaps


def test_moonrise_follows_the_lunar_phase():
    # New Moon 2024-01-11 (about 11:57 UTC): the Moon rises with the Sun. Full Moon 2024-01-25: it rises at sunset.
    sunrise = ephemeris.next_sun_event(jd(2024, 1, 11), *DELHI, True)
    assert abs(ephemeris.next_moon_event(jd(2024, 1, 11), *DELHI, True) - sunrise) * 24 < 1.5
    sunset = ephemeris.next_sun_event(jd(2024, 1, 25, 6), *DELHI, False)
    assert abs(ephemeris.next_moon_event(jd(2024, 1, 25, 6), *DELHI, True) - sunset) * 24 < 1.5


def test_panchang_reports_moon_events(client):
    r = client.post("/api/v1/panchang", json={"date": "2024-01-25", "time": "12:00:00", "timezone": "Asia/Kolkata",
                                              "latitude": DELHI[0], "longitude": DELHI[1]})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["moonrise"]["local"].startswith("2024-01-25 17") and p["moonrise"]["on_requested_date"] is True
    assert p["moonset"]["local"].startswith("2024-01-25 0") and p["moonset"]["on_requested_date"] is True
    assert "next civil date" in p["moon_event_note"]
    assert not any("Moonrise" in x for x in p["not_calculated"])
    # around last quarter the Moon rises after midnight, so some date has its first moonrise on the next civil date
    flags = []
    for day in range(1, 31):
        q = client.post("/api/v1/panchang", json={"date": f"2024-01-{day:02d}", "time": "12:00:00",
                                                  "timezone": "Asia/Kolkata", "latitude": DELHI[0],
                                                  "longitude": DELHI[1]}).json()
        flags.append(q["moonrise"]["on_requested_date"])
    assert flags.count(False) == 1


# ---- number sums -------------------------------------------------------------------------------

def test_letter_tables():
    py, ch = N.TABLES["pythagorean"], N.TABLES["chaldean"]
    assert [py[c] for c in "AIJRSZ"] == [1, 9, 1, 9, 1, 8]
    assert len(ch) == 26 and 9 not in ch.values()
    assert [ch[c] for c in "AQBRCSDTEXUWOZFP"] == [1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8]


def test_name_numbers_by_hand():
    a = N.name_numbers("Zed", "pythagorean")                 # Z8 + E5 + D4 = 17 -> 8
    assert a["all_letters"]["reduction_steps"] == [17, 8] and a["vowels"]["total"] == 5 and a["consonants"]["total"] == 12
    b = N.name_numbers("Fox", "chaldean")                    # F8 + O7 + X5 = 20 -> 2
    assert b["all_letters"]["reduction_steps"] == [20, 2] and b["all_letters"]["single_digit"] == 2
    c = N.name_numbers("  a-b c 9 ", "pythagorean")          # only letters count
    assert [x["letter"] for x in c["letters"]] == ["A", "B", "C"] and c["all_letters"]["total"] == 6
    d = N.name_numbers("Anaïs राम", "pythagorean")           # letters outside A-Z are reported, not guessed
    assert [x["letter"] for x in d["letters"]] == ["A", "N", "A", "S"] and "ï" in d["ignored_letters"]
    assert any("Y is counted as a consonant" in x for x in a["conventions"])
    with pytest.raises(ValueError):
        N.name_numbers("राम")
    with pytest.raises(ValueError):
        N.name_numbers("Abc", "made-up")


def test_reduction_and_master_numbers():
    assert N.reduction_steps(0) == [0] and N.reduction_steps(9) == [9] and N.reduction_steps(29) == [29, 11, 2]
    assert N.reduction_steps(999) == [999, 27, 9]
    b = N.birth_numbers(date(1992, 11, 29))                  # day 29 -> 11 -> 2; digits 2+9+1+1+1+9+9+2 = 34 -> 7
    assert b["day_number"]["reduction_steps"] == [29, 11, 2] and b["day_number"]["master_number_on_the_way"] == 11
    assert b["full_date_number"]["reduction_steps"] == [34, 7] and b["full_date_number"]["master_number_on_the_way"] is None
    assert N.birth_numbers(date(2000, 1, 1))["full_date_number"]["single_digit"] == 4
    # the single digit does not depend on whether day, month and year are reduced separately first
    for d in (date(1987, 6, 15), date(2011, 12, 31), date(1999, 9, 9)):
        parts = sum(N.reduction_steps(x)[-1] for x in (d.day, d.month, d.year))
        assert N.reduction_steps(parts)[-1] == N.birth_numbers(d)["full_date_number"]["single_digit"]


def test_numerology_api_states_what_it_is_and_stores_nothing(client, settings):
    import sqlite3
    r = client.post("/api/v1/numerology", json={"name": "Fictional Person", "birth_date": "2000-01-01"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["category"] == "CALCULATED FACT" and out["stored"] is False and "not proven" in out["evidence_note"] and "tradition" in out["evidence_note"]
    assert out["birth"]["day_number"]["traditional_name"] == "Moolank"
    assert "interpretation" not in r.text.lower() and "lucky" not in r.text.lower()
    conn = sqlite3.connect(settings.db_path)
    dump = "\n".join(str(row) for row in conn.execute("SELECT * FROM audit_events").fetchall())
    conn.close()
    assert "Fictional Person" not in dump
    assert client.post("/api/v1/numerology", json={}).status_code == 422
    assert client.post("/api/v1/numerology", json={"name": "राम"}).status_code == 422
    assert client.post("/api/v1/numerology", json={"name": "Abc", "system": "x"}).status_code == 422
    assert client.post("/api/v1/numerology", json={"name": "Abc", "extra": 1}).status_code == 422


# ---- savings over ranges -----------------------------------------------------------------------

BASE = {"starting_amount": 100000, "monthly_contribution": 5000, "annual_return_pct": 8, "annual_inflation_pct": 5,
        "annual_fee_pct": 1, "tax_on_gains_pct": 10, "horizon_months": 120, "goal_amount_today": 900000}


def test_a_range_of_zero_width_reproduces_the_single_value_result():
    out = simulation.savings_range(BASE, {"annual_return_pct": {"low": 8, "high": 8}}, runs=100)
    q = out["final_after_tax_in_todays_money"]
    single = simulation.savings(BASE)["result"]["final_after_tax_in_todays_money"]
    assert out["single_value_result_in_todays_money"] == single
    assert q["lowest"] == pytest.approx(single, abs=0.01) and q["highest"] == pytest.approx(single, abs=0.01)
    assert out["share_of_runs_reaching_goal"] in (0.0, 1.0)


def test_same_seed_same_result_and_wider_range_wider_spread():
    narrow = {"annual_return_pct": {"low": 6, "high": 10}}
    a = simulation.savings_range(BASE, narrow, runs=500, seed=7)
    assert a == simulation.savings_range(BASE, narrow, runs=500, seed=7)
    assert a != simulation.savings_range(BASE, narrow, runs=500, seed=8)
    wide = simulation.savings_range(BASE, {"annual_return_pct": {"low": -4, "high": 20}}, runs=500, seed=7)
    spread = lambda r: r["final_after_tax_in_todays_money"]["p95"] - r["final_after_tax_in_todays_money"]["p5"]  # noqa: E731
    assert spread(wide) > 2 * spread(narrow := a)
    q = a["final_after_tax_in_todays_money"]
    assert q["lowest"] <= q["p5"] <= q["p25"] <= q["p50"] <= q["p75"] <= q["p95"] <= q["highest"]
    # a symmetric range around the single value keeps the middle close to the single-value result
    assert q["p50"] == pytest.approx(a["single_value_result_in_todays_money"], rel=0.03)


def test_every_run_stays_between_the_all_low_and_all_high_cases():
    r = {"annual_return_pct": {"low": 4, "high": 12}, "annual_inflation_pct": {"low": 3, "high": 7}}
    out = simulation.savings_range(BASE, r, runs=400, seed=3)
    worst = simulation.savings({**BASE, "annual_return_pct": 4, "annual_inflation_pct": 7})["result"]
    best = simulation.savings({**BASE, "annual_return_pct": 12, "annual_inflation_pct": 3})["result"]
    q = out["final_after_tax_in_todays_money"]
    assert worst["final_after_tax_in_todays_money"] <= q["lowest"] and q["highest"] <= best["final_after_tax_in_todays_money"]
    assert 0.0 <= out["share_of_runs_reaching_goal"] <= 1.0


def test_goal_share_extremes_and_no_probability_is_claimed():
    r = {"annual_return_pct": {"low": 6, "high": 10}}
    assert simulation.savings_range({**BASE, "goal_amount_today": 1}, r, runs=200)["share_of_runs_reaching_goal"] == 1.0
    assert simulation.savings_range({**BASE, "goal_amount_today": 1e12}, r, runs=200)["share_of_runs_reaching_goal"] == 0.0
    out = simulation.savings_range({**BASE, "goal_amount_today": 0}, r, runs=200)
    assert out["share_of_runs_reaching_goal"] is None and out["probability"] is None
    assert "not the chance" in out["share_note"] and out["uses_astrological_input"] is False
    assert any("triangular" in x for x in out["limits"])


def test_range_api_validation(client):
    post = lambda **b: client.post("/api/v1/simulations/savings/range", json={"inputs": BASE, **b})  # noqa: E731
    ok = post(ranges={"annual_return_pct": {"low": 6, "high": 10}}, runs=200)
    assert ok.status_code == 200 and ok.json()["runs"] == 200 and ok.json()["kind"] == "savings-range"
    bad = [dict(ranges={}), dict(ranges={"annual_fee_pct": {"low": 0, "high": 1}}),
           dict(ranges={"annual_return_pct": {"low": 9, "high": 10}}),            # the single value 8 is outside
           dict(ranges={"annual_return_pct": {"low": 6}}),
           dict(ranges={"annual_return_pct": {"low": 6, "high": 99}}),
           dict(ranges={"annual_return_pct": {"low": "6", "high": 10}}),
           dict(ranges={"annual_return_pct": {"low": 6, "high": 10}}, runs=50),
           dict(ranges={"annual_return_pct": {"low": 6, "high": 10}}, runs=20000)]  # 20000 x 120 months is fine...
    codes = [post(**b).status_code for b in bad]
    assert codes[:7] == [422] * 7 and codes[7] == 200
    long = client.post("/api/v1/simulations/savings/range", json={
        "inputs": {**BASE, "horizon_months": 720}, "ranges": {"annual_return_pct": {"low": 6, "high": 10}}, "runs": 20000})
    assert long.status_code == 422 and long.json()["error"]["field"] == "runs"
