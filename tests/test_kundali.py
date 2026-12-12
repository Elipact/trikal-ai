"""Rule-implementation tests for the Kundali, Navamsa and Dasha calculations."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from apps.api.main import app
from astrology_engine import dasha
from astrology_engine.constants import VIMSHOTTARI
from astrology_engine.kundali import (build_kundali, nakshatra_info,
                                      navamsa_rashi_index, sign_dignity)

client = TestClient(app)
SAMPLE = dict(local_datetime=datetime(2000, 1, 1, 12, 0), tz_name="Asia/Kolkata",
              latitude=28.6139, longitude=77.2090)


@pytest.mark.parametrize("lon,expected", [
    (0.0, 0),        # 0 Mesha -> Mesha
    (3.4, 1),        # second navamsa of Mesha -> Vrishabha
    (29.99, 8),      # last navamsa of Mesha -> Dhanu
    (30.0, 9),       # 0 Vrishabha -> Makara
    (60.0, 6),       # 0 Mithuna -> Tula
    (90.0, 3),       # 0 Karka -> Karka
    (120.0, 0),      # 0 Simha -> Mesha
    (359.99, 11),    # end of Meena -> Meena
])
def test_navamsa(lon, expected):
    assert navamsa_rashi_index(lon) == expected


@pytest.mark.parametrize("lon,name,pada,lord", [
    (0.0, "Ashwini", 1, "Ketu"),
    (13.34, "Bharani", 1, "Shukra"),
    (40.0, "Rohini", 1, "Chandra"),
    (359.9, "Revati", 4, "Budha"),
])
def test_nakshatra(lon, name, pada, lord):
    info = nakshatra_info(lon)
    assert (info["name"], info["pada"], info["lord"]) == (name, pada, lord)


def test_dignity():
    assert sign_dignity("Surya", 0) == "exalted (uccha)"
    assert sign_dignity("Surya", 6) == "debilitated (neecha)"
    assert sign_dignity("Guru", 8) == "own sign (swakshetra)"
    assert sign_dignity("Rahu", 1) is None


def test_vimshottari_years_total_120():
    assert sum(y for _, y in VIMSHOTTARI) == 120


def test_vimshottari_balance_and_sequence():
    birth = datetime(2000, 1, 1, tzinfo=timezone.utc)
    # Moon exactly at the start of Rohini (Chandra's nakshatra): full 10 years left.
    d = dasha.vimshottari(40.0, birth)
    assert d["birth_dasha_lord"] == "Chandra"
    assert d["balance_at_birth_years"] == pytest.approx(10.0)
    assert [m["lord"] for m in d["mahadashas"][:3]] == ["Chandra", "Mangala", "Rahu"]
    assert d["mahadashas"][0]["start"].startswith("2000-01-01")
    # Halfway through Ashwini: 3.5 of Ketu's 7 years remain.
    d = dasha.vimshottari(360.0 / 27.0 / 2.0, birth)
    assert d["balance_at_birth_years"] == pytest.approx(3.5)


def test_antardashas_fill_mahadasha():
    d = dasha.vimshottari(100.0, datetime(1990, 5, 15, tzinfo=timezone.utc))
    for m in d["mahadashas"]:
        assert m["antardashas"][0]["lord"] == m["lord"]
        assert m["antardashas"][0]["start"] == m["start"]
        assert m["antardashas"][-1]["end"] == m["end"]


def test_build_kundali_structure():
    k = build_kundali(**SAMPLE)
    assert k["category"] == "CALCULATED FACT"
    assert [g["name"] for g in k["grahas"]] == [
        "Surya", "Chandra", "Mangala", "Budha", "Guru", "Shukra", "Shani", "Rahu", "Ketu"]
    assert k["lagna"]["house"] == 1
    for chart in ("d1_houses", "d9_houses"):
        placed = [g for h in k[chart] for g in h["grahas"]]
        assert sorted(placed) == sorted(g["name"] for g in k["grahas"])
    # Whole-sign houses: house number follows from the rashi offset to the lagna.
    for g in k["grahas"]:
        assert g["house"] == (g["rashi_index"] - k["lagna"]["rashi_index"]) % 12 + 1
    # 2000-01-01 12:00 IST: Sun is in sidereal Dhanu (tropical ~280 deg minus ~23.85).
    assert k["grahas"][0]["rashi"] == "Dhanu"


def test_sensitivity_flags_wide_uncertainty():
    k = build_kundali(**SAMPLE, birth_time_uncertainty_minutes=180)
    s = k["birth_time_sensitivity"]
    assert s["checked"] and s["lagna_rashi_stable"] is False
    assert build_kundali(**SAMPLE)["birth_time_sensitivity"]["checked"] is False


def test_api_kundali_and_validation():
    body = {"birth_date": "2000-01-01", "birth_time": "12:00:00",
            "latitude": 28.6139, "longitude": 77.2090}
    r = client.post("/api/kundali", json=body)
    assert r.status_code == 200 and len(r.json()["grahas"]) == 9
    assert client.post("/api/kundali", json={**body, "timezone": "Nope/Zone"}).status_code == 422
    assert client.post("/api/kundali", json={**body, "latitude": 80}).status_code == 422
    assert client.post("/api/kundali", json={**body, "birth_date": "1500-01-01"}).status_code == 422


def test_index_and_cities_served():
    assert client.get("/").status_code == 200
    assert any(c["name"] == "Delhi" for c in client.get("/api/cities").json())


def test_pratyantardashas_nest_exactly_and_follow_proportions():
    d = dasha.vimshottari(100.0, datetime(1990, 5, 15, tzinfo=timezone.utc))
    assert d["levels"] == ["mahadasha", "antardasha", "pratyantardasha"]
    order = [lord for lord, _ in VIMSHOTTARI]
    for m in d["mahadashas"]:
        for a in m["antardashas"]:
            ps = a["pratyantardashas"]
            assert len(ps) == 9 and ps[0]["lord"] == a["lord"]
            assert ps[0]["start"] == a["start"] and ps[-1]["end"] == a["end"]
            assert all(ps[i]["end"] == ps[i + 1]["start"] for i in range(8))
            first = order.index(a["lord"])
            assert [p["lord"] for p in ps] == [order[(first + i) % 9] for i in range(9)]
    # Shukra/Shukra/Shukra = 20 * (20/120) * (20/120) years = 202.9 days (365.25-day year).
    venus = next(m for m in d["mahadashas"] if m["lord"] == "Shukra")
    p = venus["antardashas"][0]["pratyantardashas"][0]
    fmt = "%Y-%m-%d %H:%M UTC"
    days = (datetime.strptime(p["end"], fmt) - datetime.strptime(p["start"], fmt)).total_seconds() / 86400
    assert days == pytest.approx(20 * 20 / 120 * 20 / 120 * 365.25, abs=0.002)


def test_graha_drishti_table_matches_hand_derivation():
    """Fictional birth; expected aspects worked out by hand from the placements, not from the code."""
    k = build_kundali(datetime(2000, 1, 1, 12, 0), "Asia/Kolkata", 28.6139, 77.2090)
    gd = k["graha_drishti"]
    assert "Rahu and Ketu are not assigned" in gd["convention"]
    rows = {r["graha"]: r for r in gd["table"]}
    assert set(rows) == {"Surya", "Chandra", "Budha", "Shukra", "Mangala", "Guru", "Shani"}

    def seen(name):
        return [(a["count_from_graha"], a["rashi"], a["house"], sorted(a["grahas"])) for a in rows[name]["aspects"]]

    assert seen("Guru") == [(5, "Simha", 6, []), (7, "Tula", 8, ["Chandra"]), (9, "Dhanu", 10, ["Budha", "Surya"])]
    assert seen("Shani") == [(3, "Mithuna", 4, []), (7, "Tula", 8, ["Chandra"]), (10, "Makara", 11, ["Ketu"])]
    assert seen("Mangala") == [(4, "Vrishabha", 3, []), (7, "Simha", 6, []), (8, "Kanya", 7, [])]
    assert seen("Chandra") == [(7, "Mesha", 2, ["Guru", "Shani"])]
    assert seen("Surya") == [(7, "Mithuna", 4, [])] and seen("Budha") == [(7, "Mithuna", 4, [])]
    assert seen("Shukra") == [(7, "Vrishabha", 3, [])]
    assert any("Rahu/Ketu aspects" in x for x in k["not_calculated"])
    partial = {r["graha"]: {a["count_from_graha"]: a["strength"] for a in r["aspects"]} for r in k["graha_drishti"]["partial"]}
    assert partial["Guru"][9] == 1.0 and partial["Surya"][9] == 0.5 and partial["Shani"][4] == 0.75


def test_graha_drishti_seventh_is_always_the_opposite_sign():
    from astrology_engine.constants import RASHIS
    k = build_kundali(datetime(1987, 6, 15, 4, 30), "Asia/Kolkata", 19.0760, 72.8777)
    sign ={g["name"]: g["rashi_index"] for g in k["grahas"]}
    for row in k["graha_drishti"]["table"]:
        seventh = next(a for a in row["aspects"] if a["count_from_graha"] == 7)
        opposite = (sign[row["graha"]] - 1 + 6) % 12 + 1
        assert seventh["rashi"] == RASHIS[opposite - 1]
        assert sorted(seventh["grahas"]) == sorted(n for n, x in sign.items() if x == opposite)
        assert row["graha"] not in seventh["grahas"]
