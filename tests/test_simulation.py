"""Phase 14: deterministic what-if calculators, checked against closed-form formulas."""
import math
import sqlite3
from datetime import date

import pytest

from core import db
from core.errors import ApiError
from services import simulation as sim

BASE = {"starting_amount": 100000, "monthly_contribution": 5000, "annual_return_pct": 8, "horizon_months": 120}


def test_zero_return_is_plain_addition():
    r = sim.savings({"starting_amount": 1000, "monthly_contribution": 100, "horizon_months": 24})
    assert r["result"]["final_balance"] == 1000 + 100 * 24 == r["result"]["total_paid_in"]
    assert r["result"]["growth_before_tax"] == 0 and r["result"]["fees_paid"] == 0 and r["result"]["tax_on_gains"] == 0
    assert r["result"]["final_after_tax_in_todays_money"] == 3400.0


def test_constant_return_matches_the_annuity_formula():
    r = sim.savings(BASE)
    i = 1.08 ** (1 / 12) - 1
    n = 120
    expected = 100000 * (1 + i) ** n + 5000 * ((1 + i) ** n - 1) / i
    assert r["result"]["final_balance"] == pytest.approx(expected, abs=0.01)
    assert r["result"]["total_paid_in"] == 100000 + 5000 * 120
    # Lump sum only: ten years at 8% is exactly 1.08 ** 10.
    lump = sim.savings({"starting_amount": 100000, "annual_return_pct": 8, "horizon_months": 120})
    assert lump["result"]["final_balance"] == pytest.approx(100000 * 1.08 ** 10, abs=0.01)


def test_inflation_fee_and_tax_each_do_what_they_say():
    lump = {"starting_amount": 100000, "annual_return_pct": 8, "horizon_months": 120}
    real = sim.savings({**lump, "annual_inflation_pct": 5})["result"]
    assert real["final_balance"] == pytest.approx(100000 * 1.08 ** 10, abs=0.01)                 # nominal unchanged
    assert real["final_after_tax_in_todays_money"] == pytest.approx(100000 * (1.08 / 1.05) ** 10, abs=0.01)
    same = sim.savings({**lump, "annual_return_pct": 5, "annual_inflation_pct": 5})["result"]
    assert same["final_after_tax_in_todays_money"] == pytest.approx(100000, abs=0.01)             # return = inflation
    fee = sim.savings({**lump, "annual_fee_pct": 1})["result"]
    assert fee["final_balance"] == pytest.approx(100000 * (1.08 * 0.99) ** 10, abs=0.01)
    assert fee["fees_paid"] > 0 and fee["final_balance"] < real["final_balance"]
    tax = sim.savings({**lump, "tax_on_gains_pct": 20})["result"]
    gain = 100000 * 1.08 ** 10 - 100000
    assert tax["tax_on_gains"] == pytest.approx(0.2 * gain, abs=0.01)
    assert tax["final_after_tax"] == pytest.approx(100000 + 0.8 * gain, abs=0.01)
    loss = sim.savings({**lump, "annual_return_pct": -10, "tax_on_gains_pct": 20})["result"]
    assert loss["tax_on_gains"] == 0 and loss["final_balance"] == pytest.approx(100000 * 0.9 ** 10, abs=0.01)


def test_contribution_step_up_once_a_year():
    r = sim.savings({"monthly_contribution": 1000, "contribution_step_up_pct": 10, "horizon_months": 36})
    assert r["result"]["total_paid_in"] == pytest.approx(12 * (1000 + 1100 + 1210))
    assert [y["monthly_contribution"] for y in r["yearly"]] == [1000.0, 1100.0, 1210.0]
    assert [y["month"] for y in r["yearly"]] == [12, 24, 36]
    odd = sim.savings({"monthly_contribution": 1000, "horizon_months": 30})
    assert [y["month"] for y in odd["yearly"]] == [12, 24, 30]                                    # horizon row always present


def test_goal_month_shortfall_and_required_contribution():
    r = sim.savings({**BASE, "annual_inflation_pct": 5, "goal_amount_today": 1500000})
    res = r["result"]
    assert res["goal_reached"] is False and res["goal_first_reached_in_month"] is None
    assert res["shortfall_in_todays_money"] == pytest.approx(1500000 - res["final_after_tax_in_todays_money"], abs=0.01)
    need = r["required_monthly_contribution_for_goal"]
    assert need > 5000
    hit = sim.savings({**BASE, "annual_inflation_pct": 5, "goal_amount_today": 1500000, "monthly_contribution": need})["result"]
    assert hit["final_after_tax_in_todays_money"] == pytest.approx(1500000, abs=1.0)              # plugging it back works
    assert hit["goal_reached"] is True and hit["goal_first_reached_in_month"] == 120
    easy = sim.savings({**BASE, "goal_amount_today": 200000})
    assert easy["result"]["goal_reached"] is True and easy["result"]["goal_first_reached_in_month"] < 24
    assert easy["required_monthly_contribution_for_goal"] == 0.0                                  # lump sum alone gets there
    none = sim.savings(BASE)
    assert none["result"]["goal_reached"] is None and none["required_monthly_contribution_for_goal"] is None


def test_sensitivity_changes_one_assumption_at_a_time_and_ranks_by_swing():
    r = sim.savings({**BASE, "annual_inflation_pct": 5, "annual_fee_pct": 1})
    rows = {s["assumption"]: s for s in r["sensitivity"]}
    assert set(rows) == {"annual_return_pct", "annual_inflation_pct", "annual_fee_pct", "monthly_contribution", "horizon_months"}
    base = r["result"]["final_after_tax_in_todays_money"]
    assert rows["annual_return_pct"]["lower"] < base < rows["annual_return_pct"]["higher"]
    assert rows["annual_inflation_pct"]["lower"] > base > rows["annual_inflation_pct"]["higher"]  # more inflation, less value
    assert rows["annual_fee_pct"]["lower"] > base > rows["annual_fee_pct"]["higher"]
    higher = sim.savings({**BASE, "annual_inflation_pct": 5, "annual_fee_pct": 1, "annual_return_pct": 10})["result"]
    assert rows["annual_return_pct"]["higher"] == higher["final_after_tax_in_todays_money"]
    swings = [s["swing"] for s in r["sensitivity"]]
    assert swings == sorted(swings, reverse=True)
    edge = sim.savings({"starting_amount": 1000, "horizon_months": 6})
    edge_rows = {s["assumption"]: s for s in edge["sensitivity"]}
    assert edge_rows["annual_fee_pct"]["lower"] is None and edge_rows["horizon_months"]["lower"] is None   # out of range: not invented


def test_scenarios_are_compared_side_by_side_without_probabilities():
    r = sim.savings({**BASE, "goal_amount_today": 1200000},
                    {"lower return": {"annual_return_pct": 5}, "save more": {"monthly_contribution": 8000},
                     "higher inflation": {"annual_inflation_pct": 7}})
    names = [s["name"] for s in r["scenarios"]]
    assert names == ["base", "lower return", "save more", "higher inflation"]
    by = {s["name"]: s for s in r["scenarios"]}
    assert by["base"]["final_balance"] == r["result"]["final_balance"]
    assert by["lower return"]["final_balance"] < by["base"]["final_balance"] < by["save more"]["final_balance"]
    assert by["save more"]["changes"] == {"monthly_contribution": 8000}
    assert r["category"] == "CONDITIONAL SCENARIO" and r["probability"] is None and r["uses_astrological_input"] is False
    text = str(r).lower()
    assert "likely" not in text.replace("no likelihood", "") and "chance" not in text and "%" not in str(r["scenarios"])
    assert any("not a prediction" in x for x in r["limits"])


@pytest.mark.parametrize("bad,field", [
    ({"horizon_months": 0}, "horizon_months"), ({"horizon_months": 721}, "horizon_months"),
    ({"horizon_months": 12.5}, "horizon_months"), ({"horizon_months": True}, "horizon_months"),
    ({}, "horizon_months"),
    ({"horizon_months": 12, "starting_amount": -1}, "starting_amount"),
    ({"horizon_months": 12, "annual_return_pct": 51}, "annual_return_pct"),
    ({"horizon_months": 12, "annual_return_pct": "8"}, "annual_return_pct"),
    ({"horizon_months": 12, "annual_inflation_pct": float("nan")}, "annual_inflation_pct"),
    ({"horizon_months": 12, "monthly_contribution": float("inf")}, "monthly_contribution"),
    ({"horizon_months": 12, "tax_on_gains_pct": 61}, "tax_on_gains_pct"),
    ({"horizon_months": 12, "lucky_number": 7}, "lucky_number"),
    ({"horizon_months": 12, "moon_sign": "Tula"}, "moon_sign"),
    ({"horizon_months": 12, "currency": "<b>"}, "currency"),
])
def test_bad_inputs_are_refused_with_the_field_named(bad, field):
    with pytest.raises(ApiError) as e:
        sim.savings(bad)
    assert e.value.status == 422 and e.value.field == field


def test_variant_rules():
    for variants in ({"x": {}}, {"x": {"currency": "USD"}}, {"x": {"annual_return_pct": 99}},
                     {str(i): {"annual_return_pct": i} for i in range(6)}):
        with pytest.raises(ApiError):
            sim.savings(BASE, variants)
    assert len(sim.savings(BASE, {str(i): {"annual_return_pct": i} for i in range(5)})["scenarios"]) == 6


def test_extreme_but_valid_inputs_stay_finite():
    r = sim.savings({"starting_amount": 1e13, "monthly_contribution": 1e13, "annual_return_pct": 50,
                     "contribution_step_up_pct": 100, "horizon_months": 720})
    assert math.isfinite(r["result"]["final_balance"])
    worst = sim.savings({"starting_amount": 1000, "annual_return_pct": -50, "annual_inflation_pct": 50, "horizon_months": 720})
    assert 0 <= worst["result"]["final_after_tax_in_todays_money"] < 1


def test_milestone_arithmetic():
    r = sim.milestone({"total_hours": 300, "hours_done": 60, "hours_per_week": 6, "start_date": "2027-01-04", "label": "Fictional course"})
    assert r["result"] == {"hours_remaining": 240.0, "calendar_weeks": 40.0, "finish_date": "2027-10-11"}
    assert date.fromisoformat(r["result"]["finish_date"]) - date(2027, 1, 4) == __import__("datetime").timedelta(days=280)
    off = sim.milestone({"total_hours": 240, "hours_per_week": 6, "weeks_off_per_year": 4, "start_date": "2027-01-04"})
    assert off["result"]["calendar_weeks"] == pytest.approx(40 * 52 / 48, abs=0.05)
    faster = {v["hours_per_week"]: v for v in r["pace_variations"]}
    assert faster[9.0]["calendar_weeks"] == pytest.approx(240 / 9, abs=0.05) and faster[3.0]["calendar_weeks"] == 80.0
    assert r["probability"] is None and "not a prediction" in r["limits"][-1]
    for bad in ({"total_hours": 10, "hours_per_week": 0, "start_date": "2027-01-01"},
                {"total_hours": 10, "hours_done": 11, "hours_per_week": 1, "start_date": "2027-01-01"},
                {"total_hours": 10, "hours_per_week": 1, "start_date": "soon"},
                {"total_hours": 10, "hours_per_week": 1, "start_date": "2027-01-01", "weeks_off_per_year": 52},
                {"total_hours": 10, "hours_per_week": 1, "start_date": "2027-01-01", "dasha": "Guru"}):
        with pytest.raises(ApiError):
            sim.milestone(bad)


# ---- API and saved runs ---------------------------------------------------

def test_api_compute_save_list_delete(client, settings):
    r = client.post("/api/v1/simulations/savings", json={"inputs": BASE, "variants": {"lower": {"annual_return_pct": 4}}})
    assert r.status_code == 200 and "saved" not in r.json() and len(r.json()["scenarios"]) == 2
    assert client.get("/api/v1/simulations").json() == []                                         # nothing stored unless asked
    pid = client.post("/api/v1/personas", json={"alias": "Fictional", "consent_store_profile": True}).json()["id"]
    saved = client.post("/api/v1/simulations/savings", json={"inputs": BASE, "save": True, "persona_id": pid, "label": "House fund"}).json()
    m = client.post("/api/v1/simulations/milestone", json={"inputs": {"total_hours": 100, "hours_per_week": 5, "start_date": "2027-01-01"},
                                                           "save": True}).json()
    rid = saved["saved"]["simulation_run_id"]
    listed = client.get("/api/v1/simulations").json()
    assert {(x["kind"], x["label"], x["persona_alias"]) for x in listed} == {("savings", "House fund", "Fictional"), ("milestone", None, None)}
    again = client.get(f"/api/v1/simulations/{rid}").json()
    assert again["result"]["result"] == saved["result"] and again["result"]["inputs"] == saved["inputs"]

    def code(path, body):
        resp = client.post(path, json=body)
        return resp.status_code, (resp.json().get("error") or {}).get("field")
    assert code("/api/v1/simulations/savings", {"inputs": {"horizon_months": 0}}) == (422, "horizon_months")
    assert code("/api/v1/simulations/savings", {"inputs": BASE, "persona_id": pid}) == (422, "persona_id")
    assert code("/api/v1/simulations/savings", {"inputs": BASE, "save": True, "persona_id": "nope"})[0] == 404
    conn = db.connect(settings.db_path)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE simulation_runs SET label='x'")
    conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES('other','x','owner','active',?)", (db.now(),))
    assert sim.list_runs(conn, "other") == []
    with pytest.raises(ApiError):
        sim.get(conn, "other", rid)
    conn.close()
    assert client.delete(f"/api/v1/personas/{pid}").json()["deleted_rows"]["simulation_runs"] == 1
    assert [x["kind"] for x in client.get("/api/v1/simulations").json()] == ["milestone"]         # persona's run went with it
    assert client.delete(f"/api/v1/simulations/{m['saved']['simulation_run_id']}").status_code == 200
    assert client.get(f"/api/v1/simulations/{rid}").status_code == 404
