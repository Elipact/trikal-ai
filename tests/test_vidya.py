"""Panchang time windows, Kundali additions, Guna Milan, Lo Shu, Vastu, Lal Kitab, Ratna, Big Five and
habits, and library passages by topic. All people and texts are fictional."""
from datetime import date, datetime

import pytest

from astrology_engine import matching as M
from astrology_engine import muhurta, numerology
from astrology_engine.kundali import build_kundali
from astrology_engine.panchang import build_panchang
from services import psychology, vastu

BIRTH = {"birth_date": "1990-05-15", "birth_time": "10:30:00", "timezone": "Asia/Kolkata", "latitude": 28.61,
         "longitude": 77.21}


# ---- Panchang windows -------------------------------------------------------------------------------

def test_rahu_kalam_and_choghadiya_follow_the_weekday_rules():
    # 6:00 to 18:00 daylight, 12 h night: every eighth is 1.5 h.
    sr, ss, nsr = 0.25, 0.75, 1.25
    hours = lambda jd: round((jd - sr) * 24, 4)  # noqa: E731
    w = muhurta.windows(sr, ss, nsr, 3)  # Thursday
    assert [hours(x) for x in w["rahu_kalam"]] == [7.5, 9.0]          # 13:30-15:00
    assert [hours(x) for x in w["yamaganda"]] == [0.0, 1.5]          # 06:00-07:30
    assert [hours(x) for x in w["gulika_kalam"]] == [3.0, 4.5]       # 09:00-10:30
    assert [hours(x) for x in w["abhijit_muhurta"]] == [5.6, 6.4]    # 8th of 15 muhurtas around noon
    day = [c["name"] for c in w["choghadiya"] if c["period"] == "day"]
    night = [c["name"] for c in w["choghadiya"] if c["period"] == "night"]
    assert day == ["Shubh", "Rog", "Udveg", "Char", "Labh", "Amrit", "Kaal", "Shubh"]
    assert night == ["Amrit", "Char", "Rog", "Kaal", "Labh", "Udveg", "Shubh", "Amrit"]
    sunday = muhurta.windows(sr, ss, nsr, 6)
    assert [hours(x) for x in sunday["rahu_kalam"]] == [10.5, 12.0]  # 16:30-18:00
    assert [c["name"] for c in sunday["choghadiya"]][:8] == ["Udveg", "Char", "Labh", "Amrit", "Kaal", "Shubh", "Rog", "Udveg"]
    assert muhurta.windows(sr, ss, nsr, 2)["abhijit_on_wednesday"] is True
    with pytest.raises(ValueError):
        muhurta.windows(0.75, 0.25, 1.25, 0)


def test_panchang_reports_the_windows_and_solar_noon():
    p = build_panchang(datetime(2026, 12, 10, 14, 0), "Asia/Kolkata", 28.6139, 77.209)
    tw = p["time_windows"]
    assert p["sunrise"]["local"] < p["solar_noon"]["local"] < p["sunset"]["local"] and 10 < p["day_length_hours"] < 11
    assert tw["rahu_kalam"]["contains_requested_time"] is True and len(tw["choghadiya"]) == 16
    assert tw["abhijit_muhurta"]["start"]["local"] < p["solar_noon"]["local"] < tw["abhijit_muhurta"]["end"]["local"]
    assert not any("Rahu kalam" in x for x in p["not_calculated"])


# ---- Kundali additions ----------------------------------------------------------------------------

def test_equal_bhava_mangal_dosha_dignity_and_time_confidence():
    k = build_kundali(datetime(1990, 5, 15, 10, 30), "Asia/Kolkata", 28.61, 77.21)
    eq = k["equal_bhava"]
    assert len(eq["bhavas"]) == 12 and set(eq["graha_bhava"]) == {g["name"] for g in k["grahas"]}
    lagna_deg = k["lagna"]["longitude"]
    for g in k["grahas"]:  # a graha within 15 degrees of the Lagna degree is in the 1st equal bhava
        if abs((g["longitude"] - lagna_deg + 180) % 360 - 180) < 15:
            assert eq["graha_bhava"][g["name"]] == 1
    md = k["mangal_dosha"]
    mars = next(g for g in k["grahas"] if g["name"] == "Mangala")
    assert md["mangala_house_from"]["lagna"] == mars["house"]
    assert md["present"]["north"]["lagna"] == (mars["house"] in (1, 4, 7, 8, 12))
    assert md["present"]["south"]["lagna"] == (mars["house"] in (1, 2, 4, 7, 8, 12))
    shani = next(g for g in k["grahas"] if g["name"] == "Shani")
    assert shani["dignity"].startswith("own") and shani["sign_lord_relation"] == "own"
    assert {g["sign_lord_relation"] for g in k["grahas"] if g["name"] in ("Rahu", "Ketu")} == {None}
    assert k["birth_time_confidence"]["lagna"] == "reliable"
    unknown = build_kundali(datetime(1990, 5, 15, 10, 30), "Asia/Kolkata", 28.61, 77.21, birth_time_accuracy="unknown")
    c = unknown["birth_time_confidence"]
    assert c["lagna"] == "not reliable" and c["houses"].startswith("not reliable") and "Chandra" in c["note"]
    approx = build_kundali(datetime(1990, 5, 15, 10, 30), "Asia/Kolkata", 28.61, 77.21, birth_time_accuracy="approximate")
    assert approx["birth_time_sensitivity"]["uncertainty_minutes"] == 30.0
    with pytest.raises(ValueError):
        build_kundali(datetime(1990, 5, 15, 10, 30), "Asia/Kolkata", 28.61, 77.21, birth_time_accuracy="guess")


def test_the_chart_api_takes_time_accuracy(client):
    r = client.post("/api/v1/charts/calculate", json={**BIRTH, "birth_time_accuracy": "unknown"})
    assert r.status_code in (200, 201), r.text
    body = r.json()
    chart = body.get("chart") or body.get("kundali") or body
    assert chart["birth_time_confidence"]["accuracy"] == "unknown"
    assert client.post("/api/v1/charts/calculate", json={**BIRTH, "birth_time_accuracy": "roughly"}).status_code == 422


# ---- Guna Milan ---------------------------------------------------------------------------------------

def test_matching_tables_are_consistent():
    t = M.YONI_TABLE
    assert all(t[i][j] == t[j][i] for i in range(14) for j in range(14)) and all(t[i][i] == 4 for i in range(14))
    for a, b in [("Horse", "Buffalo"), ("Elephant", "Lion"), ("Sheep", "Monkey"), ("Serpent", "Mongoose"),
                 ("Dog", "Deer"), ("Cat", "Rat"), ("Cow", "Tiger")]:
        assert t[M.YONIS.index(a)][M.YONIS.index(b)] == 0
    for table in (M.GANA_OF_NAK, M.NADI_OF_NAK):
        assert sorted({x: table.count(x) for x in set(table)}.values()) == [9, 9, 9]
    assert sum(M.MAX.values()) == 36


def nak_mid(n):  # middle of nakshatra n (1-based), in degrees
    return (n - 0.5) * 360 / 27


def test_milan_examples():
    same = M.milan(10.0, 10.0)  # Ashwini both: everything full except Nadi
    assert same["total"] == 28 and same["doshas"] == ["Nadi"]
    # Ashwini (Mesha) bride, Hasta (Kanya) groom: signs 6/8 -> Bhakoot 0; Horse/Buffalo -> Yoni 0.
    r = M.milan(nak_mid(1), nak_mid(13))
    by = {k["koota"]: k["score"] for k in r["kootas"]}
    assert by["Bhakoot"] == 0 and by["Yoni"] == 0 and by["Nadi"] == 0  # both Adi nadi
    assert set(r["doshas"]) == {"Nadi", "Bhakoot"} and r["total"] == sum(by.values()) and r["total"] < 18
    assert all(k["talk_about"] for k in r["kootas"]) and "not measure or predict" in r["boundary"]
    assert M._maitri("Surya", "Chandra") == 5 and M._maitri("Surya", "Shukra") == 0 and M._maitri("Budha", "Chandra") == 1


def test_matching_api(client):
    groom = {**BIRTH, "birth_date": "1988-11-02", "birth_time": "06:15:00"}
    r = client.post("/api/v1/matching", json={"bride": BIRTH, "groom": groom})
    assert r.status_code == 200, r.text
    j = r.json()
    assert len(j["kootas"]) == 8 and 0 <= j["total"] <= 36 and j["stored"] is False
    assert set(j["mangal_dosha"]) == {"bride", "groom"}


# ---- Numerology ------------------------------------------------------------------------------------

def test_lo_shu_and_named_numbers(client):
    r = numerology.lo_shu(date(1990, 5, 15))
    assert r["digits_from_date"] == [1, 5, 5, 1, 9, 9] and r["added_numbers"] == [6, 3]
    assert r["missing"] == [2, 4, 7, 8] and r["grid"][0][1] == {"number": 9, "count": 2}
    assert [p["name"] for p in r["planes"] if p["complete"]] == ["Will plane (middle column)"]
    plain = numerology.lo_shu(date(1990, 5, 15), add_moolank_bhagyank=False)
    assert plain["added_numbers"] == [] and plain["counts"][6] == 0
    j = client.post("/api/v1/numerology", json={"name": "Asha Verma", "birth_date": "1990-05-15", "system": "chaldean"}).json()
    assert j["name"]["vowels"]["traditional_name"].startswith("Soul Urge") and "lo_shu" in j
    assert j["birth"]["full_date_number"]["traditional_name"].startswith("Life Path")


# ---- Vastu -----------------------------------------------------------------------------------------------

def test_vastu_directions_turn_with_the_bearing():
    assert [vastu.direction_of(f"{r},{c}", 0) for r in range(3) for c in range(3)] == \
        ["NW", "N", "NE", "W", "C", "E", "SW", "S", "SE"]
    assert vastu.direction_of("0,0", 90) == "NE" and vastu.direction_of("0,1", 180) == "S" and vastu.direction_of("0,1", 359) == "N"
    with pytest.raises(ValueError):
        vastu.direction_of("3,0", 0)


def test_vastu_evaluation(client):
    rooms = [{"room": "kitchen", "cell": "2,2"}, {"room": "puja", "cell": "0,2"}, {"room": "toilet", "cell": "0,2"},
             {"room": "store", "cell": "1,1"}]
    j = client.post("/api/v1/vastu/evaluate", json={"layout": "residential", "bearing": 0, "rooms": rooms}).json()
    v = {x["room"]: x for x in j["rooms"]}
    assert v["kitchen"]["verdict"] == "preferred" and v["puja"]["verdict"] == "preferred"
    assert v["toilet"]["verdict"] == "discouraged" and v["toilet"]["no_demolition_remedies"]
    assert j["brahmasthan"]["rooms"] == ["store"] and j["score"] == 4 and j["max_score"] == 8
    assert j["pancha_tattva"]["Agni"]["rooms"] == ["kitchen"] and "demolition" in j["boundary"]
    turned = client.post("/api/v1/vastu/evaluate", json={"layout": "residential", "bearing": 180, "rooms": rooms[:1]}).json()
    assert turned["rooms"][0]["direction"] == "NW" and turned["rooms"][0]["verdict"] == "acceptable"
    assert client.post("/api/v1/vastu/evaluate", json={"layout": "residential", "rooms": [{"room": "garage", "cell": "0,0"}]}).status_code == 422
    assert client.post("/api/v1/vastu/evaluate", json={"layout": "residential", "bearing": 360, "rooms": rooms}).status_code == 422
    assert "cash_counter" in client.get("/api/v1/vastu/catalogue").json()["layouts"]["commercial"]


# ---- Lal Kitab and Ratna ----------------------------------------------------------------------------------

def test_lal_kitab_chart_counts_from_mesha(client):
    j = client.post("/api/v1/lal-kitab", json=BIRTH).json()
    assert len(j["houses"]) == 12 and j["houses"][0]["sign"] == "Mesha"
    k = client.post("/api/v1/charts/calculate", json=BIRTH).json()
    chart = k.get("chart") or k.get("kundali") or k
    for g in chart["grahas"]:
        assert g["name"] in j["houses"][g["rashi_index"] - 1]["grahas"]
    assert all(x["everyday_habits"] for x in j["grahas"]) and "not Lal Kitab upay" in j["habits_note"]
    assert "copyright" in j["not_reproduced"]


def test_ratna_catalogue(client):
    j = client.get("/api/v1/ratna", params={"zero_cost_first": True}).json()
    assert [g["graha"] for g in j["gems"]] == ["Surya", "Chandra", "Mangala", "Budha", "Guru", "Shukra", "Shani", "Rahu", "Ketu"]
    corundum = [g for g in j["gems"] if g["mineral"] == "Corundum"]
    assert len(corundum) == 3 and all(g["formula"] == "Al2O3" and g["mohs"] == "9" for g in corundum)
    assert j["zero_cost_first"] is True and all(g["zero_cost_practices"] for g in j["gems"])
    assert "no scientific evidence" in j["science_note"]


# ---- Big Five and habits -------------------------------------------------------------------------------

ANSWERS = {"e1": 5, "e2": 1, "a1": 4, "a2": 2, "c1": 3, "c2": 3, "n1": 1, "n2": 5, "o1": 5, "o2": 5}


def test_big_five_scoring_reverses_items():
    s = psychology.score(ANSWERS)
    assert s["Extraversion"]["mean"] == 5.0 and s["Extraversion"]["percent_of_scale"] == 100
    assert s["Agreeableness"]["mean"] == 4.0 and s["Conscientiousness"]["mean"] == 3.0
    assert s["Neuroticism"]["mean"] == 1.0 and s["Openness"]["mean"] == 3.0
    from core.errors import ApiError
    for bad in ({k: v for k, v in ANSWERS.items() if k != "o2"}, {**ANSWERS, "o2": 6}, {**ANSWERS, "x9": 3}, {**ANSWERS, "e1": True}):
        with pytest.raises(ApiError):
            psychology.score(bad)


def test_big_five_and_habits_api(client):
    items = client.get("/api/v1/psychology/big-five/items").json()
    assert len(items["items"]) == 10 and "not a diagnosis" in items["boundary"] and "reverse" not in items["items"][0]
    saved = client.post("/api/v1/psychology/big-five", json={"answers": ANSWERS, "label": "Fictional check"})
    assert saved.status_code == 201 and saved.json()["scores"]["Extraversion"]["mean"] == 5.0
    assert client.get("/api/v1/psychology/big-five").json()[0]["label"] == "Fictional check"
    assert client.post("/api/v1/psychology/big-five", json={"answers": {"e1": 3}}).status_code == 422
    assert client.delete(f"/api/v1/psychology/big-five/{saved.json()['id']}").status_code == 200
    assert client.get("/api/v1/psychology/big-five").json() == []

    plan = client.post("/api/v1/psychology/habits", json={"cue": "If I finish lunch,", "action": "then I will walk for ten minutes."})
    assert plan.status_code == 201
    p = plan.json()
    assert p["sentence"] == "If I finish lunch, then I will walk for ten minutes." and p["streak_days"] == 0
    today = date.today().isoformat()
    j = client.post(f"/api/v1/psychology/habits/{p['id']}/log", json={"day": today, "done": True, "reflection": "Felt good."}).json()
    assert j["streak_days"] == 1 and j["logs"][0]["reflection"] == "Felt good."
    j = client.post(f"/api/v1/psychology/habits/{p['id']}/log", json={"day": today, "done": False}).json()  # same day: updated
    assert j["streak_days"] == 0 and len(j["logs"]) == 1
    assert client.post(f"/api/v1/psychology/habits/{p['id']}/log", json={"day": "2099-01-01", "done": True}).status_code == 422
    assert client.patch(f"/api/v1/psychology/habits/{p['id']}", json={"active": False}).json()["active"] is False
    assert client.delete(f"/api/v1/psychology/habits/{p['id']}").status_code == 200
    assert client.get("/api/v1/psychology/habits").json() == []


def test_habit_streaks():
    from datetime import timedelta
    t = date(2026, 12, 10)
    days = {(t - timedelta(days=i)).isoformat() for i in (1, 2, 3)}
    assert psychology._streak(days, t) == 3  # today not yet logged: the run up to yesterday counts
    assert psychology._streak(days | {t.isoformat()}, t) == 4 and psychology._streak(set(), t) == 0


# ---- Library passages by topic ----------------------------------------------------------------------------

def test_topic_passages_filter_by_subject_and_title(client):
    a = client.post("/api/v1/sources", files={"file": ("a.txt", b"Invented palm passage: the line of fate rises from the wrist.")},
                    data={"title": "Fictional Palm Book"}).json()["id"]
    b = client.post("/api/v1/sources", files={"file": ("b.txt", b"Invented astrology passage: the line of fate in a horoscope.")},
                    data={"title": "Fictional Hora Book"}).json()["id"]
    client.put(f"/api/v1/sources/{a}/metadata", json={"subject": "palmistry"})
    client.put(f"/api/v1/sources/{b}/metadata", json={"subject": "jyotish"})
    all_ = client.get("/api/v1/knowledge/topic", params={"q": "line of fate"}).json()["results"]
    assert {h["source_id"] for h in all_} == {a, b}
    palm = client.get("/api/v1/knowledge/topic", params={"q": "line of fate", "subject": "palmistry"}).json()["results"]
    assert [h["source_id"] for h in palm] == [a]
    hora = client.get("/api/v1/knowledge/topic", params={"q": "line of fate", "title": "hora"}).json()["results"]
    assert [h["source_id"] for h in hora] == [b]
    assert client.get("/api/v1/knowledge/topic", params={"q": "x"}).status_code == 422
    assert client.get("/api/v1/knowledge/topic", params={"q": "fate", "subject": "magic"}).status_code == 422


# ---- Places and the simple interface ----------------------------------------------------------------

def test_place_search(client):
    from services import places
    assert places.count() > 30000
    r = client.get("/api/v1/places", params={"q": "darbh"}).json()
    top = r["results"][0]
    assert top["name"] == "Darbhanga" and top["state"] == "Bihar" and top["timezone"] == "Asia/Kolkata"
    assert abs(top["latitude"] - 26.15) < 0.1 and "GeoNames" in r["attribution"]
    assert client.get("/api/v1/places", params={"q": "\u092a\u091f\u0928\u093e"}).json()["results"][0]["name"] == "Patna"  # Devanagari
    assert client.get("/api/v1/places", params={"q": "new york"}).json()["results"][0]["timezone"] == "America/New_York"
    assert client.get("/api/v1/places", params={"q": "UJJAIN"}).json()["results"][0]["name"] == "Ujjain"
    assert client.get("/api/v1/places", params={"q": "x"}).json()["results"] == []
    assert client.get("/api/v1/places", params={"q": "zzqxzz"}).json()["results"] == []
    assert len(client.get("/api/v1/places", params={"q": "pur", "limit": 99}).json()["results"]) == 20
    assert all(p["country"] == "IN" for p in client.get("/api/v1/places", params={"q": "sal", "country": "in"}).json()["results"])
    assert client.get("/api/v1/places", params={"q": "y" * 81}).status_code == 422


def test_simple_interface_markup():
    import pathlib
    html = (pathlib.Path(__file__).resolve().parents[1] / "apps" / "web" / "index.html").read_text(encoding="utf-8")
    assert 'id="tab-home"' in html and html.count('class="tile"') == 11 and "expert" not in html.replace("expert lecture", "")
    assert 'id="place"' in html and 'id="placeList"' in html and "/api/v1/places" in html and "/api/cities" not in html
    form = html[html.index('id="form"'):html.index('id="out"')]
    assert form.index('id="place"') < form.index("<details") < form.index('id="lat"')  # coordinates are under "more options"
    assert 'id="lat" type="number" step="any" min="-66" max="66">' in form            # no hidden required field
    for key in ("personas", "graph", "rules", "system", "setup"):  # tools sit after the main categories, always visible
        assert f'class="tool" id="tabbtn-{key}"' in html
    assert html.index('id="tabbtn-ratna"') < html.index('class="navsep"') < html.index('id="tabbtn-personas"')
    assert 'id="tab-ank"' in html and "const IG = {" in html
    assert "function simpleSummary" in html and "GeoNames" in html


# ---- Meri Report ---------------------------------------------------------------------------------------

def test_report_uses_only_what_is_given(client):
    r = client.post("/api/v1/report", json={"language": "en"}).json()
    assert [s["id"] for s in r["sections"]] == ["read_wisely"] and r["parts_given"] == 0 and r["stored"] is False
    r = client.post("/api/v1/report", json={"birth_date": "1990-05-15", "language": "en"}).json()
    assert [s["id"] for s in r["sections"]] == ["numbers", "sun_sign", "read_wisely"] and r["given"]["birth_date"]
    nums = {f["label"]: f["value"] for f in r["sections"][0]["facts"]}
    assert nums["Life Path (Bhagyank)"] == 3 and nums["Moolank"] == 6
    assert r["sections"][1]["facts"][0]["value"] == "Taurus"
    r = client.post("/api/v1/report", json={"name": "Asha Verma", "language": "en"}).json()
    assert r["sections"][0]["id"] == "numbers" and any(f["label"].startswith("Soul Urge") for f in r["sections"][0]["facts"])


def test_full_report_combines_every_part(client):
    body = {**{k: BIRTH[k] for k in ("birth_date", "birth_time", "timezone", "latitude", "longitude")}, "name": "Asha Verma",
            "big_five": ANSWERS, "home": {"layout": "residential", "bearing": 0, "rooms": [{"room": "kitchen", "cell": "2,2"}]},
            "past_events": [{"on": "2015-06-01", "text": "First job"}, {"text": "Undated event"}],
            "goals": [{"text": "Open a shop", "target_date": "2031-01-01"}],
            "partner": {**BIRTH, "birth_date": "1988-11-02", "birth_time": "06:15:00"}, "my_role": "groom",
            "palm_answers": {"shape": "fire", "heart": "between"}, "face_answers": {"eyes": "large"}}
    r = client.post("/api/v1/report", json={**body, "language": "en"})
    assert r.status_code == 200, r.text
    r = r.json()
    ids = [s["id"] for s in r["sections"]]
    for sid in ("numbers", "sun_sign", "kundali", "now", "future", "ratna", "lal_kitab", "past", "personality", "goals", "home",
                "partner", "houses", "yogas", "palm", "face", "read_wisely"):
        assert sid in ids, sid
    assert r["parts_given"] == 11 and r["add_next"] == []
    sec = {s["id"]: s for s in r["sections"]}
    assert sec["kundali"]["facts"][0]["value"] == "Karka"
    assert all(f["kind"] in ("CALCULATED", "TRADITION", "SELF-REPORT", "EVIDENCE") for s in r["sections"] for f in s["facts"])
    assert sec["past"]["facts"][0]["hint"].startswith("Period then:") and "birth details" not in sec["past"]["facts"][0]["hint"]
    assert sec["goals"]["facts"][0]["hint"].startswith("Period at the target date")
    assert sec["future"]["facts"] and all(f["label"] > "2026" for f in sec["future"]["facts"])
    assert "No event is predicted" in sec["future"]["note"] and sec["partner"]["facts"][0]["label"] == "Total"


def test_report_with_unknown_time_does_not_claim_a_lagna(client):
    body = {k: BIRTH[k] for k in ("birth_date", "timezone", "latitude", "longitude")}
    r = client.post("/api/v1/report", json={**body, "language": "en"}).json()
    k = next(s for s in r["sections"] if s["id"] == "kundali")
    assert k["facts"][0]["value"] == "not certain" and not any("Mangal" in f["label"] for f in k["facts"])
    assert client.post("/api/v1/report", json={"latitude": 20}).status_code == 422
    assert client.post("/api/v1/report", json={"big_five": {"e1": 3}}).status_code == 422
    assert client.post("/api/v1/report", json={"goals": [{"text": "x"}] * 11}).status_code == 422


def test_report_conclusion_and_pictures(client):
    body = {**{k: BIRTH[k] for k in ("birth_date", "birth_time", "timezone", "latitude", "longitude")}, "name": "Asha Verma",
            "big_five": {k: 3 for k in ANSWERS}, "home": {"layout": "residential", "bearing": 0, "rooms": [{"room": "kitchen", "cell": "2,2"}]},
            "goals": [{"text": "Open a shop"}], "partner": {**BIRTH, "birth_date": "1988-11-02", "birth_time": "06:15:00"}}
    for lang, word in (("hinglish", "Lagna"), ("en", "Lagna"), ("hi", "लग्न")):
        r = client.post("/api/v1/report", json={**body, "language": lang}).json()
        topics = [c["topic"] for c in r["conclusion"]]
        assert topics[0] == "birth" and topics[-1] == "wisdom" and word in r["conclusion"][0]["text"]
        assert {"numbers", "now", "mind", "home", "match", "goals"} <= set(topics)
        mind = next(c for c in r["conclusion"] if c["topic"] == "mind")
        assert mind["text"].count("Openness") < 2  # equal answers give the "balanced" sentence
    vis = {s["id"]: [v["type"] for v in s["visuals"]] for s in r["sections"]}
    assert vis["numbers"] == ["badges", "loshu"] and "timeline" in vis["now"] and vis["strength"] == ["columns"]
    assert vis["home"] == ["gauge"] and vis["partner"] == ["gauge", "bars"] and "donut" in vis["kundali"]
    assert all(s["category"] in r["categories"] for s in r["sections"])
    strength = next(s for s in r["sections"] if s["id"] == "strength")
    assert sum(strength["visuals"][0]["values"]) == 337
    assert client.post("/api/v1/report", json={"language": "fr"}).status_code == 422
