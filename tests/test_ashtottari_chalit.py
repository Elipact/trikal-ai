"""Ashtottari dasha, Sripati Bhava Chalit and BPHS partial aspects, checked against their stated definitions."""
from datetime import datetime, timezone

import pytest

from astrology_engine import aspects, dasha
from astrology_engine.kundali import build_kundali, sripati_bhavas

BIRTH = datetime(2000, 1, 1, tzinfo=timezone.utc)
SPAN = 360.0 / 27.0
ABHIJIT_START = 276.0 + 40.0 / 60.0


def _years(a: str, b: str) -> float:
    fmt = "%Y-%m-%d %H:%M"
    return (datetime.strptime(b[:16], fmt) - datetime.strptime(a[:16], fmt)).total_seconds() / 86400 / 365.25


@pytest.mark.parametrize("lon, lord, balance", [
    (5 * SPAN + 1e-9, "Surya", 6.0),                # start of Ardra: the whole Surya period is still to run
    (6.5 * SPAN, "Surya", 6.0 - 1.5 * 1.5),         # middle of Punarvasu: 1.5 of the 4 stars gone
    (9 * SPAN + 1e-9, "Chandra", 15.0),             # Magha starts Chandra
    (ABHIJIT_START + 1e-9, "Shani", 5.0),           # Abhijit is the 3rd of Shani's 4 stars
    (0.0, "Rahu", 12.0 * 2 / 4),                    # Ashwini is the 3rd of Rahu's 4 stars
    (2 * SPAN + 1e-9, "Shukra", 21.0),              # Krittika starts Shukra
])
def test_ashtottari_lord_and_balance(lon, lord, balance):
    a = dasha.ashtottari(lon, BIRTH)
    assert a["birth_lord"] == lord
    assert a["balance_at_birth_years"] == pytest.approx(balance, abs=1e-4)


def test_ashtottari_cycle_and_subperiods():
    a = dasha.ashtottari(123.4, BIRTH)
    assert sum(y for _, y in dasha.ASHTOTTARI) == 108
    mds = a["mahadashas"]
    assert len(mds) == 8
    assert _years(mds[0]["start"], mds[-1]["end"]) == pytest.approx(108, abs=1e-3)
    for md in mds:
        subs = md["antardashas"]
        assert subs[0]["lord"] == md["lord"] and subs[-1]["end"] == md["end"]
        assert _years(subs[0]["start"], subs[-1]["end"]) == pytest.approx(md["years"], abs=1e-3)
    order = [m["lord"] for m in mds]
    i = order.index("Surya")
    assert (order[i:] + order[:i]) == [n for n, _ in dasha.ASHTOTTARI]


def test_abhijit_boundaries():
    assert dasha.ashtottari(ABHIJIT_START - 1e-6, BIRTH)["birth_nakshatra"] == "Uttara Ashadha"
    assert dasha.ashtottari(ABHIJIT_START + 1e-6, BIRTH)["birth_nakshatra"] == "Abhijit"
    assert dasha.ashtottari(280.0 + 53.0 / 60 + 21.0 / 3600, BIRTH)["birth_nakshatra"] == "Shravana"


def test_applicability_rule():
    # Lagna Mesha (1), lord Mangala in Karka (4); Rahu in Tula (7) is the 4th from Mangala -> applies
    assert dasha.ashtottari_applicability(1, "Mangala", 4, 7)["applies"] is True
    # Rahu in the Lagna never qualifies
    assert dasha.ashtottari_applicability(1, "Mangala", 1, 1)["applies"] is False
    # 2nd from the lord does not qualify
    assert dasha.ashtottari_applicability(1, "Mangala", 4, 5)["applies"] is False


def test_sripati_bhavas_follow_their_definition():
    madhyas = [10.0, 40.0, 70.0, 100.0, 140.0, 170.0, 190.0, 220.0, 250.0, 280.0, 320.0, 350.0]
    grahas = [{"name": "A", "longitude": 26.0, "house": 1}, {"name": "B", "longitude": 24.0, "house": 1},
              {"name": "C", "longitude": 0.5, "house": 1}]
    out = sripati_bhavas(madhyas, grahas)
    spans = [r["span_degrees"] for r in out["bhavas"]]
    assert sum(spans) == pytest.approx(360.0)
    assert spans[0] == pytest.approx(25.0)              # sandhis at 0 (350|10) and 25 (10|40)
    assert out["graha_bhava"] == {"A": 2, "B": 1, "C": 1}
    assert out["differs_from_whole_sign"] == ["A"]


def test_kundali_bhava_chalit_uses_lagna_as_first_madhya():
    k = build_kundali(datetime(1990, 5, 15, 10, 30), "Asia/Kolkata", 28.6139, 77.209)
    first = k["bhava_chalit"]["bhavas"][0]["madhya"]
    lagna_deg = k["lagna"]["degree_in_rashi"]
    assert first.startswith(lagna_deg[:6])
    assert sum(r["span_degrees"] for r in k["bhava_chalit"]["bhavas"]) == pytest.approx(360.0)
    assert set(k["bhava_chalit"]["graha_bhava"]) == {g["name"] for g in k["grahas"]}
    assert "applicability" in k["ashtottari_dasha"]


def test_partial_aspect_strengths():
    rows = {r["graha"]: r for r in aspects.partial_drishti({"Surya": 0, "Shani": 0, "Guru": 0, "Mangala": 0, "Rahu": 3}, 0)}
    assert "Rahu" not in rows
    s = {a["count_from_graha"]: a["strength"] for a in rows["Surya"]["aspects"]}
    assert s == {3: 0.25, 4: 0.75, 5: 0.5, 7: 1.0, 8: 0.75, 9: 0.5, 10: 0.25}
    assert {a["count_from_graha"] for a in rows["Shani"]["aspects"] if a["strength"] == 1.0} == {3, 7, 10}
    assert {a["count_from_graha"] for a in rows["Guru"]["aspects"] if a["strength"] == 1.0} == {5, 7, 9}
    assert {a["count_from_graha"] for a in rows["Mangala"]["aspects"] if a["strength"] == 1.0} == {4, 7, 8}
    four = next(a for a in rows["Surya"]["aspects"] if a["count_from_graha"] == 4)
    assert four["grahas"] == ["Rahu"] and four["house"] == 4
