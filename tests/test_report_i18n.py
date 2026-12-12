"""The combined report reads in Hindi and Hinglish, not English (v0.36)."""
import re
from datetime import date, time

import pytest

from services import report

DEV = re.compile("[ऀ-ॿ]")
ENGLISH = re.compile(r"\b(the|and|with|period|begins|lord|house|from|which|are)\b")
BODY = {"name": "Asha Verma", "birth_date": date(1990, 5, 15), "birth_time": time(10, 30), "latitude": 28.61, "longitude": 77.21,
        "timezone": "Asia/Kolkata", "big_five": {"e1": 5, "e2": 1, "a1": 4, "a2": 2, "c1": 2, "c2": 4, "n1": 1, "n2": 5, "o1": 5, "o2": 5},
        "past_events": [{"on": date(2015, 6, 1), "text": "x"}], "goals": [{"text": "x", "target_date": date(2028, 1, 1)}],
        "home": {"layout": "residential", "bearing": 0, "rooms": [{"room": "kitchen", "cell": "0,0"}, {"room": "store", "cell": "0,2"}],
                 "site": {"plot_shape": "square", "lower_side": "SW"}},
        "partner": {"birth_date": date(1988, 11, 2), "birth_time": time(6, 15), "timezone": "Asia/Kolkata", "latitude": 28.61, "longitude": 77.21},
        "palm_answers": {"shape": "fire"}, "face_answers": {"eyes": "large"}}
USER_TEXT = {"x"}


def texts(r):
    for s in r["sections"]:
        yield s["title"]
        yield s["note"]
        for f in s["facts"]:
            yield f["label"]
            yield str(f["value"])
            yield f["hint"]
    for c in r["conclusion"]:
        yield c["title"]
        yield c["text"]
    for s in r["sections"]:
        for v in s["visuals"]:
            if v["type"] == "houses":
                for h in v["items"]:
                    yield h["rashi"]
                    yield h["lord"]
            elif v["type"] == "chips":
                yield from v["items"]
            elif v["type"] in ("bars", "dignity"):
                yield from (i["label"] for i in v["items"])


@pytest.mark.parametrize("year", [1990, 1975, 2003])
def test_hindi_report_has_no_english_left(year):
    r = report.build({**BODY, "birth_date": date(year, 5, 15), "language": "hi"}, date(2026, 12, 12))
    left = [x for x in texts(r) if x and x not in USER_TEXT and not DEV.search(x) and re.search(r"[A-Za-z]{4,}", x)]
    assert left == []
    assert not [x for x in texts(r) if ENGLISH.search(x)]


def test_hinglish_report_has_no_english_sentences_left():
    r = report.build({**BODY, "language": "hinglish"}, date(2026, 12, 12))
    assert not [x for x in texts(r) if ENGLISH.search(x)]


def test_english_report_is_unchanged():
    r = report.build({**BODY, "language": "en"}, date(2026, 12, 12))
    assert any("Lord" in x for x in texts(r)) and not any(DEV.search(x) for x in texts(r))
