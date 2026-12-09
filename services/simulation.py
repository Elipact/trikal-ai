"""What-if calculators: plain arithmetic under assumptions the user states.

Everything here is a CONDITIONAL SCENARIO: "if these numbers held, this is what
the arithmetic gives". There is no probability, no interval and no forecast,
because the system has no data from which to estimate how likely any assumption
is. Nothing in these calculators reads a birth chart or any astrological input.

Savings model (one account, constant rates):
  - monthly compounding; the monthly growth factor is (1 + net annual return) ** (1/12)
  - net annual return = (1 + annual_return) * (1 - annual_fee) - 1
  - the contribution is added at the end of each month and steps up once a year
  - "real" amounts are divided by (1 + inflation) ** years, i.e. expressed in today's money
  - tax is applied once, at the end, to the gain (final balance minus everything paid in)
Real markets do not deliver constant returns; the same average return with ups and downs
gives a different result. This model cannot show that.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from datetime import date, timedelta

from core import db
from core.errors import invalid, not_found

from . import persona

MAX_MONTHS = 720
MAX_AMOUNT = 1e13
SAVINGS_FIELDS = {
    # name: (minimum, maximum, default)
    "starting_amount": (0.0, MAX_AMOUNT, 0.0),
    "monthly_contribution": (0.0, MAX_AMOUNT, 0.0),
    "contribution_step_up_pct": (-50.0, 100.0, 0.0),
    "annual_return_pct": (-50.0, 50.0, 0.0),
    "annual_fee_pct": (0.0, 10.0, 0.0),
    "annual_inflation_pct": (-10.0, 50.0, 0.0),
    "tax_on_gains_pct": (0.0, 60.0, 0.0),
    "goal_amount_today": (0.0, MAX_AMOUNT, 0.0),
}
SENSITIVITY = (("annual_return_pct", 2.0, "percentage points"), ("annual_inflation_pct", 2.0, "percentage points"),
               ("annual_fee_pct", 0.5, "percentage points"), ("monthly_contribution", 10.0, "percent"),
               ("horizon_months", 12, "months"))
LIMITS = [
    "Rates are held constant; real returns and inflation vary from year to year.",
    "No volatility: the order in which good and bad years arrive is ignored.",
    "Tax is modelled as one charge on the total gain at the end; real tax rules differ.",
    "One account, no withdrawals, no missed contributions.",
    "The result is arithmetic on your assumptions, not a prediction and not financial advice.",
]


def _clean_savings(inputs: dict) -> dict:
    out = {}
    for name, (lo, hi, default) in SAVINGS_FIELDS.items():
        v = inputs.get(name, default)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or math.isnan(v) or math.isinf(v):
            raise invalid(f"{name} must be a number", name)
        if not lo <= v <= hi:
            raise invalid(f"{name} must be between {lo:g} and {hi:g}", name)
        out[name] = float(v)
    months = inputs.get("horizon_months")
    if isinstance(months, bool) or not isinstance(months, int) or not 1 <= months <= MAX_MONTHS:
        raise invalid(f"horizon_months must be a whole number from 1 to {MAX_MONTHS}", "horizon_months")
    out["horizon_months"] = months
    unknown = set(inputs) - set(out) - {"currency"}
    if unknown:
        raise invalid(f"unknown inputs: {sorted(unknown)}", sorted(unknown)[0])
    currency = str(inputs.get("currency", "INR"))[:8]
    if not currency.isalnum():
        raise invalid("currency must be a short code such as INR", "currency")
    out["currency"] = currency
    return out


def _project(p: dict, months: int | None = None, contribution: float | None = None) -> list[dict]:
    """Month-end states. Unrounded; used by every other function."""
    net = (1 + p["annual_return_pct"] / 100) * (1 - p["annual_fee_pct"] / 100) - 1
    gross_m = (1 + p["annual_return_pct"] / 100) ** (1 / 12)
    net_m = (1 + net) ** (1 / 12)
    infl_m = (1 + p["annual_inflation_pct"] / 100) ** (1 / 12)
    step = 1 + p["contribution_step_up_pct"] / 100
    balance, paid_in, fees = p["starting_amount"], p["starting_amount"], 0.0
    monthly = p["monthly_contribution"] if contribution is None else contribution
    rows, deflator = [], 1.0
    for m in range(1, (months or p["horizon_months"]) + 1):
        if m > 1 and (m - 1) % 12 == 0:
            monthly *= step
        fees += balance * (gross_m - net_m)
        balance = balance * net_m + monthly
        paid_in += monthly
        deflator *= infl_m
        rows.append({"month": m, "balance": balance, "paid_in": paid_in, "fees": fees,
                     "real_balance": balance / deflator, "monthly_contribution": monthly})
    return rows


def _after_tax(row: dict, p: dict) -> tuple[float, float]:
    """(balance after tax on gains, the same in today's money)."""
    gain = max(row["balance"] - row["paid_in"], 0.0)
    after = row["balance"] - gain * p["tax_on_gains_pct"] / 100
    return after, after * row["real_balance"] / row["balance"] if row["balance"] else 0.0


def _final_real(p: dict, **override) -> float:
    q = {**p, **override}
    return _after_tax(_project(q)[-1], q)[1]


def _required_contribution(p: dict) -> float | None:
    """Monthly contribution (first-year level) that reaches the goal exactly at the horizon."""
    goal = p["goal_amount_today"]
    if not goal:
        return None

    def final(c: float) -> float:
        return _after_tax(_project(p, contribution=c)[-1], p)[1]
    if final(0.0) >= goal:
        return 0.0
    hi = max(goal / p["horizon_months"], 1.0)
    for _ in range(80):
        if final(hi) >= goal:
            break
        hi *= 2
    else:
        return None  # not reachable with any contribution up to the search limit
    lo = 0.0
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if final(mid) < goal else (lo, mid)
    return hi


def _summary(p: dict) -> dict:
    rows = _project(p)
    last = rows[-1]
    after, after_real = _after_tax(last, p)
    goal = p["goal_amount_today"]
    reached = None
    if goal:
        for r in rows:
            if _after_tax(r, p)[1] >= goal:
                reached = r["month"]
                break
    return {
        "final_balance": round(last["balance"], 2), "total_paid_in": round(last["paid_in"], 2),
        "growth_before_tax": round(last["balance"] - last["paid_in"], 2), "fees_paid": round(last["fees"], 2),
        "tax_on_gains": round(last["balance"] - after, 2), "final_after_tax": round(after, 2),
        "final_after_tax_in_todays_money": round(after_real, 2),
        "goal_in_todays_money": goal or None,
        "goal_reached": None if not goal else after_real >= goal,
        "goal_first_reached_in_month": reached,
        "shortfall_in_todays_money": None if not goal else round(max(goal - after_real, 0.0), 2),
    }


def savings(inputs: dict, variants: dict[str, dict] | None = None) -> dict:
    p = _clean_savings(inputs)
    rows = _project(p)
    yearly = []
    for r in rows:
        if r["month"] % 12 == 0 or r["month"] == p["horizon_months"]:
            after, after_real = _after_tax(r, p)
            yearly.append({"month": r["month"], "years": round(r["month"] / 12, 2),
                           "monthly_contribution": round(r["monthly_contribution"], 2),
                           "paid_in": round(r["paid_in"], 2), "balance": round(r["balance"], 2),
                           "after_tax_in_todays_money": round(after_real, 2)})
    base = _summary(p)
    need = _required_contribution(p)
    sensitivity = []
    base_real = base["final_after_tax_in_todays_money"]
    for name, delta, unit in SENSITIVITY:
        row = {"assumption": name, "change": f"±{delta:g} {unit}"}
        for sign, label in ((-1, "lower"), (1, "higher")):
            if unit == "percent":
                value = p[name] * (1 + sign * delta / 100)
            else:
                value = p[name] + sign * delta
            lo, hi = (1, MAX_MONTHS) if name == "horizon_months" else SAVINGS_FIELDS[name][:2]
            if not lo <= value <= hi:
                row[label] = None
                continue
            row[label] = round(_final_real(p, **{name: int(value) if name == "horizon_months" else value}), 2)
        known = [v for v in (row["lower"], row["higher"]) if v is not None]
        row["swing"] = round(max(known + [base_real]) - min(known + [base_real]), 2)
        sensitivity.append(row)
    sensitivity.sort(key=lambda r: -r["swing"])
    compared = [{"name": "base", "changes": {}, **base}]
    for name, changes in (variants or {}).items():
        if not isinstance(changes, dict) or not changes:
            raise invalid("each variant must change at least one input", "variants")
        if len(compared) > 5:
            raise invalid("at most five variants", "variants")
        if "currency" in changes:
            raise invalid("a variant cannot change the currency", "variants")
        q = _clean_savings({**inputs, **changes})
        compared.append({"name": str(name)[:60], "changes": changes, **_summary(q)})
    return {
        "category": "CONDITIONAL SCENARIO", "kind": "savings", "inputs": p,
        "conventions": {"compounding": "monthly", "contribution_timing": "end of month, stepped up once a year",
                        "net_return": "(1 + return) x (1 - fee) - 1", "real_terms": "divided by cumulative inflation",
                        "tax": "one charge on total gain at the end"},
        "result": base,
        # Rounded UP to the next 0.01 so that entering the figure shown really does reach the goal.
        "required_monthly_contribution_for_goal": None if need is None else math.ceil(need * 100 - 1e-9) / 100,
        "yearly": yearly,
        "sensitivity": sensitivity,
        "sensitivity_note": "Each row changes one assumption and leaves the rest as entered; 'swing' is the "
                            "spread of the final after-tax amount in today's money. The largest swing shows "
                            "which assumption the result depends on most.",
        "scenarios": compared,
        "limits": LIMITS,
        "probability": None,
        "probability_note": "No likelihood is given for any scenario: there is no data here to estimate one.",
        "uses_astrological_input": False,
    }


def milestone(inputs: dict) -> dict:
    """When a fixed amount of work is finished at a steady weekly pace."""
    allowed = {"total_hours", "hours_done", "hours_per_week", "weeks_off_per_year", "start_date", "label"}
    unknown = set(inputs) - allowed
    if unknown:
        raise invalid(f"unknown inputs: {sorted(unknown)}", sorted(unknown)[0])

    def number(name: str, lo: float, hi: float, default: float | None = None) -> float:
        v = inputs.get(name, default)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or math.isnan(v) or math.isinf(v) or not lo <= v <= hi:
            raise invalid(f"{name} must be a number between {lo:g} and {hi:g}", name)
        return float(v)
    total = number("total_hours", 0.5, 100_000)
    done = number("hours_done", 0, 100_000, 0)
    pace = number("hours_per_week", 0.1, 168)
    off = number("weeks_off_per_year", 0, 51, 0)
    if done > total:
        raise invalid("hours_done cannot exceed total_hours", "hours_done")
    try:
        start = date.fromisoformat(str(inputs.get("start_date")))
    except ValueError as exc:
        raise invalid("start_date must be a date like 2027-01-15", "start_date") from exc

    def finish(hours_per_week: float) -> tuple[float, date]:
        working_weeks = (total - done) / hours_per_week
        calendar_weeks = working_weeks * 52 / (52 - off)
        return calendar_weeks, start + timedelta(days=math.ceil(calendar_weeks * 7))
    weeks, end = finish(pace)
    variations = []
    for factor in (0.5, 0.75, 1.25, 1.5):
        h = pace * factor
        if h <= 168:
            w, d = finish(h)
            variations.append({"hours_per_week": round(h, 2), "calendar_weeks": round(w, 1), "finish_date": d.isoformat()})
    return {
        "category": "CONDITIONAL SCENARIO", "kind": "milestone",
        "inputs": {"label": str(inputs.get("label", ""))[:200], "total_hours": total, "hours_done": done,
                   "hours_per_week": pace, "weeks_off_per_year": off, "start_date": start.isoformat()},
        "result": {"hours_remaining": round(total - done, 2), "calendar_weeks": round(weeks, 1),
                   "finish_date": end.isoformat()},
        "pace_variations": variations,
        "limits": ["Assumes the same number of hours every working week.",
                   "The estimate of total hours is yours; if it is wrong, the date is wrong in proportion.",
                   "This is a date calculation, not a prediction that the work will be done."],
        "probability": None, "uses_astrological_input": False,
    }


# ---- saved runs -----------------------------------------------------------

def save(conn: sqlite3.Connection, owner_id: str, result: dict, persona_id: str | None, label: str | None) -> dict:
    if persona_id:
        persona.latest_version(conn, owner_id, persona_id)  # ownership check
    rid = db.new_id()
    text = json.dumps(result, sort_keys=True)
    conn.execute("INSERT INTO simulation_runs(id,owner_id,persona_id,kind,label,inputs,result,result_sha256,created_at) "
                 "VALUES(?,?,?,?,?,?,?,?,?)",
                 (rid, owner_id, persona_id, result["kind"], (label or "").strip()[:200] or None,
                  json.dumps(result["inputs"], sort_keys=True), text, hashlib.sha256(text.encode()).hexdigest(), db.now()))
    db.audit(conn, owner_id, "simulation.save", "simulation_run", rid, {"kind": result["kind"]})
    return {"simulation_run_id": rid}


def list_runs(conn: sqlite3.Connection, owner_id: str) -> list[dict]:
    return db.rows(conn, """SELECT s.id, s.kind, s.label, s.persona_id, p.alias AS persona_alias, s.created_at
                            FROM simulation_runs s LEFT JOIN personas p ON p.id=s.persona_id
                            WHERE s.owner_id=? ORDER BY s.created_at DESC""", (owner_id,))


def get(conn: sqlite3.Connection, owner_id: str, run_id: str) -> dict:
    r = db.one(conn, "SELECT * FROM simulation_runs WHERE id=? AND owner_id=?", (run_id, owner_id))
    if not r:
        raise not_found("Simulation run")
    return {"id": r["id"], "kind": r["kind"], "label": r["label"], "persona_id": r["persona_id"],
            "created_at": r["created_at"], "result": json.loads(r["result"])}


def delete(conn: sqlite3.Connection, owner_id: str, run_id: str) -> dict:
    get(conn, owner_id, run_id)
    conn.execute("DELETE FROM simulation_runs WHERE id=?", (run_id,))
    db.audit(conn, owner_id, "simulation.delete", "simulation_run", run_id)
    return {"deleted": run_id}


# ---- ranges instead of single rates -----------------------------------------------------------

RANGE_FIELDS = ("annual_return_pct", "annual_inflation_pct")
MAX_RANGE_WORK = 3_000_000          # runs x months
RANGE_LIMITS = [
    "The low and high values are yours. Nothing here estimates how wide the range should be.",
    "Each year's rate is drawn independently from a triangular distribution (low, your single value as the "
    "most likely, high). Real years are not independent and real returns are not triangular.",
    "Return and inflation are drawn independently of each other.",
    "The spread shown is the spread of this arithmetic under your ranges. It is not a forecast and not a "
    "probability of what will happen.",
] + LIMITS[2:]


def _percentile(sorted_values: list[float], q: float) -> float:
    pos = (len(sorted_values) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def savings_range(inputs: dict, ranges: dict, runs: int = 2000, seed: int = 1) -> dict:
    """The savings calculator repeated with yearly rates drawn from ranges the owner states."""
    import random
    p = _clean_savings(inputs)
    unknown = set(ranges) - set(RANGE_FIELDS)
    if unknown:
        raise invalid(f"ranges may only be given for {list(RANGE_FIELDS)}", sorted(unknown)[0])
    if not ranges:
        raise invalid("Give a range for at least one of " + ", ".join(RANGE_FIELDS), "ranges")
    spec = {}
    for name in RANGE_FIELDS:
        lo_bound, hi_bound, _ = SAVINGS_FIELDS[name]
        r = ranges.get(name) or {"low": p[name], "high": p[name]}
        if set(r) != {"low", "high"}:
            raise invalid(f"{name} range needs exactly 'low' and 'high'", name)
        for key in ("low", "high"):
            v = r[key]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or math.isnan(v) or math.isinf(v):
                raise invalid(f"{name}.{key} must be a number", name)
            if not lo_bound <= v <= hi_bound:
                raise invalid(f"{name}.{key} must be between {lo_bound:g} and {hi_bound:g}", name)
        if not r["low"] <= p[name] <= r["high"]:
            raise invalid(f"{name}: your single value {p[name]:g} must lie between low and high", name)
        spec[name] = {"low": float(r["low"]), "most_likely": p[name], "high": float(r["high"])}
    months = p["horizon_months"]
    if runs * months > MAX_RANGE_WORK:
        raise invalid(f"runs x months must not exceed {MAX_RANGE_WORK}; lower the number of runs", "runs")

    rng = random.Random(seed)

    def draw(name: str) -> float:
        s = spec[name]
        return s["most_likely"] if s["low"] == s["high"] else rng.triangular(s["low"], s["high"], s["most_likely"])

    fee, tax, step, goal = p["annual_fee_pct"] / 100, p["tax_on_gains_pct"] / 100, 1 + p["contribution_step_up_pct"] / 100, p["goal_amount_today"]
    finals = []
    for _ in range(runs):
        balance = paid_in = p["starting_amount"]
        monthly, deflator, net_m, infl_m = p["monthly_contribution"], 1.0, 1.0, 1.0
        for m in range(1, months + 1):
            if (m - 1) % 12 == 0:
                if m > 1:
                    monthly *= step
                net_m = ((1 + draw("annual_return_pct") / 100) * (1 - fee)) ** (1 / 12)
                infl_m = (1 + draw("annual_inflation_pct") / 100) ** (1 / 12)
            balance = balance * net_m + monthly
            paid_in += monthly
            deflator *= infl_m
        after = balance - max(balance - paid_in, 0.0) * tax
        finals.append(after / deflator)
    finals.sort()
    base = savings(inputs)
    return {
        "category": base["category"], "kind": "savings-range", "inputs": base["inputs"],
        "ranges": spec, "runs": runs, "seed": seed,
        "method": "Each run repeats the monthly arithmetic of the savings calculator; at the start of every year a "
                  "return and an inflation rate are drawn from a triangular distribution over your range. The same "
                  "seed gives the same result.",
        "single_value_result_in_todays_money": base["result"]["final_after_tax_in_todays_money"],
        "final_after_tax_in_todays_money": {
            "p5": round(_percentile(finals, 0.05), 2), "p25": round(_percentile(finals, 0.25), 2),
            "p50": round(_percentile(finals, 0.50), 2), "p75": round(_percentile(finals, 0.75), 2),
            "p95": round(_percentile(finals, 0.95), 2), "lowest": round(finals[0], 2), "highest": round(finals[-1], 2)},
        "goal_in_todays_money": goal or None,
        "share_of_runs_reaching_goal": None if not goal else round(sum(v >= goal for v in finals) / runs, 4),
        "share_note": "The share of these runs that reach the goal, given your ranges and the stated drawing rule. "
                      "It is not the chance that you will reach the goal.",
        "limits": RANGE_LIMITS,
        "probability": None,
        "probability_note": "No likelihood of any real outcome is given: the ranges are assumptions, not data.",
        "uses_astrological_input": False,
    }
