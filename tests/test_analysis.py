"""Chart analysis, further numbers, the 50-item Big Five and Vastu plot checks (v0.35)."""
from datetime import date

import pytest

from astrology_engine import analysis as A
from astrology_engine import numerology as N
from services import psychology as P
from services import vastu as V


def chart(lagna_sign: int, signs: dict[str, int]) -> dict:
    """A hand-made chart: every graha at 15 degrees of the given sign (0 = Mesha)."""
    names = ["Surya", "Chandra", "Mangala", "Budha", "Guru", "Shukra", "Shani", "Rahu", "Ketu"]
    default = {n: 0 for n in names}
    default.update(signs)
    default["Ketu"] = (default["Rahu"] + 6) % 12
    return {"lagna": {"longitude": lagna_sign * 30 + 10.0},
            "grahas": [{"name": n, "longitude": default[n] * 30 + 15.0} for n in names]}


def names(ys):
    return {y["name"] for y in ys}


def test_exact_dignity():
    assert A.dignity("Surya", 10.0) == {"status": "exalted", "exaltation_strength_percent": 100.0, "deep_exaltation": "10° Mesha"}
    assert A.dignity("Surya", 190.0)["status"] == "debilitated" and A.dignity("Surya", 190.0)["exaltation_strength_percent"] == 0.0
    assert A.dignity("Surya", 125.0)["status"] == "moolatrikona" and A.dignity("Surya", 145.0)["status"] == "own sign"
    assert A.dignity("Chandra", 32.0)["status"] == "exalted"          # Vrishabha 0-3 is exaltation, 3-30 moolatrikona
    assert A.dignity("Guru", 245.0)["status"] == "moolatrikona" and A.dignity("Guru", 255.0)["status"] == "own sign"
    assert A.dignity("Shani", 1.0)["status"] == "debilitated" and A.dignity("Shani", 121.0)["status"] == "enemy's sign"
    assert A.dignity("Budha", 1.0)["status"] == "neutral sign" and A.dignity("Shukra", 61.0)["status"] == "friend's sign"
    assert A.dignity("Rahu", 1.0)["status"] == "not assigned"


def test_five_fold_friendship():
    rows = {r["graha"]: r["with"] for r in A.friendship(chart(0, {"Surya": 0, "Chandra": 1, "Shani": 6, "Mangala": 3})["grahas"])}
    assert rows["Surya"]["Chandra"] == {"natural": "friend", "temporary": "friend", "combined": "great friend"}   # 2nd sign
    assert rows["Surya"]["Shani"] == {"natural": "enemy", "temporary": "enemy", "combined": "great enemy"}       # 7th sign
    assert rows["Surya"]["Mangala"]["combined"] == "great friend"                                                  # 4th sign
    assert rows["Surya"]["Budha"] == {"natural": "neutral", "temporary": "enemy", "combined": "enemy"}           # same sign


def test_lunar_and_conjunction_yogas():
    c = chart(0, {"Chandra": 0, "Guru": 3, "Surya": 5, "Budha": 5, "Mangala": 0, "Shukra": 8, "Shani": 8, "Rahu": 2})
    ys = names(A.yogas(c))
    assert {"Gajakesari", "Budhaditya", "Chandra-Mangala"} <= ys
    # Kemadruma: nothing in the 2nd, 12th or a kendra from the Moon
    k = chart(0, {"Chandra": 0, "Mangala": 2, "Budha": 4, "Guru": 4, "Shukra": 5, "Shani": 7, "Surya": 7, "Rahu": 2})
    assert "Kemadruma" in names(A.yogas(k))
    d = chart(0, {"Chandra": 4, "Mangala": 5, "Budha": 3, "Guru": 1, "Shukra": 2, "Shani": 9, "Surya": 3, "Rahu": 2})
    assert "Durudhara" in names(A.yogas(d)) and "Kemadruma" not in names(A.yogas(d))


def test_pancha_mahapurusha_needs_own_or_exalted_sign_in_a_kendra():
    assert "Hamsa (Pancha Mahapurusha)" in names(A.yogas(chart(0, {"Guru": 3})))       # Guru exalted in Karka, 4th from Mesha
    assert "Hamsa (Pancha Mahapurusha)" not in names(A.yogas(chart(0, {"Guru": 2})))   # Mithuna: neither
    assert "Hamsa (Pancha Mahapurusha)" not in names(A.yogas(chart(0, {"Guru": 3}), lagna_reliable=False))


def test_raja_dhana_viparita_neecha_parivartana_yogakaraka():
    # Karka lagna: Mangala rules 5 and 10 -> Yogakaraka
    assert any(y["name"] == "Yogakaraka" and y["grahas"] == ["Mangala"] for y in A.yogas(chart(3, {})))
    # Mesha lagna: lord 1 Mangala with lord 9 Guru in the same sign -> Raja yoga
    ys = A.yogas(chart(0, {"Mangala": 4, "Guru": 4}))
    assert any(y["name"] == "Raja yoga" and set(y["grahas"]) == {"Mangala", "Guru"} for y in ys)
    # Mesha lagna: lord 6 (Budha) in the 8th -> Harsha
    assert "Harsha (Viparita Raja)" in names(A.yogas(chart(0, {"Budha": 7})))
    # Surya debilitated in Tula; Shukra (lord of Tula) in a kendra from the Lagna -> Neecha Bhanga
    assert "Neecha Bhanga" in names(A.yogas(chart(0, {"Surya": 6, "Shukra": 9})))
    # Mangala in Vrishabha and Shukra in Mesha -> Parivartana
    assert "Parivartana" in names(A.yogas(chart(0, {"Mangala": 1, "Shukra": 0})))


def test_house_tally():
    hs = A.houses(chart(0, {"Mangala": 0}), [30] * 12)
    h1 = hs[0]
    assert h1["lord"] == "Mangala" and h1["lord_in_house"] == 1 and "Mangala" in h1["occupants"]
    assert any("own house" in x for x in h1["supports"]) and h1["tone"] == "supported"
    assert len(hs) == 12 and all(h["karaka"] for h in hs)


def test_further_numbers():
    f = N.further_numbers(date(1992, 8, 21), N.name_numbers("Ravi Kumar"), date(2026, 12, 11))
    assert f["personal_year"]["single_digit"] == 3 and f["personal_month"]["single_digit"] == 6 and f["personal_day"]["single_digit"] == 8
    assert f["maturity_number"]["total"] == 11 and f["birthday_number"]["value"] == 21
    assert {"in": "Soul Urge", "number": 14} in f["karmic_debt"]
    assert N.further_numbers(date(1985, 3, 13), None, date(2026, 1, 1))["karmic_debt"] == [{"in": "Moolank (day)", "number": 13}]


def test_fifty_item_big_five_follows_the_published_key():
    plus = {"Extraversion": [1, 11, 21, 31, 41], "Agreeableness": [7, 17, 27, 37, 42, 47], "Conscientiousness": [3, 13, 23, 33, 43, 48],
            "Neuroticism": [4, 14, 24, 29, 34, 39, 44, 49], "Openness": [5, 15, 25, 35, 40, 45, 50]}
    for t, nums in plus.items():
        assert [int(i["id"][1:]) for i in P.ITEMS50 if i["trait"] == t and not i["reverse"]] == nums
        assert sum(1 for i in P.ITEMS50 if i["trait"] == t) == 10
    top = {i["id"]: (1 if i["reverse"] else 5) for i in P.ITEMS50}
    assert all(v["mean"] == 5.0 for v in P.score(top).values())
    assert all(i["text_hi"] and i["text_hinglish"] for i in P.ITEMS50 + P.ITEMS)
    with pytest.raises(Exception):
        P.score({"p1": 3})


def test_vastu_plot_checks(client):
    v = V.evaluate("residential", 0, [], {"plot_shape": "square", "lower_side": "SW", "cut_corner": "NE"})
    assert [x["points"] for x in v["site"]] == [2, 0, 0] and v["percent"] == 33
    with pytest.raises(ValueError):
        V.evaluate("residential", 0, [])
    with pytest.raises(ValueError):
        V.evaluate("residential", 0, [], {"moat": "yes"})
    r = client.post("/api/v1/vastu/evaluate", json={"rooms": [{"room": "borewell", "cell": "0,2"}], "site": {"plot_shape": "irregular"}})
    assert r.status_code == 200 and r.json()["rooms"][0]["verdict"] == "preferred" and r.json()["site"][0]["verdict"] == "discouraged"


def test_routes(client):
    birth = {"birth_date": "1990-05-15", "birth_time": "10:30:00", "timezone": "Asia/Kolkata", "latitude": 28.61, "longitude": 77.21}
    a = client.post("/api/v1/charts/analysis", json=birth).json()
    assert len(a["houses"]) == 12 and {"Gajakesari", "Sasa (Pancha Mahapurusha)"} <= {y["name"] for y in a["yogas"]}
    u = client.post("/api/v1/charts/analysis", json={**birth, "birth_time_accuracy": "unknown"}).json()
    assert u["houses"] is None and not any("Mahapurusha" in y["name"] for y in u["yogas"])
    assert len(client.get("/api/v1/psychology/big-five/items", params={"form": "50", "lang": "hi"}).json()["items"]) == 50
    n = client.post("/api/v1/numerology", json={"name": "Ravi Kumar", "birth_date": "1992-08-21"}).json()
    assert n["further"]["maturity_number"]["total"] == 11
