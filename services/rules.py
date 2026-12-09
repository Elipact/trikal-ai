"""Rule catalogue: storage, review, and evaluation of rules against calculated charts.

Lifecycle of a rule version: candidate -> reviewed | rejected; a newer reviewed
version supersedes the older one. Version content is immutable.

A version can be reviewed only if it has real content and a real citation:
a condition with at least one predicate, an interpretation text, an owned
source and a locator, and no reference to a missing rule or to itself through
other rules. Until then it is a candidate and is not evaluated unless the
caller explicitly asks to test candidates.

This catalogue ships EMPTY. No classical rule is built in, because none has
been entered from a cited source. `empirical_status` is always "untested":
no rule here has been checked against outcomes.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone

from astrology_engine import rule_engine as engine
from astrology_engine.constants import NAKSHATRAS, RASHIS, VIMSHOTTARI
from astrology_engine.kundali import build_kundali
from astrology_engine.vargas import varga_sign
from astronomy_engine import ephemeris, time_conversion
from core import db
from core.errors import conflict, invalid, not_found

from . import charts

KINDS = ("yoga", "dosha", "strength", "general")
KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")
MAX_SAMPLES = 2000


def vocabulary() -> dict:
    return {"operators": {"all": "every argument true", "any": "at least one argument true",
                          "not": "exactly one argument, negated"},
            "values": ["true", "false", "unknown"],
            "predicates": engine.PREDICATES, "grahas": engine.GRAHAS, "signs": RASHIS,
            "nakshatras": NAKSHATRAS, "charts": engine.CHARTS, "dignities": engine.DIGNITIES,
            "rule_kinds": KINDS, "limits": {"max_depth": engine.MAX_DEPTH, "max_nodes": engine.MAX_NODES},
            "outcomes": {"present": "conditions hold and no exception applies",
                         "cancelled": "conditions hold but a listed exception applies",
                         "absent": "conditions do not hold",
                         "indeterminate": "the chart cannot decide"},
            "note": "Rules are data in this vocabulary only; nothing in a rule is executed as code."}


# ---- validation and storage ----------------------------------------------

def _validate_content(condition, exceptions) -> None:
    try:
        engine.validate(condition)
        if not isinstance(exceptions, list) or len(exceptions) > 20:
            raise engine.RuleError("must be a list of at most 20 exceptions", "exceptions")
        for i, ex in enumerate(exceptions):
            if not isinstance(ex, dict) or set(ex) != {"label", "condition"} or \
                    not isinstance(ex["label"], str) or not ex["label"].strip():
                raise engine.RuleError("each exception needs a 'label' and a 'condition'", f"exceptions[{i}]")
            engine.validate(ex["condition"], f"exceptions[{i}].condition")
    except engine.RuleError as exc:
        raise invalid(str(exc), exc.path.split(".")[0].split("[")[0], "invalid_rule") from exc


def _rule(conn: sqlite3.Connection, owner_id: str, key: str) -> dict:
    r = db.one(conn, "SELECT * FROM rules WHERE owner_id=? AND rule_key=?", (owner_id, key))
    if not r:
        raise not_found("Rule")
    return r


def _versions(conn: sqlite3.Connection, rule_id: str) -> list[dict]:
    rows = db.rows(conn, """
        SELECT v.*, s.title AS source_title,
               (SELECT MAX(version_no) FROM source_versions WHERE source_id=v.source_id) AS source_latest,
               (SELECT version_no FROM source_versions WHERE id=v.source_version_id) AS source_version_no
        FROM rule_versions v LEFT JOIN sources s ON s.id=v.source_id
        WHERE v.rule_id=? ORDER BY v.version_no DESC""", (rule_id,))
    for v in rows:
        v["condition"] = json.loads(v.pop("condition_ast"))
        v["exceptions"] = json.loads(v["exceptions"])
        v["source_stale"] = bool(v["source_id"]) and v["source_version_no"] != v.pop("source_latest")
        v.pop("id"), v.pop("rule_id")
    return rows


def _public(conn: sqlite3.Connection, r: dict) -> dict:
    versions = _versions(conn, r["id"])
    active = next((v for v in versions if v["status"] == "reviewed"), None)
    return {"rule_key": r["rule_key"], "title": r["title"], "school": r["school"], "kind": r["kind"],
            "created_at": r["created_at"], "active_version": active["version_no"] if active else None,
            "versions": versions}


def _source_version(conn: sqlite3.Connection, owner_id: str, source_id: str | None) -> str | None:
    if not source_id:
        return None
    row = db.one(conn, """SELECT v.id FROM source_versions v JOIN sources s ON s.id=v.source_id
                          WHERE s.id=? AND s.owner_id=? ORDER BY v.version_no DESC LIMIT 1""",
                 (source_id, owner_id))
    if not row:
        raise not_found("Source")
    return row["id"]


def _add_version(conn: sqlite3.Connection, owner_id: str, rule: dict, *, condition, exceptions,
                 interpretation, source_id, locator) -> int:
    _validate_content(condition, exceptions)
    n = conn.execute("SELECT COALESCE(MAX(version_no),0)+1 FROM rule_versions WHERE rule_id=?",
                     (rule["id"],)).fetchone()[0]
    conn.execute(
        "INSERT INTO rule_versions(id,rule_id,version_no,condition_ast,exceptions,interpretation,source_id,"
        "source_version_id,locator,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (db.new_id(), rule["id"], n, json.dumps(condition, sort_keys=True), json.dumps(exceptions, sort_keys=True),
         (interpretation or "").strip() or None, source_id, _source_version(conn, owner_id, source_id),
         (locator or "").strip() or None, db.now()))
    return n


def create(conn: sqlite3.Connection, owner_id: str, *, rule_key: str, title: str, school: str, kind: str,
           condition, exceptions=None, interpretation=None, source_id=None, locator=None) -> dict:
    if not KEY_PATTERN.match(rule_key):
        raise invalid("rule_key must be lower-case letters, digits and hyphens (e.g. 'example-rule')", "rule_key")
    if kind not in KINDS:
        raise invalid(f"kind must be one of {KINDS}", "kind")
    if not school.strip():
        raise invalid("school is required (e.g. 'parashari'); rules of different schools are never merged", "school")
    if db.one(conn, "SELECT 1 AS x FROM rules WHERE owner_id=? AND rule_key=?", (owner_id, rule_key)):
        raise conflict("A rule with this key already exists; add a new version to it instead", "rule_exists")
    rid = db.new_id()
    conn.execute("INSERT INTO rules(id,owner_id,rule_key,title,school,kind,created_at) VALUES(?,?,?,?,?,?,?)",
                 (rid, owner_id, rule_key, title.strip(), school.strip().lower(), kind, db.now()))
    rule = _rule(conn, owner_id, rule_key)
    _add_version(conn, owner_id, rule, condition=condition, exceptions=exceptions or [],
                 interpretation=interpretation, source_id=source_id, locator=locator)
    db.audit(conn, owner_id, "rule.create", "rule", rid)
    return _public(conn, rule)


def add_version(conn: sqlite3.Connection, owner_id: str, key: str, *, condition, exceptions=None,
                interpretation=None, source_id=None, locator=None) -> dict:
    rule = _rule(conn, owner_id, key)
    n = _add_version(conn, owner_id, rule, condition=condition, exceptions=exceptions or [],
                     interpretation=interpretation, source_id=source_id, locator=locator)
    db.audit(conn, owner_id, "rule.version", "rule", rule["id"], {"version_no": n})
    return _public(conn, rule)


def get(conn: sqlite3.Connection, owner_id: str, key: str) -> dict:
    return _public(conn, _rule(conn, owner_id, key))


def list_rules(conn: sqlite3.Connection, owner_id: str) -> list[dict]:
    return [_public(conn, r) for r in db.rows(
        conn, "SELECT * FROM rules WHERE owner_id=? ORDER BY school, rule_key", (owner_id,))]


def delete(conn: sqlite3.Connection, owner_id: str, key: str) -> dict:
    rule = _rule(conn, owner_id, key)
    users = [k for k, v in _latest(conn, owner_id, include_candidates=True).items()
             if k != key and key in _refs(v)]
    if users:
        raise conflict(f"Other rules refer to this one: {', '.join(sorted(users))}", "rule_in_use")
    conn.execute("DELETE FROM rules WHERE id=?", (rule["id"],))
    db.audit(conn, owner_id, "rule.delete", "rule", rule["id"])
    return {"deleted": key}


# ---- review ---------------------------------------------------------------

def _refs(version: dict) -> set[str]:
    out = engine.referenced_rules(version["condition"])
    for ex in version["exceptions"]:
        out |= engine.referenced_rules(ex["condition"])
    return out


def _latest(conn: sqlite3.Connection, owner_id: str, include_candidates: bool) -> dict[str, dict]:
    """rule_key -> the version that would be evaluated: the reviewed one, or (when asked) the
    newest candidate if there is no reviewed version."""
    out = {}
    for r in list_rules(conn, owner_id):
        chosen = next((v for v in r["versions"] if v["status"] == "reviewed"), None)
        if chosen is None and include_candidates:
            chosen = next((v for v in r["versions"] if v["status"] == "candidate"), None)
        if chosen:
            out[r["rule_key"]] = {**chosen, "rule_key": r["rule_key"], "title": r["title"],
                                  "school": r["school"], "kind": r["kind"]}
    return out


def _cycle(start: str, graph: dict[str, set[str]]) -> list[str] | None:
    """A path start -> ... -> start through rule references, if one exists."""
    stack = [(start, [start])]
    seen = set()
    while stack:
        node, path = stack.pop()
        for nxt in graph.get(node, ()):
            if nxt == start:
                return path + [start]
            if nxt not in seen:
                seen.add(nxt)
                stack.append((nxt, path + [nxt]))
    return None


def review_blockers(conn: sqlite3.Connection, owner_id: str, key: str, version: dict) -> list[str]:
    problems = []
    if engine.is_empty(version["condition"]):
        problems.append("The condition contains no predicate; an empty rule cannot be activated.")
    if not version["interpretation"]:
        problems.append("No interpretation text: say what the source states this combination indicates.")
    if not version["source_id"]:
        problems.append("No source: a rule must cite an ingested source.")
    elif version["source_stale"]:
        problems.append("The cited source has a newer version; check the rule against it in a new rule version.")
    if not version["locator"]:
        problems.append("No locator: say where in the source the rule is stated.")
    reviewed = _latest(conn, owner_id, include_candidates=False)
    graph = {k: _refs(v) for k, v in reviewed.items()}
    graph[key] = _refs(version)
    missing = sorted(r for r in graph[key] if r != key and r not in reviewed)
    if missing:
        problems.append(f"Refers to rules that have no reviewed version: {', '.join(missing)}.")
    loop = _cycle(key, graph)
    if loop:
        problems.append("Circular reference: " + " -> ".join(loop) + ".")
    return problems


def review(conn: sqlite3.Connection, owner_id: str, key: str, version_no: int, decision: str,
           note: str | None) -> dict:
    rule = _rule(conn, owner_id, key)
    version = next((v for v in _versions(conn, rule["id"]) if v["version_no"] == version_no), None)
    if not version:
        raise not_found("Rule version")
    if decision not in ("reviewed", "rejected"):
        raise invalid("decision must be reviewed or rejected", "decision")
    if version["status"] != "candidate":
        raise conflict(f"Only a candidate version can be reviewed; this one is {version['status']}", "not_candidate")
    if decision == "reviewed":
        problems = review_blockers(conn, owner_id, key, version)
        if problems:
            raise conflict("This version cannot be reviewed yet: " + " ".join(problems), "not_reviewable")
        conn.execute("UPDATE rule_versions SET status='superseded' WHERE rule_id=? AND status='reviewed'",
                     (rule["id"],))
    conn.execute("UPDATE rule_versions SET status=?, reviewed_at=?, review_note=? WHERE rule_id=? AND version_no=?",
                 (decision, db.now(), (note or "").strip() or None, rule["id"], version_no))
    db.audit(conn, owner_id, "rule.review", "rule", rule["id"], {"version_no": version_no, "decision": decision})
    return _public(conn, rule)


def rollback(conn: sqlite3.Connection, owner_id: str, key: str, to_version: int, note: str) -> dict:
    """Make an earlier, previously reviewed version the active one again. The version being
    replaced is kept and marked superseded; nothing is deleted or rewritten."""
    rule = _rule(conn, owner_id, key)
    versions = _versions(conn, rule["id"])
    target = next((v for v in versions if v["version_no"] == to_version), None)
    if not target:
        raise not_found("Rule version")
    if not note.strip():
        raise invalid("A note explaining the rollback is required", "note")
    if target["status"] == "reviewed":
        raise conflict("That version is already the active one", "already_active")
    if target["status"] != "superseded" or not target["reviewed_at"]:
        raise conflict("Only a version that was reviewed earlier can be rolled back to", "never_reviewed")
    # The cited source may have moved on since; that was true when it was replaced and is not a
    # reason to refuse going back. Missing or circular references still are.
    problems = [p for p in review_blockers(conn, owner_id, key, target) if "newer version" not in p]
    if problems:
        raise conflict("Cannot roll back: " + " ".join(problems), "not_reviewable")
    conn.execute("UPDATE rule_versions SET status='superseded' WHERE rule_id=? AND status='reviewed'", (rule["id"],))
    conn.execute("UPDATE rule_versions SET status='reviewed', review_note=? WHERE rule_id=? AND version_no=?",
                 (("rollback: " + note.strip())[:1000], rule["id"], to_version))
    db.audit(conn, owner_id, "rule.rollback", "rule", rule["id"], {"to_version": to_version})
    return _public(conn, rule)


def conflicts(conn: sqlite3.Connection, owner_id: str) -> dict:
    """Reviewed rules of the same school whose conditions are identical but whose stated
    interpretations differ. Listed for a person to look at; nothing is merged or dropped."""
    groups: dict[tuple, list[dict]] = {}
    for v in _latest(conn, owner_id, include_candidates=False).values():
        groups.setdefault((v["school"], json.dumps(v["condition"], sort_keys=True)), []).append(v)
    out = []
    for (school, _), members in groups.items():
        if len({m["interpretation"] for m in members}) > 1:
            out.append({"school": school, "rules": [
                {"rule_key": m["rule_key"], "title": m["title"], "interpretation": m["interpretation"],
                 "source_title": m["source_title"], "locator": m["locator"]} for m in members]})
    return {"same_condition_different_interpretation": out,
            "note": "Both readings are kept. The system does not choose between them."}


# ---- evaluation -----------------------------------------------------------

def _evaluate(catalogue: dict[str, dict], facts: dict, keys: list[str] | None) -> list[dict]:
    cache: dict[str, dict] = {}
    visiting: list[str] = []

    def run(key: str) -> dict:
        if key in cache:
            return cache[key]
        v = catalogue[key]
        visiting.append(key)
        result = engine.evaluate_rule(v["condition"], v["exceptions"], facts, resolve)
        visiting.pop()
        cache[key] = result
        return result

    def resolve(key: str) -> tuple[str, str | None]:
        if key not in catalogue:
            return "indeterminate", f"rule '{key}' has no version that can be evaluated"
        if key in visiting:
            return "indeterminate", f"circular reference through '{key}'"
        r = run(key)
        return r["outcome"], ("referenced rule is indeterminate" if r["outcome"] == "indeterminate" else None)

    out = []
    for key in keys if keys is not None else sorted(catalogue):
        v = catalogue[key]
        r = run(key)
        reasons = engine.unknown_reasons(r["condition_trace"])
        for ex in r["exceptions"]:
            reasons += [x for x in engine.unknown_reasons(ex["trace"]) if x not in reasons]
        out.append({
            "rule_key": key, "title": v["title"], "school": v["school"], "kind": v["kind"],
            "version_no": v["version_no"], "version_status": v["status"],
            "category": "TRADITIONAL INTERPRETATION" if v["status"] == "reviewed"
                        else "EXPERIMENTAL HYPOTHESIS (unreviewed candidate rule)",
            "empirical_status": v["empirical_status"],
            "interpretation": v["interpretation"] if r["outcome"] == "present" else None,
            "citation": {"source_id": v["source_id"], "source_title": v["source_title"], "locator": v["locator"]},
            **r, "unknown_because": reasons})
    return out


def evaluate(conn: sqlite3.Connection, owner_id: str, birth: dict, rule_keys: list[str] | None = None,
             include_candidates: bool = False) -> dict:
    kundali = charts.calculate(birth)
    catalogue = _latest(conn, owner_id, include_candidates)
    if rule_keys is not None:
        unknown = sorted(set(rule_keys) - set(catalogue))
        if unknown:
            raise invalid("No evaluable version for: " + ", ".join(unknown)
                          + ("" if include_candidates else " (candidates are skipped unless include_candidates=true)"),
                          "rule_keys", "rule_not_evaluable")
    facts = engine.chart_facts(kundali)
    results = _evaluate(catalogue, facts, rule_keys)
    counts = {o: sum(r["outcome"] == o for r in results) for o in ("present", "cancelled", "absent", "indeterminate")}
    return {"chart": {"input": kundali["input"], "settings": kundali["settings"]},
            "stability_check": facts["stability_check"], "rules_evaluated": len(results),
            "outcome_counts": counts, "results": results,
            "note": "An outcome says whether the rule's stated conditions hold in this chart. It is not a "
                    "prediction, and no rule here has been tested against real outcomes."}


# ---- birth-time uncertainty ----------------------------------------------

def _features(jd: float, lat: float, lon: float, ayanamsha: str, node_type: str) -> dict:
    pos = {p.name: p.longitude for p in ephemeris.sidereal_positions(jd, ayanamsha, node_type)}
    lagna = ephemeris.sidereal_ascendant(jd, lat, lon, ayanamsha)
    moon_nak = int(pos["Chandra"] * 27.0 / 360.0) % 27
    return {"lagna_rashi": RASHIS[varga_sign(1, lagna)], "navamsa_lagna": RASHIS[varga_sign(9, lagna)],
            "dashamsha_lagna": RASHIS[varga_sign(10, lagna)],
            "moon_rashi": RASHIS[varga_sign(1, pos["Chandra"])], "moon_nakshatra": NAKSHATRAS[moon_nak],
            "moon_pada": str(int(pos["Chandra"] * 108.0 / 360.0) % 4 + 1),
            "birth_dasha_lord": VIMSHOTTARI[moon_nak % 9][0],
            "sun_rashi": RASHIS[varga_sign(1, pos["Surya"])]}


def uncertainty(conn: sqlite3.Connection, owner_id: str, birth: dict, step_minutes: float = 2.0,
                time_unknown: bool = False, with_rules: bool = True) -> dict:
    """Walk the whole range of possible birth times and report, for each chart feature, the
    values it takes and when it changes.

    time_unknown=True ignores the stated time and covers the entire local calendar day; the
    result then shows only what the date and place alone justify, and no single Lagna is given.
    """
    if time_unknown:
        day_start = datetime.combine(birth["birth_date"], datetime.min.time())
        try:
            start_utc = time_conversion.local_to_utc_lenient(day_start, birth["timezone"])
            end_utc = time_conversion.local_to_utc_lenient(day_start + timedelta(days=1), birth["timezone"])
        except time_conversion.TimeConversionError as exc:
            raise invalid(str(exc), "timezone", exc.code) from exc
    else:
        minutes = birth["birth_time_uncertainty_minutes"]
        if not minutes:
            raise invalid("Give birth_time_uncertainty_minutes greater than 0, or set time_unknown=true",
                          "birth_time_uncertainty_minutes")
        kundali = charts.calculate(birth)  # validates the stated time (DST gaps, ranges)
        centre = datetime.strptime(kundali["input"]["utc_datetime"], "%Y-%m-%d %H:%M:%S UTC")
        centre = centre.replace(tzinfo=timezone.utc)
        start_utc, end_utc = centre - timedelta(minutes=minutes), centre + timedelta(minutes=minutes)
    if not 1800 <= birth["birth_date"].year <= 2200:
        raise invalid("Birth year must be between 1800 and 2200", "birth_date", "unsupported_date")
    total_minutes = (end_utc - start_utc).total_seconds() / 60.0
    if not 0.25 <= step_minutes <= 60:
        raise invalid("step_minutes must be between 0.25 and 60", "step_minutes")
    if total_minutes / step_minutes > MAX_SAMPLES:
        raise invalid(f"Too many samples; use a step of at least {total_minutes / MAX_SAMPLES:.2f} minutes",
                      "step_minutes")
    lat, lon = birth["latitude"], birth["longitude"]
    ay, node = birth["ayanamsha"], birth["node_type"]
    jd0 = time_conversion.julian_day_ut(start_utc)
    n = int(total_minutes / step_minutes)
    offsets = [i * step_minutes for i in range(n + 1)]
    if offsets[-1] < total_minutes:
        offsets.append(total_minutes)

    def at(offset: float) -> dict:
        return _features(jd0 + offset / 1440.0, lat, lon, ay, node)

    def stamp(offset: float) -> str:
        return (start_utc + timedelta(minutes=offset)).strftime("%Y-%m-%d %H:%M:%S UTC")

    samples = [at(o) for o in offsets]
    features = {}
    for name in samples[0]:
        segments = [{"value": samples[0][name], "from_utc": stamp(0.0)}]
        for i in range(1, len(samples)):
            if samples[i][name] != samples[i - 1][name]:
                lo, hi = offsets[i - 1], offsets[i]
                while hi - lo > 1.0 / 60.0:  # refine the change to within one second
                    mid = (lo + hi) / 2
                    lo, hi = (mid, hi) if at(mid)[name] == samples[i - 1][name] else (lo, mid)
                segments[-1]["to_utc"] = stamp(hi)
                segments.append({"value": samples[i][name], "from_utc": stamp(hi)})
        segments[-1]["to_utc"] = stamp(total_minutes)
        features[name] = {"stable": len(segments) == 1, "values": sorted({s["value"] for s in segments}),
                          "segments": segments}
    out = {
        "category": "CALCULATED FACT",
        "mode": "birth time unknown: whole local day" if time_unknown else "stated time with uncertainty",
        "range": {"from_utc": stamp(0.0), "to_utc": stamp(total_minutes), "minutes": round(total_minutes, 2),
                  "step_minutes": step_minutes, "samples": len(samples)},
        "stable_features": sorted(k for k, v in features.items() if v["stable"]),
        "unstable_features": sorted(k for k, v in features.items() if not v["stable"]),
        "features": features,
        "note": "A change shorter than the sampling step can be missed. Nothing here says which time in "
                "the range is the real one; the recorded time is not changed.",
    }
    if with_rules:
        catalogue = _latest(conn, owner_id, include_candidates=False)
        rule_outcomes = {k: set() for k in catalogue}
        probe_step = max(1, len(offsets) // 60)   # at most about 60 full rule evaluations
        for o in offsets[::probe_step] + [offsets[-1]]:
            moment = (start_utc + timedelta(minutes=o)).replace(tzinfo=None)
            k = build_kundali(moment, "UTC", lat, lon, ay, node, 0.0)
            for r in _evaluate(catalogue, engine.chart_facts(k), None):
                rule_outcomes[r["rule_key"]].add(r["outcome"])
        out["rules"] = [{"rule_key": k, "outcomes_in_range": sorted(v), "stable": len(v) == 1}
                        for k, v in sorted(rule_outcomes.items())]
        out["rules_note"] = ("Reviewed rules evaluated at up to about 60 times across the range. "
                             "A rule whose outcome varies should be treated as undecided.")
    return out

