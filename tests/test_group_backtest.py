"""Group backtest across consenting personas, with a shuffled-birth control (v0.39)."""
import random
from datetime import date, time, timedelta

import pytest

from services import backtest as BT
from services import group_backtest as G

TODAY = date(2026, 12, 12)


def random_people(rng, n, events_each):
    people = []
    for i in range(n):
        b = {"birth_date": date(1960 + rng.randrange(0, 40), rng.randrange(1, 13), rng.randrange(1, 28)),
             "birth_time": time(rng.randrange(0, 24), rng.randrange(0, 60)), "timezone": "Asia/Kolkata",
             "latitude": 20 + rng.random() * 10, "longitude": 72 + rng.random() * 15, "fold": None, "ayanamsha": "lahiri",
             "node_type": "mean", "birth_time_uncertainty_minutes": 0, "birth_time_accuracy": "exact"}
        s = b["birth_date"] + timedelta(days=365 * 17)
        evs = [(s + timedelta(days=rng.randrange(0, (date(2026, 12, 1) - s).days)), rng.choice(["career", "marriage", "money", "health"]))
               for _ in range(events_each)]
        people.append((f"p{i}", b, evs))
    return people


def test_poisson_binomial_tail():
    assert G.poisson_binomial_tail(0, [0.3, 0.6]) == pytest.approx(1.0)
    assert G.poisson_binomial_tail(2, [0.5, 0.5]) == pytest.approx(0.25)
    assert G.poisson_binomial_tail(1, [0.2, 0.3]) == pytest.approx(1 - 0.8 * 0.7)
    assert G.poisson_binomial_tail(3, [0.9, 0.9]) == 0.0


def test_no_effect_data_rarely_looks_significant():
    """60 random datasets of 10 people with no real effect: the pooled p-value falls under 0.05 about 5% of the time."""
    rng = random.Random(11)
    alarms = sum(G.analyse(random_people(rng, 10, 6), TODAY, shuffles=0)["p_value"] < 0.05 for _ in range(60))
    assert alarms <= 8


def test_planted_effect_is_found_and_passes_the_shuffled_control():
    rng = random.Random(5)
    people = []
    for pid, b, _ in random_people(rng, 10, 0):
        p = G._Person(pid, b, TODAY)
        evs = []
        for a0, b0, _, lord in p.ads:
            if lord in p.linked["career"] and a0 > p.start and b0 < p.end and len(evs) < 4:
                evs.append(((a0 + (b0 - a0) / 2).date(), "career"))
        people.append((pid, b, evs))
    r = G.analyse(people, TODAY, shuffles=100)
    assert r["fits"] == r["events"] >= 20
    assert r["p_value"] < 0.001 and r["shuffled_control"]["p_value"] < 0.05 and r["verdict"].startswith("fits exceed chance and")


def test_only_consenting_personas_with_clean_events_count(client):
    birth = {"birth_date": "1985-03-04", "birth_time": "06:30:00", "timezone": "Asia/Kolkata", "latitude": 25.6, "longitude": 85.1}

    def persona(consent):
        pid = client.post("/api/v1/personas", json={"alias": "Fictional", "consent_store_profile": True, "birth": birth}).json()["id"]
        if consent:
            assert client.post(f"/api/v1/personas/{pid}/consents", json={"purpose": "research_participation"}).status_code == 201
        return pid
    yes, no = persona(True), persona(False)
    for pid in (yes, no):
        for d in ("2008-05-01", "2012-09-10", "2019-01-20"):
            assert client.post(f"/api/v1/personas/{pid}/events", json={"title": "Fictional job", "domain": "career", "date_start": d}).status_code == 201
    client.post(f"/api/v1/personas/{yes}/events", json={"title": "Fictional, month only", "domain": "career", "date_start": "2015-04",
                                                       "date_precision": "month"})
    client.post(f"/api/v1/personas/{yes}/events", json={"title": "Fictional, disputed", "domain": "career", "date_start": "2016-04-01",
                                                       "evidence_state": "disputed"})
    client.post(f"/api/v1/personas/{yes}/events", json={"title": "Fictional growth", "domain": "personal-growth", "date_start": "2017-04-01"})
    r = client.post("/api/v1/backtest/group", params={"shuffles": 0})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["people"] == 1 and j["events"] == 3 and j["skipped_personas"]["no_research_consent"] == 1
    assert j["verdict"].startswith("not enough data")
    assert client.post("/api/v1/backtest/group", params={"shuffles": 5000}).status_code == 422
