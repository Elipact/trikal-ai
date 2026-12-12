"""Personal backtest and the muhurta finder (v0.38)."""
import random
from datetime import date, time, timedelta

import pytest

from astrology_engine import extras
from services import backtest as BT
from services import muhurta_finder as MF

BIRTH = {"birth_date": date(1990, 5, 15), "birth_time": time(10, 30), "timezone": "Asia/Kolkata", "latitude": 28.61, "longitude": 77.21,
         "fold": None, "ayanamsha": "lahiri", "node_type": "mean", "birth_time_uncertainty_minutes": 0, "birth_time_accuracy": "exact"}
TODAY = date(2026, 12, 12)


def test_binomial_tail():
    assert BT.binom_tail(0, 7, 0.3) == pytest.approx(1.0)
    assert BT.binom_tail(5, 5, 0.5) == pytest.approx(0.03125)
    assert BT.binom_tail(2, 3, 0.5) == pytest.approx(0.5)


def test_chance_share_matches_random_dates_and_false_alarms_are_rare():
    """Random dates must look like chance. (1) Through the full backtest, the fit rate of random events averages
    the chance share. (2) With 3000 random sets of 12 events, the 'significant' verdict appears about 5 percent of
    the time, as a correct test should (checked with a fast lookup over the same dasha table)."""
    import bisect
    from datetime import datetime, timezone
    rng = random.Random(42)
    diffs = []
    for _ in range(60):
        evs = [{"on": date(2007, 1, 1) + timedelta(days=rng.randrange(0, 7200)), "domain": "career"} for _ in range(12)]
        r = BT.run(BIRTH, evs, TODAY)["results"][0]
        diffs.append(r["fits"] / r["events_counted"] - r["chance_share"])
    assert abs(sum(diffs) / len(diffs)) < 0.04
    natal = BT.charts.calculate(BIRTH)
    linked = BT.linked_grahas(natal, BT.DOMAINS["career"], True)
    ads = BT._antardashas(natal)
    starts = [a[0] for a in ads]
    p0 = BT.run(BIRTH, [{"on": date(2015, 1, 1), "domain": "career"}], TODAY)["results"][0]["chance_share"]

    def fits(d):
        t = datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc)
        return ads[bisect.bisect_right(starts, t) - 1][3] in linked
    alarms = 0
    for _ in range(3000):
        k = sum(fits(date(2006, 6, 1) + timedelta(days=rng.randrange(0, 7400))) for _ in range(12))
        alarms += BT.binom_tail(k, 12, p0) < 0.05
    assert 0.025 < alarms / 3000 < 0.075


def test_events_all_in_linked_periods_are_flagged():
    natal = BT.charts.calculate(BIRTH)
    linked = BT.linked_grahas(natal, BT.DOMAINS["career"], True)
    ads = [a for a in BT._antardashas(natal) if a[3] in linked and a[0].year >= 2007 and a[1].date() < TODAY]
    evs = [{"on": (a[0] + (a[1] - a[0]) * f).date(), "domain": "career"} for a in ads for f in (0.2, 0.5, 0.8)][:8]
    r = BT.run(BIRTH, evs, TODAY)["results"][0]
    assert r["fits"] == len(evs) >= 5 and r["p_value_adjusted"] < 0.05 and r["verdict_code"] == "more"


def test_backtest_guards_and_route(client):
    with pytest.raises(Exception):
        BT.run(BIRTH, [{"on": date(1980, 1, 1), "domain": "career"}], TODAY)
    body = {"birth": {"birth_date": "1990-05-15", "birth_time": "10:30:00", "timezone": "Asia/Kolkata", "latitude": 28.61, "longitude": 77.21},
            "events": [{"on": "2015-06-01", "domain": "career", "text": "job"}, {"on": "2018-11-20", "domain": "marriage"}]}
    r = client.post("/api/v1/backtest", json=body)
    assert r.status_code == 200, r.text
    j = r.json()
    assert {x["domain"] for x in j["results"]} == {"career", "marriage"} and all(x["verdict_code"] == "few" for x in j["results"])
    assert client.post("/api/v1/backtest", json={**body, "events": [{"on": "2015-06-01", "domain": "luck"}]}).status_code == 422


def test_muhurta_finder_rules():
    r = MF.find(date(2026, 12, 14), 3, "Asia/Kolkata", 25.59, 85.14, "Krittika", "Mesha")
    assert len(r["days"]) == 3
    for d in r["days"]:
        for w in d["windows"]:
            assert w["total"] == 5 and {c["rule"] for c in w["checks"]} == {"tithi", "karana", "yoga", "tarabala", "chandrabala"}
            assert w["passed"] == sum(c["ok"] for c in w["checks"])
    first = r["days"][0]["windows"][0]
    tb = next(c for c in first["checks"] if c["rule"] == "tarabala")
    expect = extras.tarabala(3, MF.NAKSHATRAS.index(first["nakshatra"]) + 1)["tara"]
    assert tb["value"] == expect
    with pytest.raises(Exception):
        MF.find(date(2026, 12, 14), 40, "Asia/Kolkata", 25.59, 85.14)


def test_muhurta_windows_avoid_rahu_kalam(client):
    from services import charts
    r = client.post("/api/v1/muhurta/find", json={"start": "2026-12-14", "days": 2, "latitude": 25.59, "longitude": 85.14})
    assert r.status_code == 200
    for d in r.json()["days"]:
        p = charts.panchang({"date": date.fromisoformat(d["date"]), "time": time(12, 0), "timezone": "Asia/Kolkata", "latitude": 25.59,
                             "longitude": 85.14, "ayanamsha": "lahiri", "fold": None})
        rk0, rk1 = p["time_windows"]["rahu_kalam"]["start"]["local"][11:16], p["time_windows"]["rahu_kalam"]["end"]["local"][11:16]
        for w in d["windows"]:
            s, e = w["start"][11:16], w["end"]
            assert e <= rk0 or s >= rk1, (w, rk0, rk1)


def test_muhurta_skips_windows_that_have_passed_today():
    r = MF.find(date(2026, 12, 14), 1, "Asia/Kolkata", 25.59, 85.14, from_time=time(13, 0))
    assert all(w["start"][11:16] >= "13:00" for w in r["days"][0]["windows"])
    early = MF.find(date(2026, 12, 14), 1, "Asia/Kolkata", 25.59, 85.14)
    assert any(w["start"][11:16] < "13:00" for w in early["days"][0]["windows"])


def test_backtest_speaks_hindi(client):
    body = {"birth": {"birth_date": "1990-05-15", "birth_time": "10:30:00", "timezone": "Asia/Kolkata", "latitude": 28.61, "longitude": 77.21},
            "events": [{"on": "2015-06-01", "domain": "career"}], "language": "hi"}
    j = client.post("/api/v1/backtest", json=body).json()
    assert j["results"][0]["verdict"] == "फ़ैसले के लिए घटनाएँ कम हैं" and "परंपरा" in j["boundary"] and j["results"][0]["name"] == "नौकरी / काम"
