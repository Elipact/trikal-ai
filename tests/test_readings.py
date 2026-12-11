"""Plain-language readings: palm, face, numbers, Kundali meanings, Big Five words (v0.34)."""
import re

import pytest

from astrology_engine.constants import NAKSHATRAS, RASHIS, VIMSHOTTARI
from services import readings as R

SCARY = re.compile(r"\b(death|die|dies|illness|disease|accident|divorce|mrityu|maut|bimari|मृत्यु|मौत|बीमारी)\b", re.I)


def all_text(obj):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from all_text(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from all_text(v)
    elif isinstance(obj, str):
        yield obj


@pytest.mark.parametrize("src", [R.PALM, R.FACE, R.NUMBERS, R.RASHI, R.TRAITS])
def test_every_text_exists_in_three_languages_and_hindi_is_devanagari(src):
    def check(t):
        if isinstance(t, dict) and set(t) == set(R.LANGS):
            assert all(t[k].strip() for k in R.LANGS)
            assert re.search("[ऀ-ॿ]", t["hi"]), t["hi"]
            assert not re.search("[ऀ-ॿ]", t["hinglish"] + t["en"])
        elif isinstance(t, dict):
            for v in t.values():
                check(v)
        elif isinstance(t, (list, tuple)):
            for v in t:
                check(v)
    check(src)


def test_nothing_frightening_is_said():
    for src in (R.PALM, R.FACE, R.NUMBERS, R.RASHI, R.TRAITS):
        for text in all_text(src):
            assert not SCARY.search(text), text
    life = next(q for q in R.PALM if q["id"] == "life")
    assert all("umr" in o[3]["hinglish"] for o in life["options"])  # says length does not show lifespan


def test_question_ids_are_unique_and_answers_map_to_readings():
    for src, kind in ((R.PALM, "palm"), (R.FACE, "face")):
        ids = [q["id"] for q in src]
        assert len(ids) == len(set(ids))
        full = {q["id"]: q["options"][0][0] for q in src}
        r = R.reading(kind, full, "hi")
        assert r["answered"] == r["total"] == len(src) and r["category"] == "TRADITION"
        assert "विज्ञान" in r["boundary"]
    with pytest.raises(ValueError):
        R.reading("palm", {"shape": "nonsense"}, "en")
    with pytest.raises(ValueError):
        R.reading("palm", {"tail": "long"}, "en")


def test_palm_zones_exist_on_the_diagram():
    from services import samudrika
    zones = {z["id"] for z in samudrika.PALM}
    assert all(q["zone"] in zones for q in R.PALM if q["zone"])


def test_number_planets_follow_indian_numerology():
    assert {n: R.NUMBERS[n][0] for n in range(1, 10)} == {1: "Surya", 2: "Chandra", 3: "Guru", 4: "Rahu", 5: "Budha", 6: "Shukra",
                                                          7: "Ketu", 8: "Shani", 9: "Mangala"}
    assert R.number_meaning(9, "en")["day"] == "Tuesday"


def test_every_rashi_and_nakshatra_has_a_meaning():
    assert set(R.RASHI) == set(RASHIS) and set(R.NAKSHATRA) == set(NAKSHATRAS)
    m = R.kundali_meaning("Karka", "Dhanu", "Krittika", "en")
    assert m["nakshatra"]["lord"] == "Surya" and m["nakshatra"]["deity"] == "Agni"
    for i, n in enumerate(NAKSHATRAS):
        assert R.kundali_meaning(None, None, n, "en")["nakshatra"]["lord"] == VIMSHOTTARI[i % 9][0]
    with pytest.raises(ValueError):
        R.kundali_meaning("Ophiuchus", None, None, "en")


def test_mind_levels():
    out = {t["trait"]: t["level"] for t in R.mind_plain({"Openness": 4.5, "Extraversion": 3.0, "Neuroticism": 1.5}, "en")}
    assert out == {"Openness": "high", "Extraversion": "middle", "Neuroticism": "low"}


def test_reading_routes(client):
    q = client.get("/api/v1/readings/questions/face", params={"lang": "hi"}).json()
    assert len(q["questions"]) == len(R.FACE) and re.search("[ऀ-ॿ]", q["questions"][0]["question"])
    r = client.post("/api/v1/readings/palm", json={"answers": {"heart": "between", "fate": "none"}, "language": "en"})
    assert r.status_code == 200 and r.json()["answered"] == 2
    assert client.post("/api/v1/readings/palm", json={"answers": {"heart": "x"}}).status_code == 422
    assert client.post("/api/v1/readings/tea", json={"answers": {}}).status_code == 422
    assert client.get("/api/v1/readings/number/5").json()["planet"] == "Budha"
    assert client.get("/api/v1/readings/number/0").status_code == 422
    assert client.get("/api/v1/readings/kundali", params={"rashi": "Mesha"}).json()["rashi"]["icon"] == "♈"
    m = client.post("/api/v1/readings/mind", json={"means": {"Agreeableness": 4.0}, "language": "hinglish"})
    assert m.status_code == 200 and m.json()["traits"][0]["level"] == "high"
    assert client.post("/api/v1/readings/mind", json={"means": {"Luck": 4.0}}).status_code == 422
