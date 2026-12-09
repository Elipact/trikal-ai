"""Report generator: assembles what the system has actually calculated or been told.

The report follows the 30-section contract of MASTER_SPEC section 28. Every
section is one of:
  included     real content, labelled with its evidence category;
  unavailable  the module that would produce it does not exist, or its input is missing.
               The reason is stated. Nothing is written to fill the gap;
  omitted      exists, but was not requested at the chosen depth.
There is no interpretation, reading, advice or prediction in any section,
because no component of this system produces one.

A report is stored exactly as assembled, with a SHA-256 of its content, and is
never edited. Generating again creates a new report that names the one it replaces.
"""
from __future__ import annotations

import hashlib
import html
import json
import sqlite3
from datetime import date, datetime, time, timezone

from astrology_engine.constants import RASHIS
from core import db
from core.errors import invalid, not_found

from . import chart_svg, charts, evaluation, forecasting, graph, persona, rules, twin

SCHEMA = 1
DEPTHS = ("concise", "standard", "research")
LANGUAGES = ("hinglish", "hi", "en")

# (number, key, English, Hinglish, Hindi, minimum depth: 0 concise, 1 standard, 2 research)
SECTIONS = [
    (1, "summary", "Summary of what this report contains", "Is report mein kya hai", "इस रिपोर्ट में क्या है", 0),
    (2, "inputs", "Inputs, settings and their limits", "Inputs, settings aur unki seemayein", "इनपुट, सेटिंग और सीमाएँ", 0),
    (3, "persona", "Persona and recorded facts", "Persona aur darj tathya", "व्यक्ति और दर्ज तथ्य", 1),
    (4, "d1", "Janam Kundali (D1) and planetary positions", "Janam Kundali (D1) aur graha sthiti", "जन्म कुंडली (D1) और ग्रह स्थिति", 0),
    (5, "vargas", "Divisional charts", "Varga kundaliyan", "वर्ग कुंडलियाँ", 1),
    (6, "graha_bhava", "Graha and Bhava analysis", "Graha aur Bhava vishleshan", "ग्रह और भाव विश्लेषण", 2),
    (7, "nakshatra", "Nakshatra and pada", "Nakshatra aur pada", "नक्षत्र और पद", 1),
    (8, "rules", "Yoga / Dosha rule traces", "Yog / Dosh niyamon ke trace", "योग / दोष नियमों की जाँच", 1),
    (9, "timing", "Dasha and transit timeline", "Dasha aur gochar ki samay-rekha", "दशा और गोचर", 0),
    (10, "palm", "Palmistry observations", "Hastrekha avlokan", "हस्तरेखा", 2),
    (11, "samudrika", "Samudrika / Til research", "Samudrika / Til shodh", "सामुद्रिक / तिल", 2),
    (12, "vastu", "Vastu layout", "Vastu", "वास्तु", 2),
    (13, "numerology", "Numerology and comparative traditions", "Ank jyotish aur anya paramparayein", "अंक ज्योतिष", 2),
    (14, "past", "Recorded life timeline", "Darj jeevan samay-rekha", "दर्ज जीवन रेखा", 1),
    (15, "present", "Present circumstances and goals", "Vartamaan sthiti aur goals", "वर्तमान स्थिति और लक्ष्य", 1),
    (16, "career", "Career / business scenarios", "Career / vyavsay ke scenarios", "करियर / व्यवसाय", 2),
    (17, "finance", "Financial planning scenarios", "Vittiya yojana ke scenarios", "वित्तीय योजना", 2),
    (18, "relationships", "Relationships and family", "Rishte aur parivar", "रिश्ते और परिवार", 2),
    (19, "education", "Education and skills", "Shiksha aur kaushal", "शिक्षा और कौशल", 2),
    (20, "lifestyle", "Travel, property, lifestyle", "Yatra, sampatti, jeevan-shaili", "यात्रा, संपत्ति, जीवनशैली", 2),
    (21, "forecasts", "Registered forecasts", "Darj forecasts", "दर्ज पूर्वानुमान", 0),
    (22, "futures", "Alternative conditional futures", "Vaikalpik bhavishya", "वैकल्पिक भविष्य", 2),
    (23, "knowledge", "Knowledge graph and supporting passages", "Knowledge graph aur sandarbh", "ज्ञान ग्राफ़ और संदर्भ", 1),
    (24, "council", "Expert council outputs", "Expert council", "विशेषज्ञ परिषद", 2),
    (25, "evidence", "Evidence, contradictions and uncertainty", "Saboot, matbhed aur anishchitata", "प्रमाण, मतभेद और अनिश्चितता", 1),
    (26, "actions", "Practical action plan", "Vyavaharik karya-yojana", "कार्य योजना", 2),
    (27, "evaluation", "Evaluation of past forecasts", "Pichhle forecasts ka mulyankan", "पिछले पूर्वानुमानों का मूल्यांकन", 1),
    (28, "missing", "Missing information and its effect", "Kya missing hai aur uska asar", "क्या नहीं है और उसका असर", 0),
    (29, "updates", "Updates made to persona or knowledge", "Persona ya gyan mein badlav", "व्यक्ति या ज्ञान में बदलाव", 2),
    (30, "manifest", "Methods, versions and manifest", "Vidhi, versions aur manifest", "विधि, संस्करण और विवरण", 0),
]
NOT_BUILT = {
    "graha_bhava": "No interpretation engine exists. Calculated placements, dignity and motion are in section 4.",
    "palm": "The palm module is not built.",
    "samudrika": "The Samudrika module is not built.",
    "vastu": "The Vastu module is not built.",
    "numerology": "The numerology module is not built.",
    "career": "No scenario or simulation engine exists; nothing is inferred about career from a chart.",
    "finance": "The What-if tab has a savings calculator, but its runs are not brought into reports yet, "
               "and nothing about finances is inferred from a chart.",
    "relationships": "No module produces relationship analysis; nothing is inferred from a chart.",
    "education": "No module produces education analysis; recorded events are in section 14.",
    "lifestyle": "No module produces this analysis.",
    "futures": "Only two arithmetic calculators exist (savings, work milestone); their runs are not "
               "brought into reports yet. There is no model of life outcomes.",
    "council": "No AI provider is configured; no expert council has run.",
    "actions": "The system has no basis for recommending actions and gives none.",
}


def _section(no: int, key: str, status: str, **rest) -> dict:
    row = next(s for s in SECTIONS if s[1] == key)
    return {"no": no, "key": key, "title": {"en": row[2], "hinglish": row[3], "hi": row[4]}, "status": status, **rest}


def _current_dasha(vim: dict, moment: str) -> dict:
    """The Mahadasha / Antardasha / Pratyantardasha running at `moment` ('YYYY-MM-DD HH:MM UTC')."""
    def running(periods):
        return next((p for p in periods if p["start"] <= moment < p["end"]), None)
    maha = running(vim["mahadashas"])
    if not maha:
        return {"within_cycle": False, "note": "The chosen moment is outside the 120-year cycle listed from birth."}
    antar = running(maha["antardashas"])
    praty = running(antar["pratyantardashas"]) if antar else None
    brief = lambda p: None if not p else {"lord": p["lord"], "start": p["start"], "end": p["end"]}  # noqa: E731
    return {"within_cycle": True, "mahadasha": brief(maha), "antardasha": brief(antar),
            "pratyantardasha": brief(praty),
            "remaining_antardashas": [brief(a) for a in maha["antardashas"] if a["start"] >= moment]}


def _birth_from_snapshot(snapshot: dict) -> dict | None:
    b = snapshot.get("birth")
    if not b:
        return None
    return {**b, "birth_date": date.fromisoformat(b["birth_date"]), "birth_time": time.fromisoformat(b["birth_time"])}


def build(conn: sqlite3.Connection, owner_id: str, *, persona_id: str | None, birth: dict | None,
          depth: str, language: str, transit_date: date | None) -> tuple[dict, dict]:
    """Assemble (manifest, content). Reads only; changes nothing."""
    if depth not in DEPTHS:
        raise invalid(f"depth must be one of {DEPTHS}", "depth")
    if language not in LANGUAGES:
        raise invalid(f"language must be one of {LANGUAGES}", "language")
    if bool(persona_id) == bool(birth):
        raise invalid("Give exactly one of persona_id or birth", "persona_id")
    level = DEPTHS.index(depth)
    version = None
    if persona_id:
        version = persona.latest_version(conn, owner_id, persona_id)
        birth = _birth_from_snapshot(version["data"])
    when = transit_date or datetime.now(timezone.utc).date()
    moment = datetime.combine(when, time(12, 0)).strftime("%Y-%m-%d %H:%M UTC")

    k = charts.calculate(birth) if birth else None
    tr = None
    if k:
        try:
            tr = charts.transits({"birth": birth, "transit_date": when, "transit_time": time(12, 0),
                                  "transit_timezone": "UTC", "horizon_years": 5})
        except Exception as exc:  # e.g. transit date outside the supported range
            tr = {"error": getattr(exc, "message", str(exc))}
    rule_run = rules.evaluate(conn, owner_id, birth) if k else None
    comp = twin.completeness(conn, owner_id, persona_id) if persona_id else None
    line = twin.timeline(conn, owner_id, persona_id) if persona_id else None
    no_birth = "No birth date, time and place are recorded, so nothing can be calculated."
    no_persona = "This report was generated from birth details only; no persona was selected."

    out: dict[str, dict] = {}

    def put(key: str, category: str | None, content) -> None:
        out[key] = {"status": "included", "category": category, "content": content}

    def missing(key: str, reason: str) -> None:
        out[key] = {"status": "unavailable", "reason": reason}

    # 2 inputs
    if k:
        put("inputs", "CALCULATED FACT", {
            "birth_input": k["input"], "settings": k["settings"],
            "birth_time_sensitivity": k["birth_time_sensitivity"],
            "transit_moment": moment,
            "limits": ["Years 1800-2200 and latitudes within 66 degrees only.",
                       "Whole-sign houses; sign-level dignity only.",
                       "Dasha year of 365.25 days; other software may differ by days to weeks."]})
    else:
        missing("inputs", no_birth)
    # 3 persona
    if persona_id:
        p = persona.get(conn, owner_id, persona_id)
        put("persona", "SELF-REPORTED FACT", {
            "alias": p["alias"], "profile_of": p["profile_of"], "profile_version": version["version_no"],
            "context": version["data"].get("context", {}),
            "facts": [{"key": f["key"], "value": f["value"], "valid_from": f["valid_from"], "valid_to": f["valid_to"],
                       "category": f["category"]} for f in line["facts"]],
            "consents": [c["purpose"] for c in p["consents"] if not c["revoked_at"]]})
    else:
        missing("persona", no_persona)
    # 4 d1, 5 vargas, 7 nakshatra
    if k:
        put("d1", "CALCULATED FACT", {
            "lagna": {x: k["lagna"][x] for x in ("rashi", "degree_in_rashi", "nakshatra")},
            "grahas": [{x: g[x] for x in ("name", "rashi", "degree_in_rashi", "house", "retrograde", "dignity")}
                       for g in k["grahas"]],
            "houses": k["d1_houses"]})
        put("vargas", "CALCULATED FACT", {
            "school": k["varga_school"],
            "matrix": {key: {"name": v["name"], "lagna": v["lagna_rashi"],
                             "placements": {g: RASHIS[s - 1] for g, s in v["placements"].items()}}
                       for key, v in k["vargas"].items()},
            "charts": {key: k["vargas"][key]["houses"] for key in (("D9", "D10") if level < 2 else k["vargas"])},
            "verification": "Checked against hand-worked rule fixtures; not compared with other software."})
        put("nakshatra", "CALCULATED FACT", {
            "lagna": k["lagna"]["nakshatra"],
            "grahas": {g["name"]: g["nakshatra"] for g in k["grahas"]},
            "symbolic_interpretation": "Not provided: no interpretation source has been entered."})
    else:
        for key in ("d1", "vargas", "nakshatra"):
            missing(key, no_birth)
    # 8 rules
    if not k:
        missing("rules", no_birth)
    elif not rule_run["results"]:
        missing("rules", "The rule catalogue has no reviewed rule. No yoga or dosha is built in; rules must be "
                         "entered from a cited source and reviewed.")
    else:
        slim = [{x: r[x] for x in ("rule_key", "title", "school", "kind", "version_no", "outcome", "interpretation",
                                   "citation", "exceptions_applied", "exceptions_undecided", "unknown_because",
                                   "empirical_status")} | ({"condition_trace": r["condition_trace"]} if level == 2 else {})
                for r in rule_run["results"]]
        put("rules", "TRADITIONAL INTERPRETATION", {
            "outcome_counts": rule_run["outcome_counts"], "stability_check": rule_run["stability_check"],
            "results": slim,
            "note": "An outcome states whether a reviewed rule's conditions hold in this chart. The quoted "
                    "interpretation is what the cited source says; it has not been tested against outcomes."})
    # 9 timing
    if k:
        vim = k["vimshottari_dasha"]
        content = {"dasha": {"system": vim["system"], "year_length_days": vim["year_length_days"],
                             "birth_dasha_lord": vim["birth_dasha_lord"],
                             "balance_at_birth_years": vim["balance_at_birth_years"],
                             "at_report_moment": _current_dasha(vim, moment),
                             "mahadashas": [{x: m[x] for x in ("lord", "years", "start", "end")}
                                            for m in vim["mahadashas"]]},
                   "note": "Periods are a counting scheme. The 120-year cycle is not a statement about lifespan, "
                           "and no event is predicted for any period."}
        if tr and "error" not in tr:
            content["transits"] = {"moment": tr["transit_moment"]["utc"], "positions": tr["positions"],
                                   "saturn_now": tr["saturn_now"], "saturn_periods": tr["saturn_periods"],
                                   "ingresses": tr["ingresses"], "label_note": tr["label_note"]}
        else:
            content["transits_unavailable"] = (tr or {}).get("error", "not calculated")
        put("timing", "CALCULATED FACT", content)
    else:
        missing("timing", no_birth)
    # 14 past, 15 present
    if persona_id:
        put("past", "SELF-REPORTED FACT", {
            "birth_date": line["birth_date"],
            "events": [{x: e[x] for x in ("date_start", "date_end", "date_precision", "age", "title", "domain",
                                          "category", "evidence_note")} for e in line["events"]],
            "age_bands": line["age_bands"], "age_band_note": line["age_band_note"],
            "unknown_note": line["unknown_note"]})
        today = when.isoformat()
        put("present", "SELF-REPORTED FACT", {
            "facts_holding_now": [{"key": f["key"], "value": f["value"], "category": f["category"]}
                                  for f in line["facts"]
                                  if (f["valid_from"] or "0000-01-01") <= today <= (f["valid_to"] or "9999-12-31")],
            "goals": [{x: g[x] for x in ("title", "domain", "target_date", "status", "category")} for g in line["goals"]]})
    else:
        missing("past", no_persona)
        missing("present", no_persona)
    # 21 forecasts
    if persona_id:
        mine = [f for f in forecasting.list_all(conn, owner_id) if f["persona_id"] == persona_id]
        put("forecasts", "EXPERIMENTAL HYPOTHESIS", {
            "count": len(mine),
            "forecasts": [{x: f[x] for x in ("id", "question", "criteria", "category", "probability", "baseline",
                                             "deadline", "created_at", "status", "verification", "void_reason")}
                          for f in reversed(mine)],
            "note": "These are manually registered estimates. No model produced them, and a probability here "
                    "is the registrant's own number."})
    else:
        missing("forecasts", no_persona)
    # 23 knowledge
    cited = sorted({(r["citation"]["source_title"], r["citation"]["locator"])
                    for r in (rule_run["results"] if rule_run else []) if r["citation"]["source_title"]})
    g = graph.consistency(conn, owner_id)
    if cited or g["counts"]["claims"]:
        put("knowledge", "TRADITIONAL INTERPRETATION", {
            "passages_cited_by_rules_in_this_report": [{"source": s, "locator": loc} for s, loc in cited],
            "graph": g["counts"],
            "note": "Graph claims record what sources state; they are listed in the Graph tab and are not "
                    "used to draw conclusions in this report."})
    else:
        missing("knowledge", "No source has been cited by any rule in this report and the knowledge graph is empty.")
    # 25 evidence
    gc, rc = graph.conflicts(conn, owner_id), rules.conflicts(conn, owner_id)
    put("evidence", None, {
        "birth_time": k["birth_time_sensitivity"] if k else None,
        "indeterminate_rules": [r["rule_key"] for r in (rule_run["results"] if rule_run else [])
                                if r["outcome"] == "indeterminate"],
        "graph_conflicts": {"recorded": len(gc["recorded"]), "potential": len(gc["potential"]),
                            "school_alternatives": len(gc["school_alternatives"])},
        "rule_conflicts": len(rc["same_condition_different_interpretation"]),
        "scientific_boundary": [
            "Planetary positions are calculated facts; their accuracy is not evidence that any "
            "interpretation built on them is true.",
            "Astrology has no established scientific ability to determine an individual's future. "
            "This report contains no prediction.",
            "No rule in this system has been tested against real outcomes."]})
    # 27 evaluation
    m = evaluation.metrics(conn, owner_id)
    if m["forecast_chains"]:
        put("evaluation", "EMPIRICAL RESEARCH FINDING", {
            "scope": "all forecasts of this owner, not only this persona",
            **{x: m[x] for x in ("forecast_chains", "status_counts", "resolved_scored", "brier_latest_revision",
                                 "brier_original_registration", "log_loss", "brier_skill_score_vs_baseline",
                                 "brier_interval_95", "outcome_verification", "note")}})
    else:
        missing("evaluation", "No forecast has been registered, so there is nothing to evaluate.")
    # 28 missing
    if comp:
        put("missing", None, {"items": comp["items"], "note": comp["note"]})
    else:
        put("missing", None, {"items": [], "note": no_persona + " Missing-data analysis needs a persona."})
    put("updates", None, {"changes_made": [], "note": "Generating a report reads data only. Nothing was added "
                                                      "to the persona, the knowledge base or the forecast registry."})
    for key, reason in NOT_BUILT.items():
        missing(key, reason)
    if persona_id:
        runs = db.rows(conn, "SELECT label, result, created_at FROM simulation_runs WHERE persona_id=? "
                             "AND kind='savings' ORDER BY created_at", (persona_id,))
        if runs:
            put("finance", "CONDITIONAL SCENARIO", {
                "saved_savings_calculations": [
                    {"label": r["label"], "saved_at": r["created_at"],
                     "assumptions": json.loads(r["result"])["inputs"], "result": json.loads(r["result"])["result"]}
                    for r in runs],
                "limits": json.loads(runs[0]["result"])["limits"],
                "note": "Arithmetic on the assumptions shown, saved from the What-if tab. No probability "
                        "is attached and nothing here is derived from the chart."})

    sections = []
    for no, key, *_titles, min_level in SECTIONS:
        if key in ("summary", "manifest"):
            continue
        if min_level > level:
            sections.append(_section(no, key, "omitted", reason=f"Not part of a {depth} report."))
        else:
            sections.append(_section(no, key, **out[key]))
    included = [s for s in sections if s["status"] == "included"]
    unavailable = [s for s in sections if s["status"] == "unavailable"]
    summary = _section(1, "summary", "included", category=None, content={
        "what_this_is": "A compilation of calculated astronomy, records you entered, and rule checks. "
                        "It contains no reading, interpretation, advice or prediction.",
        "included": [s["no"] for s in included], "unavailable": [s["no"] for s in unavailable],
        "omitted_at_this_depth": [s["no"] for s in sections if s["status"] == "omitted"],
        "known": {"chart_calculated": bool(k), "persona": bool(persona_id),
                  "recorded_events": len(line["events"]) if line else 0,
                  "reviewed_rules_evaluated": len(rule_run["results"]) if rule_run else 0},
        "main_uncertainty": (None if not k else
                             "Birth time treated as exact." if not k["birth_time_sensitivity"]["checked"] else
                             f"Birth time uncertain by ±{k['birth_time_sensitivity']['uncertainty_minutes']:g} minutes; "
                             "Lagna-dependent results may not hold.")})
    manifest_section = _section(30, "manifest", "included", category=None, content={
        "report_schema": SCHEMA, "depth": depth, "language": language, "transit_moment": moment,
        "ephemeris": k["settings"]["ephemeris"] if k else None,
        "system": forecasting.registration_context(conn, owner_id),
        "verification_references": ["docs/research/retrieval_eval.md", "tests/test_reference_checks.py",
                                    "README.md (Verification)"],
        "ai_models_used": "none", "external_services_used": "none"})
    content = {"sections": [summary] + sections + [manifest_section]}
    manifest = {"report_schema": SCHEMA, "depth": depth, "language": language, "persona_id": persona_id,
                "persona_version_no": version["version_no"] if version else None,
                "birth_input": k["input"] if k else None, "settings": k["settings"] if k else None,
                "transit_moment": moment}
    return manifest, content


# ---- storage --------------------------------------------------------------

def _hash(content: dict) -> str:
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def generate(conn: sqlite3.Connection, owner_id: str, *, persona_id: str | None = None, birth: dict | None = None,
             depth: str = "standard", language: str = "hinglish", transit_date: date | None = None,
             regenerated_from: str | None = None) -> dict:
    if regenerated_from:
        _owned(conn, owner_id, regenerated_from)
    manifest, content = build(conn, owner_id, persona_id=persona_id, birth=birth, depth=depth,
                              language=language, transit_date=transit_date)
    text = json.dumps(content, ensure_ascii=False, default=str)
    rid = db.new_id()
    version_id = None
    if persona_id:
        version_id = persona.latest_version(conn, owner_id, persona_id)["id"]
    conn.execute("INSERT INTO reports(id,owner_id,persona_id,persona_version_id,depth,language,manifest,content,"
                 "content_sha256,regenerated_from,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                 (rid, owner_id, persona_id, version_id, depth, language,
                  json.dumps(manifest, ensure_ascii=False, default=str), text, _hash(json.loads(text)),
                  regenerated_from, db.now()))
    db.audit(conn, owner_id, "report.generate", "report", rid, {"depth": depth})
    return get(conn, owner_id, rid)


def _owned(conn: sqlite3.Connection, owner_id: str, report_id: str) -> dict:
    r = db.one(conn, "SELECT * FROM reports WHERE id=? AND owner_id=?", (report_id, owner_id))
    if not r:
        raise not_found("Report")
    return r


def get(conn: sqlite3.Connection, owner_id: str, report_id: str) -> dict:
    r = _owned(conn, owner_id, report_id)
    content = json.loads(r["content"])
    return {"id": r["id"], "created_at": r["created_at"], "depth": r["depth"], "language": r["language"],
            "persona_id": r["persona_id"], "regenerated_from": r["regenerated_from"],
            "content_sha256": r["content_sha256"], "integrity_ok": _hash(content) == r["content_sha256"],
            "manifest": json.loads(r["manifest"]), **content}


def list_reports(conn: sqlite3.Connection, owner_id: str) -> list[dict]:
    return db.rows(conn, """
        SELECT r.id, r.created_at, r.depth, r.language, r.persona_id, p.alias AS persona_alias,
               r.regenerated_from, r.content_sha256
        FROM reports r LEFT JOIN personas p ON p.id=r.persona_id
        WHERE r.owner_id=? ORDER BY r.created_at DESC""", (owner_id,))


def delete(conn: sqlite3.Connection, owner_id: str, report_id: str) -> dict:
    _owned(conn, owner_id, report_id)
    conn.execute("DELETE FROM reports WHERE id=?", (report_id,))
    db.audit(conn, owner_id, "report.delete", "report", report_id)
    return {"deleted": report_id}


# ---- HTML -----------------------------------------------------------------

STATUS_LABEL = {"en": {"unavailable": "Not available", "omitted": "Not included at this depth"},
                "hinglish": {"unavailable": "Uplabdh nahi", "omitted": "Is depth mein shaamil nahi"},
                "hi": {"unavailable": "उपलब्ध नहीं", "omitted": "इस स्तर में शामिल नहीं"}}
E = html.escape


def north_chart_svg(houses: list[dict], title: str) -> str:
    """Kept for callers of the earlier name; all drawing is done by services.chart_svg."""
    return chart_svg.render(houses, title, "north")


def _value(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (dict, list)):
        return E(json.dumps(v, ensure_ascii=False))
    return E(str(v))


def _table(headers: list[str], rows: list[list]) -> str:
    head = "".join(f"<th>{E(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{_value(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def _kv(d: dict) -> str:
    return "<dl>" + "".join(f"<dt>{E(str(k))}</dt><dd>{_value(v)}</dd>" for k, v in d.items()) + "</dl>"


def _scalar(v) -> bool:
    return v is None or isinstance(v, (str, int, float, bool))


def _generic(content) -> str:
    """Fallback rendering: compact definition lists and tables, everything escaped."""
    if not isinstance(content, dict):
        return f"<p>{_value(content)}</p>"
    flat, blocks = {}, []
    for key, v in content.items():
        label = str(key).replace("_", " ")
        if _scalar(v):
            flat[label] = v
        elif isinstance(v, list) and all(_scalar(x) for x in v):
            flat[label] = ", ".join(str(x) for x in v) if v else None
        elif isinstance(v, list) and all(isinstance(x, dict) for x in v):
            cols = list(dict.fromkeys(c for x in v for c in x))
            blocks.append(f"<h4>{E(label)}</h4>" + _table([c.replace("_", " ") for c in cols],
                                                           [[x.get(c) for c in cols] for x in v]))
        elif isinstance(v, dict):
            blocks.append(f"<h4>{E(label)}</h4>" + _generic(v))
        else:
            flat[label] = json.dumps(v, ensure_ascii=False)
    return (_kv(flat) if flat else "") + "".join(blocks)


def _render_section(s: dict, lang: str, style: str = "north") -> str:
    title = E(s["title"][lang])
    head = f'<h2><span class="no">{s["no"]}.</span> {title}'
    if s["status"] != "included":
        return (f'<section class="{s["status"]}">{head} <span class="tag">{E(STATUS_LABEL[lang][s["status"]])}</span></h2>'
                f'<p>{E(s["reason"])}</p></section>')
    if s.get("category"):
        head += f' <span class="tag">{E(s["category"])}</span>'
    c, body = s["content"], ""
    if s["key"] == "d1":
        body = ('<div class="charts">' + chart_svg.render(c["houses"], "D1 Rashi", style) + "</div>" + _table(
            ["Graha", "Rashi", "Degree", "House", "Retrograde", "Sign-level dignity"],
            [["Lagna", c["lagna"]["rashi"], c["lagna"]["degree_in_rashi"], 1, None, None]] +
            [[g["name"], g["rashi"], g["degree_in_rashi"], g["house"], g["retrograde"], g["dignity"]] for g in c["grahas"]]))
    elif s["key"] == "vargas":
        names = list(next(iter(c["matrix"].values()))["placements"])
        body = ('<div class="charts">' + "".join(chart_svg.render(h, key, style) for key, h in c["charts"].items()) + "</div>"
                + _table(["Varga", "Name", "Lagna"] + names,
                         [[key, v["name"], v["lagna"]] + [v["placements"][n] for n in names] for key, v in c["matrix"].items()])
                + f'<p class="note">{E(c["school"])}. {E(c["verification"])}</p>')
    elif s["key"] == "nakshatra":
        body = _table(["", "Nakshatra", "Pada", "Lord"],
                      [["Lagna", c["lagna"]["name"], c["lagna"]["pada"], c["lagna"]["lord"]]] +
                      [[n, v["name"], v["pada"], v["lord"]] for n, v in c["grahas"].items()]) + \
            f'<p class="note">{E(c["symbolic_interpretation"])}</p>'
    else:
        body = _generic(c)
    return f'<section>{head}</h2>{body}</section>'


def render_html(report: dict, chart_style: str = "north") -> str:
    """A self-contained printable page. No script; every value is HTML-escaped."""
    if chart_style not in chart_svg.STYLES:
        raise invalid(f"chart must be one of {chart_svg.STYLES}", "chart")
    lang = report["language"]
    alias = next((s["content"]["alias"] for s in report["sections"]
                  if s["key"] == "persona" and s["status"] == "included"), None)
    heading = {"en": "TRIKAL AI report", "hinglish": "TRIKAL AI report", "hi": "त्रिकाल AI रिपोर्ट"}[lang]
    banner = {"en": "Calculation and records only. This report contains no reading, advice or prediction.",
              "hinglish": "Sirf ganana aur darj jaankari. Is report mein koi reading, salah ya bhavishyavani nahi hai.",
              "hi": "केवल गणना और दर्ज जानकारी। इस रिपोर्ट में कोई फलादेश, सलाह या भविष्यवाणी नहीं है।"}[lang]
    body = "".join(_render_section(s, lang, chart_style) for s in report["sections"])
    chart_css = chart_svg.CSS
    return f"""<!DOCTYPE html>
<html lang="{'hi' if lang != 'en' else 'en'}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(heading)}{' — ' + E(alias) if alias else ''}</title>
<style>
body {{ font-family: system-ui, "Segoe UI", "Nirmala UI", "Noto Sans Devanagari", sans-serif; color:#1f2330; margin:24px auto; max-width:920px; padding:0 16px; line-height:1.45; }}
h1 {{ font-size:1.5rem; margin:0; }} h2 {{ font-size:1.1rem; border-bottom:1px solid #d9d3c7; padding-bottom:4px; margin-top:26px; }}
h4 {{ font-size:.92rem; margin:12px 0 4px; }} .no {{ color:#b4531a; }}
.meta, .note {{ color:#6b7080; font-size:.85rem; }} .banner {{ background:#fff4d6; color:#6b4a00; padding:10px 12px; border-radius:8px; margin:12px 0; }}
.tag {{ font-size:.68rem; font-weight:700; letter-spacing:.04em; padding:2px 8px; border-radius:99px; border:1px solid #b4531a; color:#b4531a; vertical-align:middle; }}
table {{ border-collapse:collapse; width:100%; font-size:.82rem; margin:6px 0; }} th, td {{ text-align:left; padding:4px 6px; border-bottom:1px solid #e3ded4; vertical-align:top; overflow-wrap:anywhere; }}
th {{ color:#6b7080; }} dl {{ display:grid; grid-template-columns:max-content 1fr; gap:2px 12px; font-size:.85rem; margin:6px 0; }} dt {{ color:#6b7080; }} dd {{ margin:0; overflow-wrap:anywhere; }}
section.unavailable p, section.omitted p {{ color:#6b7080; }} section.omitted h2 {{ color:#9a9fb0; }}
.charts {{ display:flex; flex-wrap:wrap; gap:16px; }} svg.chart {{ width:300px; height:300px; color:#1f2330; --accent:#b4531a; }}
{chart_css}
@media print {{ body {{ margin:0; max-width:none; }} section {{ break-inside:avoid-page; }} h2 {{ break-after:avoid; }} table {{ break-inside:auto; }} tr {{ break-inside:avoid; }} }}
</style></head><body>
<h1>{E(heading)}{' — ' + E(alias) if alias else ''}</h1>
<div class="meta">ID {E(report["id"])} · {E(report["created_at"])} · depth: {E(report["depth"])} · SHA-256 {E(report["content_sha256"])}</div>
<div class="banner">{E(banner)}</div>
{body}
</body></html>"""


# ---- CSV export ------------------------------------------------------------------------------

CSV_COLUMNS = ["section_no", "section_key", "section_title", "status", "table", "row", "column", "value"]


def _csv_text(v) -> str:
    """Text for one cell. Strings that a spreadsheet would run as a formula get a leading apostrophe;
    numbers are left alone so negative values stay numbers."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v) if isinstance(v, float) else str(v)
    text = str(v)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _is_scalar(v) -> bool:
    return v is None or isinstance(v, (str, int, float, bool))


def _walk(out: list, base: list, path: str, node) -> None:
    if _is_scalar(node):
        out.append(base + [path, "", "value", _csv_text(node)])
    elif isinstance(node, dict):
        for k, v in node.items():
            if _is_scalar(v):
                out.append(base + [path, "", _csv_text(k), _csv_text(v)])
            else:
                _walk(out, base, f"{path}.{k}" if path else str(k), v)
    else:
        for i, item in enumerate(node, 1):
            if _is_scalar(item):
                out.append(base + [path, i, "value", _csv_text(item)])
            elif isinstance(item, dict):
                for k, v in item.items():
                    if _is_scalar(v):
                        out.append(base + [path, i, _csv_text(k), _csv_text(v)])
                    else:
                        _walk(out, base, f"{path}[{i}].{k}", v)
            else:
                _walk(out, base, f"{path}[{i}]", item)


def export_csv(report: dict) -> str:
    """The stored report in long format: one line per value, with the section, the table it sits
    in, the row number and the column name. Nothing is recalculated."""
    import csv
    import io
    rows: list[list] = []
    for sec in report.get("sections", []):
        base = [sec["no"], _csv_text(sec["key"]), _csv_text(sec["title"]["en"]), _csv_text(sec["status"])]
        before = len(rows)
        for k, v in sec.items():
            if k not in ("no", "key", "title", "status"):
                _walk(rows, base, str(k), v)
        if len(rows) == before:
            rows.append(base + ["", "", "", ""])
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(CSV_COLUMNS)
    w.writerows(rows)
    return "\ufeff" + buf.getvalue()
