"""Matching, Vastu and Numerology results read in Hindi and Hinglish (v0.37)."""
import re

import pytest

DEV = re.compile("[\u0900-\u097F]")
B = {"birth_date": "1990-05-15", "birth_time": "10:30:00", "timezone": "Asia/Kolkata", "latitude": 28.61, "longitude": 77.21}
PARTNERS = [("1992-08-21", "05:40:00"), ("1985-01-03", "22:10:00"), ("1999-11-30", "13:00:00"), ("1990-05-15", "10:30:00")]


def english_left(texts):
    return [x for x in texts if x and not DEV.search(x) and re.search(r"[A-Za-z]{4,}", x)]


@pytest.mark.parametrize("d,tm", PARTNERS)
def test_matching_in_hindi(client, d, tm):
    m = client.post("/api/v1/matching", json={"bride": B, "groom": {**B, "birth_date": d, "birth_time": tm}, "language": "hi"}).json()
    texts = [m["band"], *m["not_evaluated"], *m["doshas"]]
    for k in m["kootas"]:
        texts += [k["koota"], k["detail"], k["looks_at"], k["talk_about"]]
    assert english_left(texts) == []
    assert isinstance(m["total"], float)


def test_matching_default_stays_english(client):
    m = client.post("/api/v1/matching", json={"bride": B, "groom": {**B, "birth_date": "1992-08-21"}}).json()
    assert m["kootas"][0]["looks_at"].startswith("temperament") and m["band"].startswith(("below", "18", "25", "above"))


def test_vastu_in_hindi_and_hinglish(client):
    rooms = [{"room": r, "cell": f"{i % 3},{i // 3 % 3}"} for i, r in
             enumerate(["kitchen", "puja", "toilet", "study", "master_bedroom", "entrance", "bedroom", "borewell", "store"])]
    body = {"rooms": rooms, "site": {"plot_shape": "irregular", "cut_corner": "NE", "lower_side": "SW", "road_side": "E"}}
    v = client.post("/api/v1/vastu/evaluate", json={**body, "language": "hi"}).json()
    texts = [v["brahmasthan"]["note"], v["boundary"], *v["daylight_airflow"]]
    for r in v["rooms"]:
        texts += [r["room_label"], r["verdict"], r["zone"]["name"], r["zone"]["deity"], r["zone"]["element"], *r["no_demolition_remedies"]]
        texts += [r["practical"]] if r.get("practical") else []
    for x in v["site"]:
        texts += [x["check_label"], x["verdict"], x["rule"]]
    assert english_left(texts) == []
    h = client.post("/api/v1/vastu/evaluate", json={**body, "language": "hinglish"}).json()
    assert h["rooms"][0]["room_label"] == "rasoi" and h["score"] == v["score"]
    e = client.post("/api/v1/vastu/evaluate", json=body).json()
    assert e["rooms"][0]["verdict"] in ("preferred", "acceptable", "discouraged") and "room_label" not in e["rooms"][0]


def test_numerology_note_in_hindi(client):
    n = client.post("/api/v1/numerology", json={"name": "Ravi", "birth_date": "1992-08-21", "language": "hi"}).json()
    assert DEV.search(n["evidence_note"]) and n["birth"]["full_date_number"]["single_digit"] == 5
