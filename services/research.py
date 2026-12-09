"""Research lab (foundation): preregistered experiments that compare forecasting arms fairly.

An experiment is written down BEFORE the data exists: the question, the hypothesis, the arms
and what information each arm may use, the baseline arm, the metric, the minimum number of
paired cases, and the analysis plan. Registering freezes that protocol (with a hash); it can
never be edited afterwards, only abandoned.

Forecasts are then enrolled into arms. In a prospective experiment a forecast can be enrolled
only if it was registered after the experiment and has no outcome yet. Each arm may hold one
forecast per case (the same future event), so arms are compared on the same cases.

The analysis is computed, not typed in: per-arm scores and, for each arm against the baseline,
the mean paired difference in Brier score with a bootstrap interval. The system gives a verdict
only when the preregistered minimum number of paired cases is reached; otherwise the verdict is
"insufficient data". An experiment cannot be concluded as "supported" unless the analysis
shows the test arm scoring better than the baseline.

Concluded experiments, including those that found nothing or found the opposite, stay listed.
A single experiment, whatever it shows, is not proof.
"""
from __future__ import annotations

import hashlib
import json
import random
import sqlite3

from core import db
from core.errors import conflict, invalid, not_found

from . import evaluation

ARM_CATALOGUE = {
    "A": "Population base rate",
    "B": "Vedic birth-chart only",
    "C": "Other traditional method only",
    "D": "Modern personal-data / statistical model",
    "E": "Single AI model",
    "F": "Multi-model ensemble",
    "G": "Combined hybrid",
    "H": "Consenting human astrologer",
}
DESIGNS = {
    "prospective": "Forecasts are registered after the experiment and before their outcomes exist",
    "backtest": "Forecasts made earlier are analysed afterwards; weaker evidence than prospective",
}
METRIC = "brier"
BOOTSTRAP_RESAMPLES, SEED, MIN_PAIRS_FOR_INTERVAL = 4000, 20261208, 10
FINDINGS = ("supported", "not-supported", "inconclusive")


def vocabulary() -> dict:
    return {"arms": ARM_CATALOGUE, "designs": DESIGNS, "metric": "Brier score (lower is better)",
            "findings": FINDINGS, "status": ["draft", "registered", "concluded", "abandoned"],
            "note": "Register the protocol before any enrolled forecast has an outcome. A registered "
                    "protocol cannot be edited."}


# ---- protocol -------------------------------------------------------------

def _clean_protocol(p: dict) -> dict:
    def text(name: str, limit: int, required: bool = True) -> str:
        v = p.get(name, "")
        if not isinstance(v, str) or (required and not v.strip()):
            raise invalid(f"{name} is required", name)
        return v.strip()[:limit]
    arms = p.get("arms")
    if not isinstance(arms, list) or not 2 <= len(arms) <= 8:
        raise invalid("An experiment needs between two and eight arms", "arms")
    clean_arms, seen = [], set()
    for a in arms:
        if not isinstance(a, dict) or a.get("code") not in ARM_CATALOGUE:
            raise invalid(f"each arm needs a code from {tuple(ARM_CATALOGUE)}", "arms")
        if a["code"] in seen:
            raise invalid("an arm code can appear only once", "arms")
        seen.add(a["code"])
        access = a.get("information_access", "")
        if not isinstance(access, str) or not access.strip():
            raise invalid("each arm must state what information it is allowed to use, so arms can be "
                          "compared fairly", "arms", "information_access_required")
        clean_arms.append({"code": a["code"], "name": ARM_CATALOGUE[a["code"]],
                           "information_access": access.strip()[:500]})
    baseline, test = p.get("baseline_arm"), p.get("test_arm")
    if baseline not in seen or test not in seen or baseline == test:
        raise invalid("baseline_arm and test_arm must be two different arms of this experiment", "baseline_arm")
    design = p.get("design", "prospective")
    if design not in DESIGNS:
        raise invalid(f"design must be one of {tuple(DESIGNS)}", "design")
    n = p.get("min_paired_cases")
    if isinstance(n, bool) or not isinstance(n, int) or not 10 <= n <= 100_000:
        raise invalid("min_paired_cases must be a whole number of at least 10", "min_paired_cases")
    k = p.get("hypotheses_tested", len(arms) - 1)
    if isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= 100:
        raise invalid("hypotheses_tested must be between 1 and 100", "hypotheses_tested")
    return {"title": text("title", 300), "question": text("question", 2000), "hypothesis": text("hypothesis", 2000),
            "design": design, "arms": clean_arms, "baseline_arm": baseline, "test_arm": test, "metric": METRIC,
            "min_paired_cases": n, "hypotheses_tested": k,
            "interval_level": round(1 - 0.05 / k, 6),
            "exclusion_criteria": text("exclusion_criteria", 2000, required=False),
            "analysis_plan": text("analysis_plan", 4000)}


def _owned(conn: sqlite3.Connection, owner_id: str, experiment_id: str) -> dict:
    e = db.one(conn, "SELECT * FROM experiments WHERE id=? AND owner_id=?", (experiment_id, owner_id))
    if not e:
        raise not_found("Experiment")
    e["protocol"] = json.loads(e["protocol"])
    e["conclusion"] = json.loads(e["conclusion"]) if e["conclusion"] else None
    e.pop("owner_id")
    return e


def create(conn: sqlite3.Connection, owner_id: str, protocol: dict) -> dict:
    clean = _clean_protocol(protocol)
    eid = db.new_id()
    conn.execute("INSERT INTO experiments(id,owner_id,title,protocol,status,created_at) VALUES(?,?,?,?,?,?)",
                 (eid, owner_id, clean["title"], json.dumps(clean, sort_keys=True), "draft", db.now()))
    db.audit(conn, owner_id, "experiment.create", "experiment", eid)
    return get(conn, owner_id, eid)


def update_draft(conn: sqlite3.Connection, owner_id: str, experiment_id: str, protocol: dict) -> dict:
    e = _owned(conn, owner_id, experiment_id)
    if e["status"] != "draft":
        raise conflict("A registered protocol cannot be edited. Abandon it and register a new one if the "
                       "plan must change.", "protocol_locked")
    clean = _clean_protocol(protocol)
    conn.execute("UPDATE experiments SET title=?, protocol=? WHERE id=?",
                 (clean["title"], json.dumps(clean, sort_keys=True), experiment_id))
    return get(conn, owner_id, experiment_id)


def register(conn: sqlite3.Connection, owner_id: str, experiment_id: str) -> dict:
    e = _owned(conn, owner_id, experiment_id)
    if e["status"] != "draft":
        raise conflict(f"This experiment is already {e['status']}", "not_draft")
    text = json.dumps(e["protocol"], sort_keys=True)
    conn.execute("UPDATE experiments SET status='registered', registered_at=?, protocol_sha256=? WHERE id=?",
                 (db.now(), hashlib.sha256(text.encode()).hexdigest(), experiment_id))
    db.audit(conn, owner_id, "experiment.register", "experiment", experiment_id)
    return get(conn, owner_id, experiment_id)


def abandon(conn: sqlite3.Connection, owner_id: str, experiment_id: str, reason: str) -> dict:
    e = _owned(conn, owner_id, experiment_id)
    if e["status"] != "registered":
        raise conflict("Only a registered, unconcluded experiment can be abandoned", "not_registered")
    if not reason.strip():
        raise invalid("A reason is required", "reason")
    conclusion = {"finding": None, "summary": reason.strip()[:2000], "analysis": analysis(conn, owner_id, experiment_id)}
    conn.execute("UPDATE experiments SET status='abandoned', concluded_at=?, conclusion=? WHERE id=?",
                 (db.now(), json.dumps(conclusion), experiment_id))
    db.audit(conn, owner_id, "experiment.abandon", "experiment", experiment_id)
    return get(conn, owner_id, experiment_id)


def delete_draft(conn: sqlite3.Connection, owner_id: str, experiment_id: str) -> dict:
    e = _owned(conn, owner_id, experiment_id)
    if e["status"] != "draft":
        raise conflict("Only a draft can be deleted. Registered experiments stay on record, whatever "
                       "they found.", "not_draft")
    conn.execute("DELETE FROM experiments WHERE id=?", (experiment_id,))
    return {"deleted": experiment_id}


# ---- enrolment ------------------------------------------------------------

def enrol(conn: sqlite3.Connection, owner_id: str, experiment_id: str, forecast_id: str, arm: str,
          case_key: str) -> dict:
    e = _owned(conn, owner_id, experiment_id)
    if e["status"] != "registered":
        raise conflict("Forecasts can be enrolled only while the experiment is registered and open",
                       "not_registered")
    if arm not in {a["code"] for a in e["protocol"]["arms"]}:
        raise invalid("That arm is not part of this experiment", "arm")
    case_key = " ".join(case_key.split()).lower()[:200]
    if not case_key:
        raise invalid("case_key is required: a name for the event this forecast is about, shared by the "
                      "forecasts of every arm for that event", "case_key")
    f = db.one(conn, "SELECT id, created_at, probability FROM forecasts WHERE id=? AND owner_id=?",
               (forecast_id, owner_id))
    if not f:
        raise not_found("Forecast")
    if f["probability"] is None:
        raise invalid("Only forecasts that state a probability can be scored in an experiment", "forecast_id",
                      "no_probability")
    resolved = _final_state(conn, forecast_id)["closed"]
    if resolved:
        raise conflict("This forecast (or its latest revision) already has an outcome or was closed; "
                       "enrolling it now would let the result influence the selection", "outcome_known")
    if e["protocol"]["design"] == "prospective" and f["created_at"] < e["registered_at"]:
        raise conflict("This is a prospective experiment: only forecasts registered after it can be enrolled",
                       "registered_before_experiment")
    try:
        conn.execute("INSERT INTO experiment_forecasts(experiment_id,forecast_id,arm,case_key,enrolled_at) "
                     "VALUES(?,?,?,?,?)", (experiment_id, forecast_id, arm, case_key, db.now()))
    except sqlite3.IntegrityError as exc:
        raise conflict("This forecast is already enrolled here, or this arm already has a forecast for "
                       "this case", "already_enrolled") from exc
    db.audit(conn, owner_id, "experiment.enrol", "experiment", experiment_id, {"arm": arm})
    return {"experiment_id": experiment_id, "forecast_id": forecast_id, "arm": arm, "case_key": case_key}


def _final_state(conn: sqlite3.Connection, forecast_id: str) -> dict:
    """Outcome of the chain this forecast belongs to, following later revisions."""
    current = forecast_id
    for _ in range(1000):
        nxt = conn.execute("SELECT id FROM forecasts WHERE prior_forecast_id=?", (current,)).fetchone()
        if not nxt:
            break
        current = nxt[0]
    o = conn.execute("SELECT occurred FROM outcomes WHERE forecast_id=?", (current,)).fetchone()
    v = conn.execute("SELECT state FROM forecast_voids WHERE forecast_id=?", (current,)).fetchone()
    return {"occurred": o[0] if o else None, "void": v[0] if v else None, "closed": bool(o or v)}


# ---- analysis -------------------------------------------------------------

def _interval(diffs: list[float], level: float) -> dict:
    if len(diffs) < MIN_PAIRS_FOR_INTERVAL:
        return {"available": False, "reason": f"needs at least {MIN_PAIRS_FOR_INTERVAL} paired cases; there are {len(diffs)}"}
    rng = random.Random(SEED)
    means = sorted(sum(diffs[rng.randrange(len(diffs))] for _ in diffs) / len(diffs) for _ in range(BOOTSTRAP_RESAMPLES))
    tail = (1 - level) / 2
    return {"available": True, "level": level, "low": means[int(tail * BOOTSTRAP_RESAMPLES)],
            "high": means[min(int((1 - tail) * BOOTSTRAP_RESAMPLES), BOOTSTRAP_RESAMPLES - 1)],
            "method": f"percentile bootstrap of the mean paired difference, {BOOTSTRAP_RESAMPLES} resamples, fixed seed"}


def analysis(conn: sqlite3.Connection, owner_id: str, experiment_id: str) -> dict:
    e = _owned(conn, owner_id, experiment_id)
    proto = e["protocol"]
    rows = db.rows(conn, """SELECT x.forecast_id, x.arm, x.case_key, f.probability FROM experiment_forecasts x
                            JOIN forecasts f ON f.id=x.forecast_id WHERE x.experiment_id=? ORDER BY x.enrolled_at""",
                   (experiment_id,))
    by_arm: dict[str, dict[str, dict]] = {a["code"]: {} for a in proto["arms"]}
    for r in rows:
        state = _final_state(conn, r["forecast_id"])
        by_arm[r["arm"]][r["case_key"]] = {"p": r["probability"], **state}
    arms = {}
    for code, cases in by_arm.items():
        scored = [(c["p"], c["occurred"]) for c in cases.values() if c["occurred"] is not None and not c["void"]]
        arms[code] = {"name": ARM_CATALOGUE[code], "enrolled": len(cases), "resolved": len(scored),
                      "closed_without_outcome": sum(bool(c["void"]) for c in cases.values()),
                      "awaiting_outcome": sum(not c["closed"] for c in cases.values()),
                      "brier": evaluation.brier(scored), "log_loss": evaluation.log_loss(scored)}
    base = by_arm[proto["baseline_arm"]]
    comparisons = {}
    for code, cases in by_arm.items():
        if code == proto["baseline_arm"]:
            continue
        diffs = []
        for key, c in cases.items():
            b = base.get(key)
            if b and c["occurred"] is not None and b["occurred"] is not None and not c["void"] and not b["void"]:
                diffs.append((c["p"] - c["occurred"]) ** 2 - (b["p"] - b["occurred"]) ** 2)
        n, need = len(diffs), proto["min_paired_cases"]
        interval = _interval(diffs, proto["interval_level"])
        if n < need:
            verdict = f"insufficient data: {n} of the {need} paired cases the protocol requires"
        elif not interval["available"]:
            verdict = "insufficient data for an interval"
        elif interval["high"] < 0:
            verdict = "scored better than the baseline"
        elif interval["low"] > 0:
            verdict = "scored worse than the baseline"
        else:
            verdict = "no detectable difference from the baseline"
        comparisons[code] = {"against": proto["baseline_arm"], "paired_cases": n,
                             "mean_brier_difference": sum(diffs) / n if n else None,
                             "arm_better_on": sum(d < 0 for d in diffs), "baseline_better_on": sum(d > 0 for d in diffs),
                             "ties": sum(d == 0 for d in diffs), "interval": interval, "verdict": verdict}
    return {"experiment_id": experiment_id, "computed_at": db.now(), "metric": METRIC, "arms": arms,
            "comparisons": comparisons, "test_arm": proto["test_arm"], "baseline_arm": proto["baseline_arm"],
            "difference_sign": "negative difference = the arm's Brier score is lower (better) than the baseline's",
            "cautions": [
                "The enrolled probability is scored, even if the forecast was revised later.",
                "Cases are treated as independent; several cases about one person are not.",
                "Outcomes are as recorded in the registry; most are user-reported.",
                "One experiment is not proof. A result needs replication on new cases."]
                + (["Backtest design: forecasts were made before the experiment was registered."]
                   if proto["design"] == "backtest" else [])}


def conclude(conn: sqlite3.Connection, owner_id: str, experiment_id: str, finding: str, summary: str) -> dict:
    e = _owned(conn, owner_id, experiment_id)
    if e["status"] != "registered":
        raise conflict("Only a registered, open experiment can be concluded", "not_registered")
    if finding not in FINDINGS:
        raise invalid(f"finding must be one of {FINDINGS}", "finding")
    if not summary.strip():
        raise invalid("A summary of what was found is required", "summary")
    result = analysis(conn, owner_id, experiment_id)
    verdict = result["comparisons"][e["protocol"]["test_arm"]]["verdict"]
    if finding == "supported" and verdict != "scored better than the baseline":
        raise conflict(f"The analysis does not support the hypothesis (test arm: {verdict}). It can be "
                       "concluded as not-supported or inconclusive.", "not_supported_by_analysis")
    if finding == "not-supported" and verdict.startswith("insufficient"):
        raise conflict("There are too few paired cases to say the hypothesis failed; conclude as "
                       "inconclusive, or keep the experiment open.", "insufficient_data")
    conclusion = {"finding": finding, "summary": summary.strip()[:4000], "analysis": result}
    conn.execute("UPDATE experiments SET status='concluded', concluded_at=?, conclusion=? WHERE id=?",
                 (db.now(), json.dumps(conclusion), experiment_id))
    db.audit(conn, owner_id, "experiment.conclude", "experiment", experiment_id, {"finding": finding})
    return get(conn, owner_id, experiment_id)


# ---- reading --------------------------------------------------------------

def get(conn: sqlite3.Connection, owner_id: str, experiment_id: str) -> dict:
    e = _owned(conn, owner_id, experiment_id)
    e["enrolled"] = db.rows(conn, "SELECT forecast_id, arm, case_key, enrolled_at FROM experiment_forecasts "
                                  "WHERE experiment_id=? ORDER BY enrolled_at", (experiment_id,))
    if e["protocol_sha256"]:
        now = hashlib.sha256(json.dumps(e["protocol"], sort_keys=True).encode()).hexdigest()
        e["protocol_unchanged_since_registration"] = now == e["protocol_sha256"]
    return e


def list_experiments(conn: sqlite3.Connection, owner_id: str) -> list[dict]:
    out = []
    for r in conn.execute("SELECT id FROM experiments WHERE owner_id=? ORDER BY created_at DESC", (owner_id,)):
        e = _owned(conn, owner_id, r[0])
        out.append({"id": e["id"], "title": e["title"], "status": e["status"], "design": e["protocol"]["design"],
                    "registered_at": e["registered_at"], "concluded_at": e["concluded_at"],
                    "finding": e["conclusion"]["finding"] if e["conclusion"] else None,
                    "enrolled": conn.execute("SELECT COUNT(*) FROM experiment_forecasts WHERE experiment_id=?",
                                             (e["id"],)).fetchone()[0]})
    return out


def findings_register(conn: sqlite3.Connection, owner_id: str) -> dict:
    """Every finished experiment, with those that found nothing listed as prominently as the rest."""
    done = [e for e in list_experiments(conn, owner_id) if e["status"] in ("concluded", "abandoned")]
    counts = {f: sum(e["finding"] == f for e in done) for f in FINDINGS}
    counts["abandoned"] = sum(e["status"] == "abandoned" for e in done)
    return {"counts": counts, "experiments": done,
            "note": "All finished experiments are listed, including those that did not support their "
                    "hypothesis and those that were abandoned. Counting only the supported ones would "
                    "misstate what was found."}
