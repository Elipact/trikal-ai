"""Janam Kundali builder: D1 (Rashi), D9 (Navamsa), Vimshottari Dasha.

Everything returned here is a calculated fact under the stated conventions.
No interpretation or prediction is produced by this module.
"""
from __future__ import annotations

from datetime import datetime

from astronomy_engine import ephemeris, time_conversion

from . import dasha
from .vargas import VARGAS, varga_sign
from . import aspects
from .constants import (SIGN_LORDS, EXALTATION, NAKSHATRAS, OWN_SIGNS, RASHIS, RASHIS_EN,
                        VIMSHOTTARI)


def rashi_index(longitude: float) -> int:
    return int((longitude % 360.0) // 30.0)


def navamsa_rashi_index(longitude: float) -> int:
    """D9 sign (standard Parashari Navamsa): each 3d20m part, counted from Mesha."""
    return varga_sign(9, longitude)


def nakshatra_index(longitude: float) -> int:
    """0-based nakshatra. Multiplying first keeps exact boundaries exact."""
    return int((longitude % 360.0) * 27.0 / 360.0) % 27


def pada_index(longitude: float) -> int:
    """0-based pada counted across the whole zodiac (0..107)."""
    return int((longitude % 360.0) * 108.0 / 360.0) % 108


def nakshatra_info(longitude: float) -> dict:
    lon = longitude % 360.0
    idx = nakshatra_index(lon)
    pada = pada_index(lon) % 4 + 1
    return {"index": idx + 1, "name": NAKSHATRAS[idx], "pada": pada,
            "lord": VIMSHOTTARI[idx % 9][0]}


def format_dms(deg: float) -> str:
    total = round(deg * 3600)
    d, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{d:02d}°{m:02d}'{s:02d}\""


def sign_dignity(name: str, rashi: int) -> str | None:
    if name not in EXALTATION:
        return None  # Rahu/Ketu dignity is school-dependent; not assigned.
    if rashi == EXALTATION[name]:
        return "exalted (uccha)"
    if rashi == (EXALTATION[name] + 6) % 12:
        return "debilitated (neecha)"
    if rashi in OWN_SIGNS[name]:
        return "own sign (swakshetra)"
    return None


def _point(longitude: float, lagna_rashi: int) -> dict:
    r = rashi_index(longitude)
    d9 = navamsa_rashi_index(longitude)
    return {
        "longitude": round(longitude, 6),
        "rashi_index": r + 1,
        "rashi": RASHIS[r],
        "rashi_en": RASHIS_EN[r],
        "degree_in_rashi": format_dms(longitude % 30.0),
        "nakshatra": nakshatra_info(longitude),
        "house": (r - lagna_rashi) % 12 + 1,
        "navamsa_rashi_index": d9 + 1,
        "navamsa_rashi": RASHIS[d9],
    }


def _sensitivity(jd: float, lat: float, lon: float, ayanamsha: str,
                 node_type: str, minutes: float) -> dict:
    """Which chart features change across the stated birth-time uncertainty."""
    if minutes <= 0:
        return {"uncertainty_minutes": 0, "checked": False,
                "note": "Birth time treated as exact; no sensitivity check run."}
    delta = minutes / 1440.0
    lagnas, moons = [], []
    for t in (jd - delta, jd, jd + delta):
        lagnas.append(ephemeris.sidereal_ascendant(t, lat, lon, ayanamsha))
        moons.append(ephemeris.sidereal_positions(t, ayanamsha, node_type)[1].longitude)
    stable = lambda vals: len(set(vals)) == 1  # noqa: E731
    return {
        "uncertainty_minutes": minutes,
        "checked": True,
        "lagna_rashi_stable": stable([rashi_index(x) for x in lagnas]),
        "navamsa_lagna_stable": stable([navamsa_rashi_index(x) for x in lagnas]),
        "moon_nakshatra_stable": stable([nakshatra_index(m) for m in moons]),
        "moon_pada_stable": stable([pada_index(m) for m in moons]),
        "moon_rashi_stable": stable([rashi_index(m) for m in moons]),
        "lagna_range": [format_dms(lagnas[0] % 30) + " " + RASHIS[rashi_index(lagnas[0])],
                        format_dms(lagnas[2] % 30) + " " + RASHIS[rashi_index(lagnas[2])]],
        "note": "Checked at the earliest, stated and latest times only.",
    }


MANGAL_HOUSES = {"north": (1, 4, 7, 8, 12), "south": (1, 2, 4, 7, 8, 12)}
ACCURACY = ("exact", "approximate", "unknown")


def sign_lord_relation(name: str, rashi: int) -> str | None:
    """Natural (naisargika) relation of a graha to the lord of the sign it occupies."""
    from .matching import ENEMIES, FRIENDS
    if name not in FRIENDS:
        return None
    lord = SIGN_LORDS[rashi]
    if lord == name:
        return "own"
    return "friendly" if lord in FRIENDS[name] else "enemy" if lord in ENEMIES[name] else "neutral"


def equal_bhavas(lagna_lon: float, grahas: list[dict]) -> dict:
    """Equal bhavas of 30 degrees with the Lagna degree as the middle (madhya) of the 1st bhava."""
    rows = []
    for h in range(12):
        mid = (lagna_lon + 30.0 * h) % 360.0
        start, end = (mid - 15.0) % 360.0, (mid + 15.0) % 360.0
        rows.append({"bhava": h + 1, "start": format_dms(start % 30) + " " + RASHIS[rashi_index(start)],
                     "madhya": format_dms(mid % 30) + " " + RASHIS[rashi_index(mid)],
                     "end": format_dms(end % 30) + " " + RASHIS[rashi_index(end)], "grahas": []})
    placement = {}
    for g in grahas:
        h = int(((g["longitude"] - lagna_lon + 15.0) % 360.0) // 30.0)
        rows[h]["grahas"].append(g["name"])
        placement[g["name"]] = h + 1
    return {"system": "equal bhava (Lagna degree is the middle of the 1st bhava; each bhava spans 30 degrees)",
            "bhavas": rows, "graha_bhava": placement,
            "differs_from_whole_sign": [g["name"] for g in grahas if placement[g["name"]] != g["house"]]}


def sripati_bhavas(madhyas: list[float], grahas: list[dict]) -> dict:
    """Bhava Chalit by Sripati: the bhava madhyas are the Lagna, the MC, their opposites and the points
    that trisect each quadrant (the Porphyry cusps); a bhava begins and ends at the sandhis, which lie
    halfway between neighbouring madhyas."""
    def mid(a: float, b: float) -> float:
        return (a + ((b - a) % 360.0) / 2.0) % 360.0
    sandhis = [mid(madhyas[h - 1], madhyas[h]) for h in range(12)]  # sandhis[h] = start of bhava h+1
    rows = []
    for h in range(12):
        start, end = sandhis[h], sandhis[(h + 1) % 12]
        rows.append({"bhava": h + 1, "start": format_dms(start % 30) + " " + RASHIS[rashi_index(start)],
                     "madhya": format_dms(madhyas[h] % 30) + " " + RASHIS[rashi_index(madhyas[h])],
                     "end": format_dms(end % 30) + " " + RASHIS[rashi_index(end)],
                     "span_degrees": round((end - start) % 360.0, 4), "grahas": []})
    placement = {}
    for g in grahas:
        for h in range(12):
            start, end = sandhis[h], sandhis[(h + 1) % 12]
            if (g["longitude"] - start) % 360.0 < (end - start) % 360.0:
                rows[h]["grahas"].append(g["name"])
                placement[g["name"]] = h + 1
                break
    return {"system": "Bhava Chalit (Sripati): madhyas from the Lagna, MC and quadrant trisection; "
                      "bhavas run from sandhi to sandhi",
            "bhavas": rows, "graha_bhava": placement,
            "differs_from_whole_sign": [g["name"] for g in grahas if placement[g["name"]] != g["house"]]}


def mangal_dosha(grahas: list[dict]) -> dict:
    """Mangala's house counted from the Lagna, the Moon and Venus, under the two common house lists."""
    by = {g["name"]: g for g in grahas}
    mars = by["Mangala"]["rashi_index"]
    refs = {"lagna": by["Mangala"]["house"],
            "chandra": (mars - by["Chandra"]["rashi_index"]) % 12 + 1,
            "shukra": (mars - by["Shukra"]["rashi_index"]) % 12 + 1}
    result = {conv: {ref: house in houses for ref, house in refs.items()} for conv, houses in MANGAL_HOUSES.items()}
    return {"mangala_house_from": refs, "present": result,
            "conventions": {"north": "houses 1, 4, 7, 8, 12", "south": "houses 1, 2, 4, 7, 8, 12 (adds the 2nd)"},
            "note": "Counted by whole signs. Texts list many cancellations (for example Mangala in its own sign or "
                    "exaltation, or the same placement in both charts of a couple); they are not evaluated here. "
                    "The tradition itself treats this as one factor among many; it is not a forecast.",
            "category": "TRADITIONAL CALCULATION"}


def time_confidence(accuracy: str, sensitivity: dict) -> dict:
    """What can be relied on, given how well the birth time is known."""
    if accuracy == "exact":
        return {"accuracy": accuracy, "lagna": "reliable", "houses": "reliable", "moon_sign": "reliable",
                "moon_nakshatra": "reliable", "dasha_dates": "reliable",
                "note": "The birth time is treated as exact (to the minute)."}
    lag = sensitivity.get("lagna_rashi_stable")
    nak = sensitivity.get("moon_nakshatra_stable")
    sign_stable = sensitivity.get("moon_rashi_stable")
    out = {"accuracy": accuracy,
           "lagna": "reliable" if lag else "not reliable",
           "houses": "reliable" if lag else "not reliable (they follow the Lagna)",
           "moon_sign": "reliable" if sign_stable else "not reliable",
           "moon_nakshatra": "reliable" if nak else "not reliable",
           "dasha_dates": "approximate (the Moon moves about 13 degrees a day; dasha balance shifts with it)"}
    if accuracy == "unknown":
        out["note"] = ("Birth time unknown: the chart is cast for the stated time and every feature that changes over the "
                       "whole day is marked not reliable. Use the Moon-sign (Chandra) chart rather than the Lagna chart.")
    else:
        out["note"] = (f"Birth time approximate (plus or minus {sensitivity.get('uncertainty_minutes')} minutes): features "
                       "that change inside that window are marked not reliable.")
    return out


def build_kundali(
    local_datetime: datetime,
    tz_name: str,
    latitude: float,
    longitude: float,
    ayanamsha: str = "lahiri",
    node_type: str = "mean",
    birth_time_uncertainty_minutes: float = 0.0,
    fold: int | None = None,
    birth_time_accuracy: str = "exact",
) -> dict:
    if birth_time_accuracy not in ACCURACY:
        raise ValueError(f"birth_time_accuracy must be one of {ACCURACY}")
    if birth_time_accuracy == "unknown":
        birth_time_uncertainty_minutes = 720.0  # the whole day either side
    elif birth_time_accuracy == "approximate" and birth_time_uncertainty_minutes <= 0:
        birth_time_uncertainty_minutes = 30.0
    utc = time_conversion.local_to_utc(local_datetime, tz_name, fold)
    jd = time_conversion.julian_day_ut(utc)

    lagna_lon = ephemeris.sidereal_ascendant(jd, latitude, longitude, ayanamsha)
    lagna_rashi = rashi_index(lagna_lon)
    lagna = _point(lagna_lon, lagna_rashi)

    positions = ephemeris.sidereal_positions(jd, ayanamsha, node_type)
    grahas = []
    for p in positions:
        g = {"name": p.name, "english": p.english, **_point(p.longitude, lagna_rashi)}
        g["latitude"] = round(p.latitude, 6)
        g["speed_deg_per_day"] = round(p.speed, 6)
        # Nodes are always retrograde in mean motion; flag only true planets.
        g["retrograde"] = p.retrograde if p.name not in ("Rahu", "Ketu") else None
        g["dignity"] = sign_dignity(p.name, rashi_index(p.longitude))
        g["sign_lord_relation"] = sign_lord_relation(p.name, rashi_index(p.longitude))
        grahas.append(g)

    def houses(key: str, lagna_sign_1based: int) -> list[dict]:
        out = []
        for h in range(12):
            sign = (lagna_sign_1based - 1 + h) % 12
            out.append({"house": h + 1, "rashi_index": sign + 1, "rashi": RASHIS[sign],
                        "grahas": [g["name"] for g in grahas if g[key] == sign + 1]})
        return out

    moon = next(g for g in grahas if g["name"] == "Chandra")

    sign_of = {g["name"]: g["rashi_index"] - 1 for g in grahas}
    drishti = aspects.drishti_table(sign_of, sign_of, lagna_rashi)
    quadrant = ephemeris.sidereal_quadrant_cusps(jd, latitude, longitude, ayanamsha)
    by_name = {g["name"]: g for g in grahas}
    lagna_lord = SIGN_LORDS[lagna_rashi]

    vargas = {}
    for n, (vname, method) in sorted(VARGAS.items()):
        v_lagna = varga_sign(n, lagna_lon)
        placed = {p.name: varga_sign(n, p.longitude) for p in positions}
        vargas[f"D{n}"] = {
            "name": vname, "method": method,
            "lagna_rashi_index": v_lagna + 1, "lagna_rashi": RASHIS[v_lagna],
            "placements": {name: s + 1 for name, s in placed.items()},
            "houses": [{"house": h + 1, "rashi_index": (v_lagna + h) % 12 + 1,
                        "rashi": RASHIS[(v_lagna + h) % 12],
                        "grahas": [name for name, s in placed.items() if s == (v_lagna + h) % 12]}
                       for h in range(12)],
        }

    sens = _sensitivity(jd, latitude, longitude, ayanamsha, node_type, birth_time_uncertainty_minutes)
    return {
        "category": "CALCULATED FACT",
        "input": {
            "birth_time_accuracy": birth_time_accuracy,
            "local_datetime": local_datetime.isoformat(sep=" "),
            "timezone": tz_name,
            "fold": fold,
            "utc_offset_hours": time_conversion.utc_offset_hours(local_datetime, tz_name, fold),
            "utc_datetime": utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "julian_day_ut": round(jd, 6),
            "latitude": latitude,
            "longitude": longitude,
        },
        "settings": {
            "zodiac": "sidereal",
            "ayanamsha": ayanamsha,
            "ayanamsha_value": format_dms(ephemeris.ayanamsha_value(jd, ayanamsha)),
            "node_type": node_type,
            "house_system": "whole sign (rashi = bhava)",
            "navamsa_method": "standard Parashari D9",
            "ephemeris": ephemeris.EPHEMERIS_NAME,
        },
        "lagna": lagna,
        "grahas": grahas,
        "d1_houses": houses("rashi_index", lagna["rashi_index"]),
        "d9_houses": houses("navamsa_rashi_index", lagna["navamsa_rashi_index"]),
        "graha_drishti": {
            "convention": "Parashari full sign aspects in D1: every graha aspects the 7th sign from itself; "
                          "Mangala also the 4th and 8th, Guru the 5th and 9th, Shani the 3rd and 10th. "
                          "Aspects of Rahu and Ketu are not assigned.",
            "table": drishti,
            "partial_convention": aspects.PARTIAL_CONVENTION,
            "partial": aspects.partial_drishti(sign_of, lagna_rashi)},
        "vargas": vargas,
        "varga_school": "Parashari Shodashavarga (standard rules; other schools' variants not implemented)",
        "vimshottari_dasha": dasha.vimshottari(moon["longitude"], utc),
        "yogini_dasha": dasha.yogini(moon["longitude"], utc),
        "ashtottari_dasha": {**dasha.ashtottari(moon["longitude"], utc),
                             "applicability": dasha.ashtottari_applicability(
                                 lagna_rashi + 1, lagna_lord, by_name[lagna_lord]["rashi_index"],
                                 by_name["Rahu"]["rashi_index"])},
        "birth_time_sensitivity": sens,
        "birth_time_confidence": time_confidence(birth_time_accuracy, sens),
        "equal_bhava": equal_bhavas(lagna_lon, grahas),
        "bhava_chalit": sripati_bhavas(quadrant["cusps"], grahas),
        "mangal_dosha": mangal_dosha(grahas),
        "not_calculated": [
            "Varga variants of other schools", "Vimshopaka Bala", "Shadbala / Ashtakavarga",
            "Yogas and Doshas other than Mangal Dosha", "Combustion", "Rahu/Ketu aspects", "Chara dasha",
            "Degree-level dignity (Moolatrikona, exact exaltation degree)",
            "Any interpretation or prediction",
        ],
    }
