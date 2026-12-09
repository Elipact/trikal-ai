"""Phase 15: preregistered experiments, enrolment rules, paired analysis, conclusions.

All forecasts here are invented numbers for invented events; the "arms" are labels on those
numbers. Nothing in this file is evidence about any forecasting method.
"""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from core import db
from core.errors import ApiError
from services import research

FUTURE = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
PROTOCOL = {
    "title": "Fictional comparison", "question": "Do invented arm-B numbers beat a base rate?",
    "hypothesis": "Arm B has a lower Brier score than arm A.", "design": "prospective",
    "arms": [{"code": "A", "information_access": "the historical base rate only"},
             {"code": "B", "information_access": "birth date, time and place only"}],
    "baseline_arm": "A", "test_arm": "B", "min_paired_cases": 10,
    "analysis_plan": "Mean paired difference in Brier score with a bootstrap interval.",
}


@pytest.fixture()
def pid(client) -> str:
    return client.post("/api/v1/personas", json={"alias": "Fictional", "consent_store_profile": True}).json()["id"]


def forecast(client, pid, p) -> str:
    r = client.post("/api/v1/forecasts", json={"persona_id": pid, "question": "Fictional event?", "criteria": "C",
                                               "deadline": FUTURE, "probability": p, "basis": "invented"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def registered(client, **changes) -> str:
    eid = client.post("/api/v1/experiments", json={"protocol": {**PROTOCOL, **changes}}).json()["id"]
    assert client.post(f"/api/v1/experiments/{eid}/register").status_code == 200
    return eid


def enrol(client, eid, fid, arm, case):
    return client.post(f"/api/v1/experiments/{eid}/enrolments", json={"forecast_id": fid, "arm": arm, "case_key": case})


def run_cases(client, pid, eid, cases):
    """cases: list of (p_arm_A, p_arm_B, occurred). Enrol first, resolve afterwards."""
    pairs = []
    for i, (pa, pb, _) in enumerate(cases):
        fa, fb = forecast(client, pid, pa), forecast(client, pid, pb)
        assert enrol(client, eid, fa, "A", f"case {i}").status_code == 201
        assert enrol(client, eid, fb, "B", f"case {i}").status_code == 201
        pairs.append((fa, fb))
    for (fa, fb), (_, _, occurred) in zip(pairs, cases):
        if occurred:
            for f in (fa, fb):
                client.post(f"/api/v1/forecasts/{f}/outcome", json={"occurred": True, "evidence": "fictional"})
    return pairs


# ---- protocol -------------------------------------------------------------

def test_protocol_validation(client):
    def code(**changes):
        r = client.post("/api/v1/experiments", json={"protocol": {**PROTOCOL, **changes}})
        return r.status_code, (r.json().get("error") or {}).get("field")
    assert code()[0] == 201
    assert code(arms=[PROTOCOL["arms"][0]]) == (422, "arms")
    assert code(arms=[{"code": "A", "information_access": "x"}, {"code": "Z", "information_access": "y"}]) == (422, "arms")
    assert code(arms=[{"code": "A", "information_access": "x"}, {"code": "B", "information_access": " "}]) == (422, "arms")
    assert code(arms=[{"code": "A", "information_access": "x"}, {"code": "A", "information_access": "y"}]) == (422, "arms")
    assert code(baseline_arm="B") == (422, "baseline_arm") and code(test_arm="C") == (422, "baseline_arm")
    assert code(min_paired_cases=3) == (422, "min_paired_cases") and code(design="vibes") == (422, "design")
    assert code(hypothesis=" ") == (422, "hypothesis") and code(analysis_plan="") == (422, "analysis_plan")
    v = client.get("/api/v1/experiments/vocabulary").json()
    assert set(v["arms"]) == set("ABCDEFGH") and "cannot be edited" in v["note"]


def test_registration_freezes_the_protocol(client, settings):
    eid = client.post("/api/v1/experiments", json={"protocol": PROTOCOL}).json()["id"]
    edited = client.post(f"/api/v1/experiments/{eid}/protocol", json={"protocol": {**PROTOCOL, "min_paired_cases": 20}})
    assert edited.status_code == 200 and edited.json()["protocol"]["min_paired_cases"] == 20   # drafts can change
    reg = client.post(f"/api/v1/experiments/{eid}/register").json()
    assert reg["status"] == "registered" and len(reg["protocol_sha256"]) == 64 and reg["protocol_unchanged_since_registration"]
    assert reg["protocol"]["interval_level"] == 0.95 and reg["protocol"]["arms"][1]["name"] == "Vedic birth-chart only"
    r = client.post(f"/api/v1/experiments/{eid}/protocol", json={"protocol": PROTOCOL})
    assert r.status_code == 409 and r.json()["error"]["code"] == "protocol_locked"
    assert client.post(f"/api/v1/experiments/{eid}/register").status_code == 409
    r = client.delete(f"/api/v1/experiments/{eid}")
    assert r.status_code == 409 and "stay on record" in r.json()["error"]["message"]
    conn = db.connect(settings.db_path)
    for sql in ("UPDATE experiments SET protocol='{}'", "UPDATE experiments SET title='x'", "DELETE FROM experiments"):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)
    conn.close()
    draft = client.post("/api/v1/experiments", json={"protocol": PROTOCOL}).json()["id"]
    assert client.delete(f"/api/v1/experiments/{draft}").status_code == 200
    multi = client.post("/api/v1/experiments", json={"protocol": {**PROTOCOL, "hypotheses_tested": 5}}).json()
    assert multi["protocol"]["interval_level"] == 0.99                                           # Bonferroni: 1 - 0.05/5


# ---- enrolment ------------------------------------------------------------

def test_enrolment_rules_keep_the_comparison_honest(client, pid):
    early = forecast(client, pid, 0.6)                           # exists before the experiment
    eid = registered(client)
    r = enrol(client, eid, early, "A", "case x")
    assert r.status_code == 409 and r.json()["error"]["code"] == "registered_before_experiment"
    f1, f2, f3 = forecast(client, pid, 0.5), forecast(client, pid, 0.7), forecast(client, pid, 0.4)
    assert enrol(client, eid, f1, "A", "Case  One").json()["case_key"] == "case one"
    assert enrol(client, eid, f1, "B", "case one").json()["error"]["code"] == "already_enrolled"   # same forecast twice
    assert enrol(client, eid, f3, "A", "case one").json()["error"]["code"] == "already_enrolled"   # arm already has this case
    assert enrol(client, eid, f2, "C", "case one").status_code == 422                              # arm not in protocol
    assert enrol(client, eid, f2, "B", "  ").status_code == 422
    client.post(f"/api/v1/forecasts/{f2}/outcome", json={"occurred": True, "evidence": "fictional"})
    r = enrol(client, eid, f2, "B", "case one")
    assert r.status_code == 409 and r.json()["error"]["code"] == "outcome_known"                   # no picking winners
    no_p = client.post("/api/v1/forecasts", json={"persona_id": pid, "question": "Q?", "criteria": "C", "deadline": FUTURE,
                                                  "category": "traditional", "basis": "b"}).json()["id"]
    assert enrol(client, eid, no_p, "B", "case two").json()["error"]["code"] == "no_probability"
    assert enrol(client, eid, "nope", "B", "case two").status_code == 404
    draft = client.post("/api/v1/experiments", json={"protocol": PROTOCOL}).json()["id"]
    assert enrol(client, draft, f3, "A", "case z").json()["error"]["code"] == "not_registered"
    back = registered(client, design="backtest")
    assert enrol(client, back, early, "A", "old case").status_code == 201                          # allowed, and flagged
    assert any("Backtest" in c for c in client.get(f"/api/v1/experiments/{back}/analysis").json()["cautions"])


# ---- analysis and conclusion ----------------------------------------------

def test_insufficient_data_gives_no_verdict_and_blocks_strong_conclusions(client, pid):
    eid = registered(client)
    run_cases(client, pid, eid, [(0.5, 0.9, True)] * 4)
    a = client.get(f"/api/v1/experiments/{eid}/analysis").json()
    cmp = a["comparisons"]["B"]
    assert cmp["paired_cases"] == 4 and cmp["verdict"].startswith("insufficient data: 4 of the 10")
    assert cmp["interval"]["available"] is False and cmp["mean_brier_difference"] == pytest.approx(0.01 - 0.25)
    assert a["arms"]["A"]["brier"] == pytest.approx(0.25) and a["arms"]["B"]["brier"] == pytest.approx(0.01)
    for finding, code in (("supported", "not_supported_by_analysis"), ("not-supported", "insufficient_data")):
        r = client.post(f"/api/v1/experiments/{eid}/conclude", json={"finding": finding, "summary": "s"})
        assert r.status_code == 409 and r.json()["error"]["code"] == code
    done = client.post(f"/api/v1/experiments/{eid}/conclude", json={"finding": "inconclusive", "summary": "Too few cases."}).json()
    assert done["status"] == "concluded" and done["conclusion"]["analysis"]["comparisons"]["B"]["paired_cases"] == 4


def test_test_arm_clearly_better_can_be_concluded_as_supported(client, pid):
    eid = registered(client)
    cases = [(0.5, 0.9, True)] * 7 + [(0.5, 0.1, False)] * 5          # arm B confident and right every time
    run_cases(client, pid, eid, cases)
    # negative outcomes need a passed deadline; those five stay unresolved, so only 7 pairs count
    a = client.get(f"/api/v1/experiments/{eid}/analysis").json()
    assert a["comparisons"]["B"]["paired_cases"] == 7 and a["arms"]["B"]["awaiting_outcome"] == 5
    assert a["comparisons"]["B"]["verdict"].startswith("insufficient data: 7 of the 10")
    more = run_cases(client, pid, registered_same := eid, [(0.5, 0.9, True)] * 0)   # nothing added
    assert more == []
    extra = [(0.5, 0.8, True)] * 4
    start = 100
    for i, (pa, pb, _) in enumerate(extra):
        fa, fb = forecast(client, pid, pa), forecast(client, pid, pb)
        enrol(client, eid, fa, "A", f"extra {start + i}")
        enrol(client, eid, fb, "B", f"extra {start + i}")
        for f in (fa, fb):
            client.post(f"/api/v1/forecasts/{f}/outcome", json={"occurred": True, "evidence": "fictional"})
    a = client.get(f"/api/v1/experiments/{eid}/analysis").json()
    cmp = a["comparisons"]["B"]
    assert cmp["paired_cases"] == 11 and cmp["arm_better_on"] == 11 and cmp["baseline_better_on"] == 0
    assert cmp["interval"]["available"] and cmp["interval"]["high"] < 0 and cmp["verdict"] == "scored better than the baseline"
    assert client.get(f"/api/v1/experiments/{eid}/analysis").json()["comparisons"]["B"]["interval"] == cmp["interval"]   # reproducible
    r = client.post(f"/api/v1/experiments/{eid}/conclude", json={"finding": "supported", "summary": "Invented data favoured B."})
    assert r.status_code == 200 and r.json()["conclusion"]["finding"] == "supported"
    assert any("not proof" in c for c in r.json()["conclusion"]["analysis"]["cautions"])
    assert client.post(f"/api/v1/experiments/{eid}/conclude", json={"finding": "inconclusive", "summary": "x"}).status_code == 409
    assert registered_same == eid


def test_worse_and_no_difference_verdicts(client, pid):
    worse = registered(client)
    run_cases(client, pid, worse, [(0.5, 0.1, True)] * 10)             # arm B confidently wrong
    v = client.get(f"/api/v1/experiments/{worse}/analysis").json()["comparisons"]["B"]
    assert v["verdict"] == "scored worse than the baseline" and v["interval"]["low"] > 0
    r = client.post(f"/api/v1/experiments/{worse}/conclude", json={"finding": "supported", "summary": "wishful"})
    assert r.status_code == 409 and "does not support" in r.json()["error"]["message"]
    assert client.post(f"/api/v1/experiments/{worse}/conclude",
                       json={"finding": "not-supported", "summary": "Arm B did worse."}).status_code == 200
    same = registered(client)
    run_cases(client, pid, same, [(0.6, 0.6, True)] * 5 + [(0.5, 0.7, True), (0.7, 0.5, True)] * 3)
    v = client.get(f"/api/v1/experiments/{same}/analysis").json()["comparisons"]["B"]
    assert v["paired_cases"] == 11 and v["ties"] == 5 and v["verdict"] == "no detectable difference from the baseline"


def test_enrolled_probability_is_scored_even_if_the_forecast_is_revised(client, pid):
    eid = registered(client)
    fa, fb = forecast(client, pid, 0.5), forecast(client, pid, 0.2)
    enrol(client, eid, fa, "A", "c")
    enrol(client, eid, fb, "B", "c")
    revised = client.post(f"/api/v1/forecasts/{fb}/revisions", json={"question": "Fictional event?", "criteria": "C",
                                                                    "deadline": FUTURE, "probability": 0.95, "basis": "late change"}).json()["id"]
    for f in (fa, revised):
        client.post(f"/api/v1/forecasts/{f}/outcome", json={"occurred": True, "evidence": "fictional"})
    a = client.get(f"/api/v1/experiments/{eid}/analysis").json()
    assert a["arms"]["B"]["brier"] == pytest.approx(0.64)              # 0.2 was enrolled, not the later 0.95
    assert a["comparisons"]["B"]["mean_brier_difference"] == pytest.approx(0.64 - 0.25)


def test_voided_cases_are_counted_not_scored(client, pid):
    eid = registered(client)
    fa, fb = forecast(client, pid, 0.5), forecast(client, pid, 0.8)
    enrol(client, eid, fa, "A", "c")
    enrol(client, eid, fb, "B", "c")
    client.post(f"/api/v1/forecasts/{fa}/outcome", json={"occurred": True, "evidence": "fictional"})
    client.post(f"/api/v1/forecasts/{fb}/void", json={"state": "invalid", "reason": "criteria ambiguous"})
    a = client.get(f"/api/v1/experiments/{eid}/analysis").json()
    assert a["arms"]["B"]["closed_without_outcome"] == 1 and a["arms"]["B"]["resolved"] == 0
    assert a["comparisons"]["B"]["paired_cases"] == 0


def test_findings_register_keeps_negative_and_abandoned_results(client, pid):
    a = registered(client)
    client.post(f"/api/v1/experiments/{a}/conclude", json={"finding": "inconclusive", "summary": "No cases were collected."})
    b = registered(client)
    assert client.post(f"/api/v1/experiments/{b}/abandon", json={"reason": " "}).status_code == 422
    assert client.post(f"/api/v1/experiments/{b}/abandon", json={"reason": "The event definition was unusable."}).json()["status"] == "abandoned"
    registered(client)                                                  # still open: not in the register
    reg = client.get("/api/v1/experiments/findings").json()
    assert reg["counts"] == {"supported": 0, "not-supported": 0, "inconclusive": 1, "abandoned": 1}
    assert {e["id"] for e in reg["experiments"]} == {a, b} and "did not support" in reg["note"]
    assert len(client.get("/api/v1/experiments").json()) == 3
    assert client.post(f"/api/v1/experiments/{b}/conclude", json={"finding": "inconclusive", "summary": "x"}).status_code == 409


def test_persona_deletion_removes_enrolments_and_owner_isolation(client, pid, settings):
    eid = registered(client)
    run_cases(client, pid, eid, [(0.5, 0.9, True)] * 2)
    assert len(client.get(f"/api/v1/experiments/{eid}").json()["enrolled"]) == 4
    conn = db.connect(settings.db_path)
    conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES('other','x','owner','active',?)", (db.now(),))
    assert research.list_experiments(conn, "other") == []
    for call in (lambda: research.get(conn, "other", eid), lambda: research.analysis(conn, "other", eid),
                 lambda: research.conclude(conn, "other", eid, "inconclusive", "x")):
        with pytest.raises(ApiError) as e:
            call()
        assert e.value.status == 404
    conn.close()
    client.delete(f"/api/v1/personas/{pid}")                           # privacy deletion wins over the research record
    after = client.get(f"/api/v1/experiments/{eid}").json()
    assert after["enrolled"] == [] and after["status"] == "registered" and after["protocol_unchanged_since_registration"]
    assert client.get(f"/api/v1/experiments/{eid}/analysis").json()["arms"]["A"]["enrolled"] == 0
