"""Chart runs: deterministic Kundali calculation with an optional immutable saved record."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone

from astrology_engine import aspects as aspects_engine
from astrology_engine import dasha as dasha_engine
from astrology_engine.kundali import build_kundali
from astrology_engine import transits as transit_engine
from astrology_engine.panchang import build_panchang
from astronomy_engine import time_conversion
from astronomy_engine import ephemeris
from astronomy_engine.time_conversion import TimeConversionError
from core import db
from core.errors import invalid, not_found

from . import persona


def calculate(birth: dict) -> dict:
    """`birth` uses the BirthInput field names. Raises ApiError(422) on unusable input."""
    if not 1800 <= birth["birth_date"].year <= 2200:
        raise invalid("Birth year must be between 1800 and 2200", "birth_date", "unsupported_date")
    try:
        return build_kundali(
            datetime.combine(birth["birth_date"], birth["birth_time"]), birth["timezone"],
            birth["latitude"], birth["longitude"], birth["ayanamsha"], birth["node_type"],
            birth["birth_time_uncertainty_minutes"], birth.get("fold"), birth.get("birth_time_accuracy", "exact"))
    except TimeConversionError as exc:
        raise invalid(str(exc), "birth_time", exc.code) from exc
    except ValueError as exc:
        raise invalid(str(exc)) from exc


def panchang(req: dict) -> dict:
    if not 1800 <= req["date"].year <= 2200:
        raise invalid("Year must be between 1800 and 2200", "date", "unsupported_date")
    try:
        return build_panchang(datetime.combine(req["date"], req["time"]), req["timezone"],
                              req["latitude"], req["longitude"], req["ayanamsha"], req.get("fold"))
    except TimeConversionError as exc:
        raise invalid(str(exc), "time", exc.code) from exc
    except ValueError as exc:
        raise invalid(str(exc)) from exc


def transits(req: dict) -> dict:
    """Transit positions at a chosen moment relative to a natal chart, with Saturn periods
    and slow-planet sign ingresses over the requested horizon."""
    natal = calculate(req["birth"])
    if not 1800 <= req["transit_date"].year <= 2200 - req["horizon_years"]:
        raise invalid("Transit date plus horizon must stay within 1800-2200", "transit_date",
                      "unsupported_date")
    try:
        utc = time_conversion.local_to_utc(
            datetime.combine(req["transit_date"], req["transit_time"]), req["transit_timezone"])
    except TimeConversionError as exc:
        raise invalid(str(exc), "transit_time", exc.code) from exc
    jd = time_conversion.julian_day_ut(utc)
    jd_end = jd + req["horizon_years"] * 365.25
    ayanamsha, node_type = req["birth"]["ayanamsha"], req["birth"]["node_type"]
    moon = next(g for g in natal["grahas"] if g["name"] == "Chandra")
    moon_sign, lagna_sign = moon["rashi_index"] - 1, natal["lagna"]["rashi_index"] - 1
    positions = transit_engine.snapshot(jd, moon_sign, lagna_sign, ayanamsha, node_type)
    saturn = next(p for p in positions if p["name"] == "Shani")
    periods = transit_engine.saturn_periods(moon_sign, jd, jd_end, ayanamsha)
    strip = lambda events: [{k: v for k, v in e.items() if k != "jd_ut"} for e in events]  # noqa: E731
    return {
        "category": "CALCULATED FACT",
        "label_note": "Sade Sati and Dhaiya are traditional names for Saturn's sign position counted "
                      "from the natal Moon sign. They are reported as definitions; no effect on life "
                      "events is asserted.",
        "natal_reference": {"moon_rashi": moon["rashi"], "lagna_rashi": natal["lagna"]["rashi"],
                            "birth_time_sensitivity": natal["birth_time_sensitivity"]},
        "transit_moment": {"utc": utc.strftime("%Y-%m-%d %H:%M:%S UTC"), "julian_day_ut": round(jd, 6)},
        "settings": {"ayanamsha": ayanamsha, "node_type": node_type, "houses": "whole sign",
                     "ephemeris": natal["settings"]["ephemeris"],
                     "ingress_search": "daily sampling, bisection to under one second"},
        "positions": positions,
        "transit_drishti": {
            "convention": aspects_engine.CONVENTION + " Here the aspecting grahas are the transiting ones; "
                          "the grahas listed are natal, and houses are counted from the natal Lagna.",
            "table": aspects_engine.drishti_table(
                {p["name"]: p["rashi_index"] - 1 for p in positions},
                {g["name"]: g["rashi_index"] - 1 for g in natal["grahas"]}, lagna_sign, same_chart=False)},
        "running_dasha": _running_dasha(natal, req["birth"], utc),
        "saturn_now": transit_engine.saturn_status(saturn["rashi_index"] - 1, moon_sign),
        "horizon": {"years": req["horizon_years"], "from_utc": transit_engine._iso(jd),
                    "to_utc": transit_engine._iso(jd_end)},
        "saturn_periods": periods,
        "sade_sati_spans": transit_engine.sade_sati_spans(periods),
        "ingresses": {name: strip(transit_engine.sign_ingresses(name, jd, jd_end, ayanamsha, node_type))
                      for name in ("Shani", "Guru", "Rahu")},
        "not_calculated": ["Partial aspects and aspects of Rahu/Ketu", "Ashtakavarga transit scores",
                           "Vedha and other Gochar exceptions", "Varshaphal / Tajika",
                           "Any interpretation of what a transit means"],
    }


def transit_calendar(req: dict) -> dict:
    """Every sign ingress and retrograde/direct station in one calendar year or month (UTC)."""
    natal = calculate(req["birth"])
    year, month = req["year"], req.get("month")
    if not 1800 <= year <= 2199:
        raise invalid("Year must be between 1800 and 2199", "year", "unsupported_date")
    start = datetime(year, month or 1, 1, tzinfo=timezone.utc)
    end = (datetime(year + 1, 1, 1, tzinfo=timezone.utc) if not month or month == 12
           else datetime(year, month + 1, 1, tzinfo=timezone.utc))
    if not month:
        end = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
    jd0, jd1 = time_conversion.julian_day_ut(start), time_conversion.julian_day_ut(end)
    ayanamsha, node_type = req["birth"]["ayanamsha"], req["birth"]["node_type"]
    moon = next(g for g in natal["grahas"] if g["name"] == "Chandra")
    events = transit_engine.calendar(jd0, jd1, moon["rashi_index"] - 1, natal["lagna"]["rashi_index"] - 1,
                                     ayanamsha, node_type, req.get("include_moon", False))
    return {
        "category": "CALCULATED FACT",
        "period": {"from_utc": start.strftime("%Y-%m-%d %H:%M:%S UTC"), "to_utc": end.strftime("%Y-%m-%d %H:%M:%S UTC")},
        "natal_reference": {"moon_rashi": moon["rashi"], "lagna_rashi": natal["lagna"]["rashi"],
                            "birth_time_sensitivity": natal["birth_time_sensitivity"]},
        "settings": {"ayanamsha": ayanamsha, "node_type": node_type, "houses": "whole sign",
                     "ephemeris": natal["settings"]["ephemeris"],
                     "search": "daily sampling (Moon: 2.4 hours); ingresses bisected to under a second, "
                               "stations to under a minute"},
        "moon_included": bool(req.get("include_moon", False)),
        "events": [{k: v for k, v in e.items() if k != "jd_ut"} for e in events],
        "note": "Times are UTC. A station is the moment the apparent motion in longitude changes direction. "
                "An eclipse is listed at its greatest phase anywhere on Earth; for a lunar eclipse the sign is the "
                "Moon's, for a solar eclipse the Sun's. "
                "This is a list of astronomical events; no meaning is attached to any of them.",
        "not_calculated": ["Combustion, planetary war", "Where on Earth an eclipse is visible (only the moment of "
                           "greatest eclipse is given)", "Vedha and other Gochar exceptions",
                           "Any interpretation of what a transit means"],
    }


def varshaphal(req: dict) -> dict:
    """The sidereal solar return nearest to the birthday in a given year, its chart, and the Muntha."""
    birth = req["birth"]
    natal = calculate(birth)
    year = req["year"]
    by = birth["birth_date"].year
    if not by < year <= by + 120 or not 1800 <= year <= 2199:
        raise invalid("Year must be after the birth year, at most 120 years later, and within 1800-2199", "year")
    ayanamsha, node_type = birth["ayanamsha"], birth["node_type"]
    jd_birth = time_conversion.julian_day_ut(
        datetime.strptime(natal["input"]["utc_datetime"], "%Y-%m-%d %H:%M:%S UTC").replace(tzinfo=timezone.utc))
    target = ephemeris.sidereal_longitude(jd_birth, "Surya", ayanamsha, node_type)[0]
    try:
        guess = datetime(year, birth["birth_date"].month, birth["birth_date"].day, tzinfo=timezone.utc)
    except ValueError:                                   # 29 February in a common year
        guess = datetime(year, 3, 1, tzinfo=timezone.utc)
    t = time_conversion.julian_day_ut(guess)
    for _ in range(30):
        lon, speed = ephemeris.sidereal_longitude(t, "Surya", ayanamsha, node_type)
        diff = (lon - target + 180.0) % 360.0 - 180.0
        if abs(diff) < 1e-8:
            break
        t -= diff / speed
    utc = transit_engine.jd_to_utc(t).replace(microsecond=0)
    place = {"latitude": req.get("latitude", birth["latitude"]), "longitude": req.get("longitude", birth["longitude"]),
             "timezone": req.get("timezone") or birth["timezone"]}
    try:
        chart = build_kundali(utc.replace(tzinfo=None), "UTC", place["latitude"], place["longitude"], ayanamsha, node_type)
    except ValueError as exc:
        raise invalid(str(exc)) from exc
    from zoneinfo import ZoneInfo
    try:
        local = utc.astimezone(ZoneInfo(place["timezone"]))
    except Exception as exc:
        raise invalid("Unknown time zone", "timezone") from exc
    completed = year - by
    v_lagna = chart["lagna"]["rashi_index"] - 1
    muntha = (natal["lagna"]["rashi_index"] - 1 + completed) % 12
    from astrology_engine.constants import RASHIS
    return {
        "category": "CALCULATED FACT",
        "return_moment": {"utc": utc.strftime("%Y-%m-%d %H:%M:%S UTC"), "local": local.strftime("%Y-%m-%d %H:%M:%S"),
                          "timezone": place["timezone"]},
        "years_completed": completed,
        "natal_sun_longitude": round(target, 6),
        "return_sun_longitude": round(ephemeris.sidereal_longitude(t, "Surya", ayanamsha, node_type)[0], 6),
        "place": place,
        "varsha_lagna": chart["lagna"],
        "grahas": [{k: g[k] for k in ("name", "rashi", "degree_in_rashi", "house", "retrograde")} for g in chart["grahas"]],
        "d1_houses": chart["d1_houses"],
        "muntha": {"rashi": RASHIS[muntha], "rashi_index": muntha + 1, "house_from_varsha_lagna": (muntha - v_lagna) % 12 + 1,
                   "rule": "natal Lagna sign advanced one sign for each completed year"},
        "settings": {"ayanamsha": ayanamsha, "node_type": node_type, "zodiac": "sidereal",
                     "search": "Newton iteration on the Sun's sidereal longitude, to about 0.001 seconds of time"},
        "notes": ["The return is the one nearest to the birthday in the requested year; for a birthday near 1 January "
                  "it can fall in the previous calendar year.",
                  "The chart uses the birth place unless another place is given; traditions differ on which place to use."],
        "not_calculated": ["Year lord (Varsheshwara) and Panchadhikari", "Sahams", "Tajika aspects and yogas",
                           "Mudda dasha", "Any reading of the year"],
    }


def _running_dasha(natal: dict, birth: dict, at_utc: datetime) -> dict:
    moon = next(g for g in natal["grahas"] if g["name"] == "Chandra")
    birth_utc = datetime.strptime(natal["input"]["utc_datetime"], "%Y-%m-%d %H:%M:%S UTC")
    try:
        out = dasha_engine.running(moon["longitude"], birth_utc, at_utc.replace(tzinfo=None),
                                   moon["speed_deg_per_day"], birth["birth_time_uncertainty_minutes"])
    except ValueError as exc:
        return {"available": False, "reason": str(exc)}
    for row in out["levels"]:
        del row["start_utc"], row["end_utc"]
    return {"available": True, **out}


def running_dasha(req: dict) -> dict:
    """The five nested Vimshottari periods at a chosen moment."""
    natal = calculate(req["birth"])
    try:
        utc = time_conversion.local_to_utc(datetime.combine(req["at_date"], req["at_time"]), req["at_timezone"])
    except TimeConversionError as exc:
        raise invalid(str(exc), "at_time", exc.code) from exc
    out = _running_dasha(natal, req["birth"], utc)
    if not out["available"]:
        raise invalid(out["reason"], "at_date", "outside_dasha_cycle")
    return {"category": "CALCULATED FACT", "birth_time_sensitivity": natal["birth_time_sensitivity"], **out,
            "note": "Period lengths follow the proportional Vimshottari rule at every level. No meaning is "
                    "attached to any period."}


def calculation_hash(result: dict) -> str:
    """SHA-256 over the canonical JSON of inputs, settings and all calculated values."""
    return hashlib.sha256(json.dumps(result, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def save(conn: sqlite3.Connection, owner_id: str, result: dict, persona_id: str | None) -> dict:
    if persona_id is not None:
        persona.latest_version(conn, owner_id, persona_id)  # ownership check
    rid, digest = db.new_id(), calculation_hash(result)
    conn.execute("INSERT INTO chart_runs(id,owner_id,persona_id,input,settings,result,calculation_hash,"
                 "created_at) VALUES(?,?,?,?,?,?,?,?)",
                 (rid, owner_id, persona_id, json.dumps(result["input"]), json.dumps(result["settings"]),
                  json.dumps(result, ensure_ascii=False), digest, db.now()))
    db.audit(conn, owner_id, "chart.save", "chart_run", rid)
    return {"chart_run_id": rid, "calculation_hash": digest}


def get(conn: sqlite3.Connection, owner_id: str, run_id: str) -> dict:
    r = db.one(conn, "SELECT * FROM chart_runs WHERE id=? AND owner_id=?", (run_id, owner_id))
    if not r:
        raise not_found("Chart run")
    return {"chart_run_id": r["id"], "persona_id": r["persona_id"], "created_at": r["created_at"],
            "calculation_hash": r["calculation_hash"], "result": json.loads(r["result"])}


def list_runs(conn: sqlite3.Connection, owner_id: str, persona_id: str | None = None) -> list[dict]:
    sql = ("SELECT c.id AS chart_run_id, c.persona_id, p.alias AS persona_alias, c.input, c.settings, "
           "c.calculation_hash, c.created_at FROM chart_runs c LEFT JOIN personas p ON p.id=c.persona_id "
           "WHERE c.owner_id=?")
    args: tuple = (owner_id,)
    if persona_id:
        sql, args = sql + " AND c.persona_id=?", (owner_id, persona_id)
    out = db.rows(conn, sql + " ORDER BY c.created_at DESC", args)
    for r in out:
        r["input"], r["settings"] = json.loads(r["input"]), json.loads(r["settings"])
    return out
