"""Scoring of resolved forecasts.

    Brier score  = mean((p - o)^2)                         0 is perfect; 0.25 = always saying 50%
    Log loss     = mean(-ln(p)) if it happened, -ln(1-p) if not, with p clipped to [0.01, 0.99]
    Skill score  = 1 - Brier / Brier(baseline)             > 0 means better than the baseline
    Calibration  = for forecasts grouped by stated probability, how often the event happened
    ECE          = size-weighted mean |stated - observed| over the calibration groups

These numbers describe manually entered estimates against recorded outcomes.
They are not an accuracy benchmark of astrology or of any model. Every
forecast chain is counted - unresolved, void and unscored ones included - so
favourable cases cannot be selected silently.
"""
from __future__ import annotations

import math
import random
import sqlite3

from . import forecasting

LOG_LOSS_CLIP = 0.01
CALIBRATION_BINS = 5
MIN_FOR_INTERVAL = 10
BOOTSTRAP_RESAMPLES, BOOTSTRAP_SEED = 2000, 20261208
VOID = ("invalid", "unverifiable", "cancelled")


def brier(pairs: list[tuple[float, int]]) -> float | None:
    """Mean squared error of probabilities against 0/1 outcomes; None when there are no pairs."""
    return sum((p - o) ** 2 for p, o in pairs) / len(pairs) if pairs else None


def log_loss(pairs: list[tuple[float, int]], clip: float = LOG_LOSS_CLIP) -> float | None:
    if not pairs:
        return None
    total = 0.0
    for p, o in pairs:
        p = min(max(p, clip), 1.0 - clip)
        total += -math.log(p if o else 1.0 - p)
    return total / len(pairs)


def skill_score(score: float | None, baseline_score: float | None) -> float | None:
    """1 - score/baseline. Undefined (None) when the baseline score is zero or missing."""
    if score is None or not baseline_score:
        return None
    return 1.0 - score / baseline_score


def calibration(pairs: list[tuple[float, int]], bins: int = CALIBRATION_BINS) -> list[dict]:
    out = []
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        members = [(p, o) for p, o in pairs if lo <= p < hi or (b == bins - 1 and p == 1.0)]
        out.append({"range": f"{lo:.1f}-{hi:.1f}", "n": len(members),
                    "mean_forecast": sum(p for p, _ in members) / len(members) if members else None,
                    "observed_rate": sum(o for _, o in members) / len(members) if members else None})
    return out


def expected_calibration_error(table: list[dict]) -> float | None:
    n = sum(row["n"] for row in table)
    if not n:
        return None
    return sum(row["n"] * abs(row["mean_forecast"] - row["observed_rate"]) for row in table if row["n"]) / n


def brier_interval(pairs: list[tuple[float, int]]) -> dict:
    """95% bootstrap interval for the Brier score; withheld below MIN_FOR_INTERVAL forecasts."""
    if len(pairs) < MIN_FOR_INTERVAL:
        return {"available": False,
                "reason": f"needs at least {MIN_FOR_INTERVAL} scored forecasts; there are {len(pairs)}"}
    rng = random.Random(BOOTSTRAP_SEED)
    scores = sorted(brier([pairs[rng.randrange(len(pairs))] for _ in pairs]) for _ in range(BOOTSTRAP_RESAMPLES))
    return {"available": True, "low": scores[int(0.025 * BOOTSTRAP_RESAMPLES)],
            "high": scores[int(0.975 * BOOTSTRAP_RESAMPLES) - 1],
            "method": f"percentile bootstrap, {BOOTSTRAP_RESAMPLES} resamples, fixed seed",
            "caveat": "treats forecasts as independent; several forecasts about one person are not"}


def metrics(conn: sqlite3.Connection, owner_id: str) -> dict:
    all_f = forecasting.list_all(conn, owner_id)
    by_id = {f["id"]: f for f in all_f}
    latest = [f for f in all_f if f["status"] != "superseded"]  # one per forecast chain
    resolved = [f for f in latest if f["occurred"] is not None and f["status"] not in VOID]
    scored = [f for f in resolved if f["probability"] is not None]
    paired = [f for f in scored if f["baseline"] is not None]

    def root(f: dict) -> dict:
        while f["prior_forecast_id"]:
            f = by_id[f["prior_forecast_id"]]
        return f

    def pairs(rows: list[dict], key: str = "probability") -> list[tuple[float, int]]:
        return [(f[key], f["occurred"]) for f in rows]

    original = [(root(f)["probability"], f["occurred"]) for f in resolved
                if root(f)["probability"] is not None]
    statuses = ("active", "unresolved", "occurred", "did-not-occur") + VOID
    counts = {s: sum(f["status"] == s for f in latest) for s in statuses}
    verification = {v: sum(f["verification"] == v for f in resolved)
                    for v in ("user-reported", "confirmed-by-review", "disputed")}
    confirmed = [f for f in scored if f["verification"] == "confirmed-by-review"]
    undisputed = [f for f in scored if f["verification"] != "disputed"]
    table = calibration(pairs(scored))
    paired_brier, baseline_brier = brier(pairs(paired)), brier(pairs(paired, "baseline"))
    chains = len(latest)
    closed = sum(counts[s] for s in ("occurred", "did-not-occur") + VOID)
    return {
        "forecast_chains": chains,
        "status_counts": counts,
        "by_category": {c: sum(f["category"] == c for f in latest) for c in forecasting.CATEGORIES},
        "revisions_superseded": len(all_f) - chains,
        "resolved_without_probability": len(resolved) - len(scored),
        "resolved_scored": len(scored),
        "brier_latest_revision": brier(pairs(scored)),
        "brier_original_registration": brier(original),
        "original_scored": len(original),
        "brier_interval_95": brier_interval(pairs(scored)),
        "log_loss": {"value": log_loss(pairs(scored)), "clip": LOG_LOSS_CLIP},
        "calibration": table,
        "expected_calibration_error": expected_calibration_error(table),
        "paired_n": len(paired),
        "paired_brier": paired_brier,
        "paired_baseline_brier": baseline_brier,
        "brier_skill_score_vs_baseline": skill_score(paired_brier, baseline_brier),
        "verification_counts": verification,
        "brier_confirmed_by_review_only": brier(pairs(confirmed)),
        "brier_excluding_disputed": brier(pairs(undisputed)),
        "rates": {
            "void_share_of_closed": (sum(counts[s] for s in VOID) / closed) if closed else None,
            "past_deadline_without_outcome": (counts["unresolved"] / chains) if chains else None,
            "resolved_without_probability": ((len(resolved) - len(scored)) / len(resolved)) if resolved else None,
        },
        "outcome_verification": "user-reported only" if not (verification["confirmed-by-review"]
                                                             or verification["disputed"])
                                else f"{verification['confirmed-by-review']} confirmed by review, "
                                     f"{verification['disputed']} disputed, "
                                     f"{verification['user-reported']} user-reported only",
        "note": "Manual estimates scored against recorded outcomes. Not an independent accuracy "
                "benchmark; small samples give unstable scores. A review records that someone says "
                "they checked the evidence; the system cannot verify who they are.",
    }
