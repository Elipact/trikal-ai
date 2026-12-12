"""Service layer for KP, the further Vedic calculations and Western charts."""
from __future__ import annotations

from datetime import date, datetime, time

from astrology_engine import analysis, extras, kp, western
from astronomy_engine import ephemeris, time_conversion
from astronomy_engine.time_conversion import TimeConversionError
from core.errors import invalid
from services import charts


def _jd(d: date, t: time, tz: str, fold=None) -> tuple[float, float]:
    try:
        local = datetime.combine(d, t)
        utc = time_conversion.local_to_utc(local, tz, fold)
        return time_conversion.julian_day_ut(utc), time_conversion.utc_offset_hours(local, tz, fold)
    except TimeConversionError as exc:
        raise invalid(str(exc), "time", exc.code) from exc


def _grahas(jd: float, ayanamsha: str, node_type: str = "mean") -> list[dict]:
    return [{"name": p.name, "longitude": p.longitude, "speed": p.speed, "retrograde": p.retrograde}
            for p in ephemeris.sidereal_positions(jd, ayanamsha, node_type)]


def kp_chart(birth: dict, kp_ayanamsha: str = "kp") -> dict:
    jd, offset = _jd(birth["birth_date"], birth["birth_time"], birth["timezone"], birth.get("fold"))
    lat, lon = birth["latitude"], birth["longitude"]
    grahas = _grahas(jd, kp_ayanamsha, birth.get("node_type", "mean"))
    cusps = kp.placidus_cusps(jd, lat, lon, kp_ayanamsha)
    weekday = extras._day_frame(jd, lat, lon, offset)["weekday"]
    moon = next(g for g in grahas if g["name"] == "Chandra")
    out = {"category": "CALCULATED FACT", "ayanamsha": kp_ayanamsha, "ayanamsha_note": ephemeris.AYANAMSHA_NOTES[kp_ayanamsha],
           "house_system": cusps["system"], **kp.table(grahas, cusps["cusps"]),
           "significators": kp.significators(grahas, cusps["cusps"]),
           "ruling_planets_at_birth": kp.ruling_planets(weekday, cusps["cusps"][0], moon["longitude"], grahas),
           "note": "Sub lords use exact proportional division (Vimshottari years / 120). Interpretation is not given."}
    if birth.get("birth_time_accuracy", "exact") != "exact":
        out["warning"] = "Cusp sub lords change every few minutes of birth time; with an inexact time they are not reliable."
    return out


def kp_horary(req: dict) -> dict:
    jd, offset = _jd(req["date"], req["time"], req["timezone"], req.get("fold"))
    try:
        h = kp.horary_cusps(req["number"], jd, req["latitude"], req["kp_ayanamsha"])
    except ValueError as exc:
        raise invalid(str(exc), "number") from exc
    grahas = _grahas(jd, req["kp_ayanamsha"])
    weekday = extras._day_frame(jd, req["latitude"], req["longitude"], offset)["weekday"]
    moon = next(g for g in grahas if g["name"] == "Chandra")
    return {"category": "CALCULATED FACT", "number": req["number"], "division": h["division"], **kp.table(grahas, h["cusps"]),
            "significators": kp.significators(grahas, h["cusps"]),
            "ruling_planets_now": kp.ruling_planets(weekday, h["cusps"][0], moon["longitude"], grahas),
            "method": "Ascendant set to the start of the chosen division; Placidus cusps solved from sidereal time for the "
                      "question's latitude; planets at the moment of the question."}


def vedic_extras(birth: dict) -> dict:
    natal = charts.calculate(birth)
    try:
        out = extras.all_extras(natal, birth["ayanamsha"])
    except ValueError as exc:
        raise invalid(str(exc)) from exc
    tc = natal["birth_time_confidence"]
    out["category"] = "CALCULATED FACT"
    out["birth_time_note"] = ("Upagrahas from the Lagna (Gulika, Mandi and others), Arudhas and Ashtakavarga use the "
                              "Lagna; with an inexact birth time they may differ." if tc["lagna"] != "reliable" else None)
    return out


def western_chart(birth: dict, house_system: str) -> dict:
    jd, _ = _jd(birth["birth_date"], birth["birth_time"], birth["timezone"], birth.get("fold"))
    out = western.chart(jd, birth["latitude"], birth["longitude"], house_system)
    out["category"] = "CALCULATED FACT"
    out["note"] = ("Tropical zodiac (Western). The Vedic chart uses the sidereal zodiac, about 24 degrees apart, so signs "
                   "usually differ. Both are reported by their own system.")
    if birth.get("birth_time_accuracy", "exact") != "exact":
        out["warning"] = "Houses, the Ascendant, the MC and the lots need an exact birth time."
    return out


def synastry(a: dict, b: dict) -> dict:
    ja, _ = _jd(a["birth_date"], a["birth_time"], a["timezone"], a.get("fold"))
    jb, _ = _jd(b["birth_date"], b["birth_time"], b["timezone"], b.get("fold"))
    pa, pb = western.positions(ja), western.positions(jb)
    lat, lon = western.davison_place(a["latitude"], a["longitude"], b["latitude"], b["longitude"])
    jm = (ja + jb) / 2
    dav = western.positions(jm)
    try:
        dh = western.houses(jm, max(-66.0, min(66.0, lat)), lon, "placidus")
    except Exception:  # noqa: BLE001
        dh = None
    return {"category": "CALCULATED FACT", "inter_aspects": western.aspects(pa[:10], pb[:10], majors_only=True),
            "composite": western.composite(pa[:10], pb[:10]),
            "davison": {"place": {"latitude": round(lat, 4), "longitude": round(lon, 4)}, "julian_day_ut": jm,
                        "positions": dav, "ascendant": dh and western.describe(dh["ascendant"])},
            "note": "Inter-aspects: person A's planet to person B's planet, major aspects only. Composite: short-arc midpoints. "
                    "Davison: the chart of the mid-moment at the great-circle midpoint. No compatibility score is given."}


def progressions(birth: dict, target: date) -> dict:
    jd, _ = _jd(birth["birth_date"], birth["birth_time"], birth["timezone"], birth.get("fold"))
    jt, _ = _jd(target, time(12, 0), birth["timezone"])
    if jt <= jd:
        raise invalid("The target date must be after the birth", "target_date")
    out = western.progressions(jd, jt, birth["latitude"], birth["longitude"])
    out["category"] = "CALCULATED FACT"
    out["method"] = western.__doc__.split("Secondary progressions:")[1].strip()
    return out


def chart_analysis(birth: dict) -> dict:
    natal = charts.calculate(birth)
    ok = natal["birth_time_confidence"]["lagna"] == "reliable"
    sav = extras.ashtakavarga(natal)["sarvashtakavarga"]["by_house"]
    return {"category": "TRADITION APPLIED TO CALCULATED FACTS", "lagna_reliable": ok,
            "dignity": [{"graha": g["name"], **analysis.dignity(g["name"], g["longitude"])} for g in natal["grahas"]],
            "friendship": analysis.friendship(natal["grahas"]),
            "houses": analysis.houses(natal, sav) if ok else None, "house_rule": analysis.HOUSE_RULE,
            "yogas": analysis.yogas(natal, ok),
            "note": "Yogas are listed with the exact rule applied; cancellations and strength are not judged. "
                    + ("" if ok else "House analysis and Lagna-based yogas need an exact birth time and are left out.")}
