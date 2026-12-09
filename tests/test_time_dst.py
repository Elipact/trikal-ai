"""Nonexistent and ambiguous local times are detected, never silently resolved."""
from datetime import datetime

import pytest

from astronomy_engine.time_conversion import (TimeConversionError, local_to_utc,
                                              utc_offset_hours)

BODY = {"birth_date": "2024-11-03", "birth_time": "01:30:00", "timezone": "America/New_York",
        "latitude": 40.71, "longitude": -74.0}


def test_nonexistent_time_rejected():
    with pytest.raises(TimeConversionError) as e:
        local_to_utc(datetime(2024, 3, 10, 2, 30), "America/New_York")
    assert e.value.code == "nonexistent_local_time"


def test_ambiguous_time_needs_fold():
    with pytest.raises(TimeConversionError) as e:
        local_to_utc(datetime(2024, 11, 3, 1, 30), "America/New_York")
    assert e.value.code == "ambiguous_local_time"
    first = local_to_utc(datetime(2024, 11, 3, 1, 30), "America/New_York", fold=0)
    second = local_to_utc(datetime(2024, 11, 3, 1, 30), "America/New_York", fold=1)
    assert (first.hour, second.hour) == (5, 6)  # EDT (UTC-4) then EST (UTC-5)
    assert utc_offset_hours(datetime(2024, 11, 3, 1, 30), "America/New_York", 1) == -5.0


def test_india_1945_clock_set_back_is_ambiguous():
    # IANA: India left +06:30 war time on 1945-10-15, repeating part of that night.
    with pytest.raises(TimeConversionError) as e:
        local_to_utc(datetime(1945, 10, 14, 23, 30), "Asia/Kolkata")
    assert e.value.code == "ambiguous_local_time"


def test_ordinary_time_ignores_fold():
    a = local_to_utc(datetime(2000, 1, 1, 12, 0), "Asia/Kolkata")
    assert a == local_to_utc(datetime(2000, 1, 1, 12, 0), "Asia/Kolkata", fold=1)
    assert (a.hour, a.minute) == (6, 30)


def test_api_reports_ambiguity_and_accepts_fold(client):
    r = client.post("/api/v1/charts/calculate", json=BODY)
    assert r.status_code == 422 and r.json()["error"]["code"] == "ambiguous_local_time"
    a = client.post("/api/v1/charts/calculate", json={**BODY, "fold": 0}).json()
    b = client.post("/api/v1/charts/calculate", json={**BODY, "fold": 1}).json()
    assert a["input"]["utc_offset_hours"] == -4.0 and b["input"]["utc_offset_hours"] == -5.0
    assert a["lagna"]["longitude"] != b["lagna"]["longitude"]
    gap = {**BODY, "birth_date": "2024-03-10", "birth_time": "02:30:00"}
    assert client.post("/api/v1/charts/calculate", json=gap).json()["error"]["code"] == "nonexistent_local_time"
    assert client.post("/api/kundali", json=BODY).status_code == 422  # legacy route too
