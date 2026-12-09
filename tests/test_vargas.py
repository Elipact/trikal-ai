"""Divisional chart mappings: rule fixtures at exact boundaries, plus structural checks.

Fixtures are worked by hand from the stated Parashari rules. Cross-checks use
facts that follow from the rules by arithmetic (e.g. Navamsa, Shodashamsha,
Vimshamsha and Saptavimshamsha are continuous counts around the zodiac) and so
do not share code with the implementation. No comparison with other software
(Jagannatha Hora, PyJHora) has been made yet.
"""
from datetime import datetime

import pytest

from astrology_engine.kundali import build_kundali, navamsa_rashi_index
from astrology_engine.vargas import VARGAS, varga_sign

ME, VR, MI, KA, SI, KN, TU, VS, DH, MK, KU, MN = range(12)
EPS = 1e-9


@pytest.mark.parametrize("division,lon,expected", [
    # D2 Hora
    (2, 0.0, SI), (2, 14.99, SI), (2, 15.0, KA), (2, 30.0, KA), (2, 45.0, SI), (2, 359.9, SI),
    # D3 Drekkana
    (3, 0.0, ME), (3, 10.0, SI), (3, 20.0, DH), (3, 30.0, VR), (3, 45.0, KN), (3, 55.0, MK), (3, 350.0, VS),
    # D4 Chaturthamsha
    (4, 0.0, ME), (4, 7.5, KA), (4, 15.0, TU), (4, 22.5, MK), (4, 37.5, SI),
    # D7 Saptamsha: odd from itself, even from the 7th
    (7, 0.0, ME), (7, 29.9, TU), (7, 30.0, VS), (7, 59.9, VR), (7, 60.0, MI),
    # D9 Navamsa
    (9, 0.0, ME), (9, 30.0, MK), (9, 60.0, TU), (9, 90.0, KA), (9, 120.0, ME), (9, 359.99, MN),
    # D10 Dashamsha: odd from itself, even from the 9th
    (10, 0.0, ME), (10, 3.0, VR), (10, 29.9, MK), (10, 30.0, MK), (10, 33.0, KU), (10, 90.0, MN),
    # D12 Dwadashamsha
    (12, 0.0, ME), (12, 2.5, VR), (12, 29.9, MN), (12, 30.0, VR), (12, 59.9, ME),
    # D16 Shodashamsha
    (16, 0.0, ME), (16, 30.0, SI), (16, 60.0, DH), (16, 90.0, ME), (16, 29.99, KA),
    # D20 Vimshamsha
    (20, 0.0, ME), (20, 30.0, DH), (20, 60.0, SI), (20, 90.0, ME), (20, 1.5, VR),
    # D24 Chaturvimshamsha
    (24, 0.0, SI), (24, 1.25, KN), (24, 30.0, KA), (24, 31.25, SI), (24, 29.99, KA), (24, 59.99, MI),
    # D27 Saptavimshamsha
    (27, 0.0, ME), (27, 30.0, KA), (27, 60.0, TU), (27, 90.0, MK), (27, 120.0, ME),
    # D30 Trimshamsha
    (30, 0.0, ME), (30, 4.99, ME), (30, 5.0, KU), (30, 10.0, DH), (30, 18.0, MI), (30, 25.0, TU), (30, 29.99, TU),
    (30, 30.0, VR), (30, 35.0, KN), (30, 42.0, MN), (30, 50.0, MK), (30, 55.0, VS), (30, 59.99, VS),
    # D40 Khavedamsha
    (40, 0.0, ME), (40, 0.75, VR), (40, 30.0, TU), (40, 30.75, VS), (40, 60.0, ME),
    # D45 Akshavedamsha
    (45, 0.0, ME), (45, 30.0, SI), (45, 60.0, DH), (45, 90.0, ME), (45, 29.99, DH),
    # D60 Shashtiamsha
    (60, 0.0, ME), (60, 0.5, VR), (60, 29.99, MN), (60, 30.0, VR), (60, 36.0, VR), (60, 45.25, VS),  # Vrishabha 15.25 deg -> part 30 -> 30 signs on = Vrishchika
])
def test_varga_fixture(division, lon, expected):
    assert varga_sign(division, lon) == expected


def test_all_sixteen_present_and_unknown_rejected():
    assert sorted(VARGAS) == [1, 2, 3, 4, 7, 9, 10, 12, 16, 20, 24, 27, 30, 40, 45, 60]
    with pytest.raises(ValueError):
        varga_sign(5, 10.0)


@pytest.mark.parametrize("division", [9, 16, 20, 27])
def test_continuous_vargas_equal_plain_count_from_mesha(division):
    # For these four the rule is arithmetically the same as counting parts around the whole zodiac.
    span = 30.0 / division
    for k in range(12 * division):
        mid = (k + 0.5) * span
        assert varga_sign(division, mid) == k % 12, (division, mid)


def test_navamsa_agrees_with_existing_implementation():
    for i in range(3600):
        assert varga_sign(9, i / 10.0) == navamsa_rashi_index(i / 10.0)


@pytest.mark.parametrize("division", sorted(VARGAS))
def test_every_part_boundary_is_stable_and_in_range(division):
    if division == 30:
        return  # unequal parts; covered by fixtures
    span = 30.0 / division
    for sign in range(12):
        for part in range(division):
            start = sign * 30.0 + part * span
            inside = varga_sign(division, start + span / 2)
            assert 0 <= inside <= 11
            # The exact start of a part belongs to that part, and so does a point just before its end.
            assert varga_sign(division, round(start, 9)) == inside, (division, sign, part)
            assert varga_sign(division, start + span - 1e-7) == inside


def test_equal_division_vargas_cover_signs_evenly():
    # Over the whole zodiac each sign receives the same total arc. This follows from the rules
    # for these divisions; it does not hold for Hora (2 signs), Trimshamsha, Khavedamsha (40)
    # or Akshavedamsha (45), whose counts restart from fixed signs.
    for division in (3, 4, 7, 9, 10, 12, 16, 20, 24, 27, 60):
        counts = [0] * 12
        span = 30.0 / division
        for k in range(12 * division):
            counts[varga_sign(division, (k + 0.5) * span)] += 1
        assert len(set(counts)) == 1, (division, counts)
    hora = {varga_sign(2, d + 0.5) for d in range(360)}
    assert hora == {KA, SI}


def test_khavedamsha_and_akshavedamsha_distribution_by_hand():
    # D40: each sign holds 40 parts = 3 full rounds + 4 extra from its start sign.
    # Odd signs start at Mesha (extras Mesha..Karka), even at Tula (extras Tula..Makara).
    counts = [0] * 12
    for k in range(12 * 40):
        counts[varga_sign(40, (k + 0.5) * 0.75)] += 1
    assert counts == [42, 42, 42, 42, 36, 36, 42, 42, 42, 42, 36, 36]
    # D45: 3 full rounds + 9 extra from Mesha (movable), Simha (fixed) or Dhanu (dual).
    counts = [0] * 12
    for k in range(12 * 45):
        counts[varga_sign(45, (k + 0.5) * (30.0 / 45))] += 1
    expect = [36] * 12
    for start in (0, 4, 8):
        for i in range(9):
            expect[(start + i) % 12] += 4
    assert counts == expect


def test_trimshamsha_never_gives_karka_or_simha():
    seen = {varga_sign(30, d / 4.0) for d in range(1440)}
    assert seen == set(range(12)) - {KA, SI}


def test_vargottama_first_navamsa_of_movable_sign():
    assert varga_sign(9, 1.0) == varga_sign(1, 1.0) == ME


def test_kundali_contains_all_vargas_consistently():
    k = build_kundali(datetime(2000, 1, 1, 12, 0), "Asia/Kolkata", 28.6139, 77.2090)
    assert list(k["vargas"]) == [f"D{n}" for n in sorted(VARGAS)]
    names = sorted(g["name"] for g in k["grahas"])
    for key, chart in k["vargas"].items():
        n = int(key[1:])
        assert chart["lagna_rashi_index"] == varga_sign(n, k["lagna"]["longitude"]) + 1
        assert sorted(g for h in chart["houses"] for g in h["grahas"]) == names
        assert chart["houses"][0]["rashi_index"] == chart["lagna_rashi_index"]
        for g in k["grahas"]:
            assert chart["placements"][g["name"]] == varga_sign(n, g["longitude"]) + 1
    assert k["vargas"]["D1"]["houses"] == k["d1_houses"]
    assert k["vargas"]["D9"]["houses"] == k["d9_houses"]
