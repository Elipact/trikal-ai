"""Panchang: Tithi, Vara, Nakshatra, Yoga, Karana, with sunrise and sunset.

Everything here is a calculated fact under the stated conventions. No
auspicious/inauspicious judgement (Muhurta) is produced.

Formulas (MASTER_SPEC section 12):
  tithi  = floor(norm(Moon - Sun) / 12)            30 per lunar month
  karana = floor(norm(Moon - Sun) / 6)             60 per lunar month
  yoga   = floor(norm(Moon + Sun) / (360/27))      sidereal longitudes
  nakshatra = floor(Moon / (360/27))               sidereal longitude

Conventions:
  - The lunar month is counted from new moon (amanta): tithi 1-15 Shukla, 16-30 Krishna.
  - Karana sequence: half-tithi 0 is Kimstughna; half-tithis 1-56 repeat the seven
    movable karanas eight times; 57, 58, 59 are Shakuni, Chatushpada, Naga.
  - The Vara (weekday) runs from sunrise to the next sunrise at the given place.
  - End times are found numerically to within one second of the ephemeris values.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Callable

from . import muhurta
from astronomy_engine import ephemeris, time_conversion

from .constants import NAKSHATRAS

TITHI_NAMES = ["Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami", "Shashthi", "Saptami",
               "Ashtami", "Navami", "Dashami", "Ekadashi", "Dwadashi", "Trayodashi", "Chaturdashi"]
YOGAS = ["Vishkambha", "Priti", "Ayushman", "Saubhagya", "Shobhana", "Atiganda", "Sukarma",
         "Dhriti", "Shula", "Ganda", "Vriddhi", "Dhruva", "Vyaghata", "Harshana", "Vajra",
         "Siddhi", "Vyatipata", "Variyana", "Parigha", "Shiva", "Siddha", "Sadhya", "Shubha",
         "Shukla", "Brahma", "Indra", "Vaidhriti"]
MOVABLE_KARANAS = ["Bava", "Balava", "Kaulava", "Taitila", "Gara", "Vanija", "Vishti"]
VARAS = ["Somavara", "Mangalavara", "Budhavara", "Guruvara", "Shukravara", "Shanivara", "Ravivara"]
VARAS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
NAK_SPAN = 360.0 / 27.0
# Hora: the day (sunrise-sunset) and the night (sunset-next sunrise) are each split into 12 equal
# parts. The first hora after sunrise belongs to the weekday's lord; the rest follow the
# descending order of the seven visible grahas.
HORA_ORDER = ["Shani", "Guru", "Mangala", "Surya", "Shukra", "Budha", "Chandra"]
VARA_LORDS = ["Chandra", "Mangala", "Budha", "Guru", "Shukra", "Shani", "Surya"]   # Monday first, as VARAS
# Amanta month names, indexed so that the month beginning with the Sun in Meena is Chaitra.
MASAS = ["Chaitra", "Vaishakha", "Jyeshtha", "Ashadha", "Shravana", "Bhadrapada", "Ashvina", "Kartika",
         "Margashirsha", "Pausha", "Magha", "Phalguna"]
J2000 = datetime(2000, 1, 1, 12, tzinfo=timezone.utc)
SECOND = 1.0 / 86400.0


def tithi_info(index: int) -> dict:
    """index 0..29 counted from new moon."""
    paksha = "Shukla" if index < 15 else "Krishna"
    n = index % 15
    name = TITHI_NAMES[n] if n < 14 else ("Purnima" if index == 14 else "Amavasya")
    return {"number": index + 1, "paksha": paksha, "name": name}


def karana_name(index: int) -> str:
    """index 0..59: half-tithis counted from new moon."""
    if index == 0:
        return "Kimstughna"
    if index >= 57:
        return ["Shakuni", "Chatushpada", "Naga"][index - 57]
    return MOVABLE_KARANAS[(index - 1) % 7]


def _jd_to_utc(jd: float) -> datetime:
    return J2000 + timedelta(days=jd - 2451545.0)


def _end_of_segment(angle: Callable[[float], float], jd: float, span: float) -> float:
    """JD at which ``angle`` (degrees, steadily increasing) next reaches a multiple of ``span``."""
    def progress(t: float) -> float:
        # Degrees travelled since the instant asked about; small and positive going forward.
        return (angle(t) - start + 180.0) % 360.0 - 180.0
    start = angle(jd)
    remaining = span - (start % span)
    lo, hi = jd, jd + 0.05
    while progress(hi) < remaining:
        lo, hi = hi, hi + 0.05
        if hi - jd > 3.0:  # every segment here lasts well under three days
            raise RuntimeError("segment end not found")
    while hi - lo > SECOND / 4:
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if progress(mid) < remaining else (lo, mid)
    return hi


def new_moon(jd: float, forward: bool, ayanamsha: str = "lahiri") -> float:
    """JD of the next (or previous) new moon: Moon - Sun = 0, to under a second."""
    def elong(t: float) -> float:
        sun, moon = ephemeris.sun_moon_sidereal(t, ayanamsha)
        return (moon - sun) % 360.0
    step = 1.0 if forward else -1.0
    t, e = jd, elong(jd)
    for _ in range(40):
        t2 = t + step
        e2 = elong(t2)
        if (forward and e2 < e) or (not forward and e2 > e):
            lo, hi = (t, t2) if forward else (t2, t)
            break
        t, e = t2, e2
    else:
        raise RuntimeError("new moon not found")
    while hi - lo > SECOND:
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if elong(mid) > 180.0 else (lo, mid)
    return hi


def lunar_month(jd: float, ayanamsha: str = "lahiri") -> dict:
    """The amanta lunar month containing ``jd``, named by the Sun's sign at the new moon that begins it.
    A month during which the Sun changes no sign is adhika (it shares the next month's name)."""
    start, end = new_moon(jd, False, ayanamsha), new_moon(jd, True, ayanamsha)
    s0 = int(ephemeris.sun_moon_sidereal(start, ayanamsha)[0] // 30.0)
    s1 = int(ephemeris.sun_moon_sidereal(end, ayanamsha)[0] // 30.0)
    steps = (s1 - s0) % 12
    return {"name": MASAS[(s0 + 1) % 12], "adhika": steps == 0, "kshaya_masa_case": steps == 2,
            "start_jd": start, "end_jd": end, "sun_rashi_index_at_start": s0}


def horas(sunrise: float, sunset: float, next_sunrise: float, weekday: int) -> list[dict]:
    first = HORA_ORDER.index(VARA_LORDS[weekday])
    out = []
    for i in range(24):
        a, b = ((sunrise + (sunset - sunrise) * i / 12, sunrise + (sunset - sunrise) * (i + 1) / 12) if i < 12 else
                (sunset + (next_sunrise - sunset) * (i - 12) / 12, sunset + (next_sunrise - sunset) * (i - 11) / 12))
        out.append({"number": i + 1, "part": "day" if i < 12 else "night", "lord": HORA_ORDER[(first + i) % 7],
                    "start_jd": a, "end_jd": b})
    return out


def _moon_phase(jd: float) -> dict:
    from .extras import moon_phase
    return moon_phase(jd)


def _fmt(jd: float | None, zone_offset: timedelta) -> dict | None:
    if jd is None:
        return None
    utc = _jd_to_utc(jd).replace(microsecond=0)
    return {"utc": utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "local": (utc + zone_offset).strftime("%Y-%m-%d %H:%M:%S")}


def build_panchang(local_datetime: datetime, tz_name: str, latitude: float, longitude: float,
                   ayanamsha: str = "lahiri", fold: int | None = None) -> dict:
    if not -66.0 <= latitude <= 66.0:
        raise ValueError("Latitude must be within +/-66 degrees")
    if not -180.0 <= longitude <= 180.0:
        raise ValueError("Longitude must be within +/-180 degrees")
    utc = time_conversion.local_to_utc(local_datetime, tz_name, fold)
    jd = time_conversion.julian_day_ut(utc)
    offset = local_datetime - utc.replace(tzinfo=None)  # local wall clock minus UTC

    def elongation(t: float) -> float:
        sun, moon = ephemeris.sun_moon_sidereal(t, ayanamsha)
        return (moon - sun) % 360.0

    def moon_lon(t: float) -> float:
        return ephemeris.sun_moon_sidereal(t, ayanamsha)[1]

    def yoga_sum(t: float) -> float:
        sun, moon = ephemeris.sun_moon_sidereal(t, ayanamsha)
        return (moon + sun) % 360.0

    def segment(angle: Callable[[float], float], span: float) -> tuple[int, dict]:
        index = int(angle(jd) / span) % round(360.0 / span)
        return index, _fmt(_end_of_segment(angle, jd, span), offset)

    t_idx, t_end = segment(elongation, 12.0)
    k_idx, k_end = segment(elongation, 6.0)
    n_idx, n_end = segment(moon_lon, NAK_SPAN)
    y_idx, y_end = segment(yoga_sum, NAK_SPAN)

    # Sunrise of the local civil date: the first sunrise after local midnight.
    midnight_utc = time_conversion.local_to_utc_lenient(
        local_datetime.replace(hour=0, minute=0, second=0, microsecond=0), tz_name)
    jd_midnight = time_conversion.julian_day_ut(midnight_utc)
    sunrise = ephemeris.next_sun_event(jd_midnight, latitude, longitude, rise=True)
    sunset = ephemeris.next_sun_event(sunrise if sunrise else jd_midnight, latitude, longitude, rise=False)

    def moon_event(rise: bool) -> dict | None:
        at = ephemeris.next_moon_event(jd_midnight, latitude, longitude, rise)
        if at is None:
            return None
        out = _fmt(at, offset)
        out["on_requested_date"] = out["local"][:10] == local_datetime.date().isoformat()
        return out

    if sunrise is None:
        vara = None
        vara_note = "The Sun does not rise at this place on this date; Vara is not determined."
    else:
        day = local_datetime.date() if jd >= sunrise else local_datetime.date() - timedelta(days=1)
        vara = {"name": VARAS[day.weekday()], "english": VARAS_EN[day.weekday()],
                "sunrise_date": day.isoformat()}
        vara_note = "Vara runs from sunrise to the next sunrise" + (
            "" if jd >= sunrise else "; this time is before sunrise, so the previous day's Vara applies")

    next_sunrise = ephemeris.next_sun_event(sunset, latitude, longitude, rise=True) if sunset else None
    hora_rows, sunrise_tithis = None, None
    if sunrise and sunset and next_sunrise:
        hora_rows = [{**{k: v for k, v in h.items() if not k.endswith("_jd")}, "start": _fmt(h["start_jd"], offset),
                      "end": _fmt(h["end_jd"], offset), "contains_requested_time": h["start_jd"] <= jd < h["end_jd"]}
                     for h in horas(sunrise, sunset, next_sunrise, local_datetime.date().weekday())]
        t0, t1 = int(elongation(sunrise) / 12.0) % 30, int(elongation(next_sunrise) / 12.0) % 30
        gap = (t1 - t0) % 30
        sunrise_tithis = {"at_sunrise": tithi_info(t0), "at_next_sunrise": tithi_info(t1),
                          "vriddhi": gap == 0, "kshaya_tithi": tithi_info((t0 + 1) % 30) if gap == 2 else None,
                          "note": "Vriddhi: the same tithi prevails at two successive sunrises. Kshaya: a tithi begins "
                                  "and ends between two sunrises, so it prevails at none."}
    month = lunar_month(jd, ayanamsha)
    solar_noon = ephemeris.next_sun_transit(sunrise, latitude, longitude) if sunrise else None
    time_windows = None
    if sunrise and sunset and next_sunrise:
        # Windows of the requested civil date: from its sunrise to the next sunrise.
        w = muhurta.windows(sunrise, sunset, next_sunrise, local_datetime.date().weekday())

        def span(a: float, b: float) -> dict:
            return {"start": _fmt(a, offset), "end": _fmt(b, offset), "contains_requested_time": a <= jd < b}
        time_windows = {
            "for_date": local_datetime.date().isoformat(),
            "rahu_kalam": span(*w["rahu_kalam"]), "yamaganda": span(*w["yamaganda"]),
            "gulika_kalam": span(*w["gulika_kalam"]),
            "abhijit_muhurta": {**span(*w["abhijit_muhurta"]), "wednesday": w["abhijit_on_wednesday"]},
            "choghadiya": [{k: v for k, v in c.items() if not k.endswith("_jd")} | span(c["start_jd"], c["end_jd"])
                           for c in w["choghadiya"]],
            "notes": muhurta.NOTES,
        }

    return {
        "category": "CALCULATED FACT",
        "input": {"local_datetime": local_datetime.isoformat(sep=" "), "timezone": tz_name, "fold": fold,
                  "utc_datetime": utc.strftime("%Y-%m-%d %H:%M:%S UTC"), "julian_day_ut": round(jd, 6),
                  "latitude": latitude, "longitude": longitude},
        "settings": {"ayanamsha": ayanamsha, "month_reckoning": "amanta (tithi counted from new moon)",
                     "sun_event": ephemeris.SUN_EVENT_CONVENTION,
                     "day_boundary": "sunrise to sunrise", "ephemeris": ephemeris.EPHEMERIS_NAME,
                     "end_time_precision": "about one second of the ephemeris values"},
        "tithi": {**tithi_info(t_idx), "ends": t_end},
        "vara": vara, "vara_note": vara_note,
        "nakshatra": {"number": n_idx + 1, "name": NAKSHATRAS[n_idx], "ends": n_end},
        "yoga": {"number": y_idx + 1, "name": YOGAS[y_idx], "ends": y_end},
        "karana": {"number": k_idx + 1, "name": karana_name(k_idx), "ends": k_end},
        "sunrise": _fmt(sunrise, offset), "sunset": _fmt(sunset, offset),
        "solar_noon": _fmt(solar_noon, offset) if solar_noon else None,
        "day_length_hours": round((sunset - sunrise) * 24, 4) if sunrise and sunset else None,
        "time_windows": time_windows,
        "moonrise": moon_event(True), "moonset": moon_event(False),
        "next_sunrise": _fmt(next_sunrise, offset),
        "moon_phase": _moon_phase(jd),
        "hora": hora_rows,
        "hora_note": "Day and night are each divided into 12 equal horas from sunrise and from sunset; the first hora "
                     "of the day belongs to the weekday's lord, then Shani, Guru, Mangala, Surya, Shukra, Budha, Chandra "
                     "in turn. Names only: no hora is judged good or bad here.",
        "tithi_at_sunrises": sunrise_tithis,
        "lunar_month": {"name": month["name"], "adhika": month["adhika"], "reckoning": "amanta",
                        "kshaya_masa_case": month["kshaya_masa_case"],
                        "starts": _fmt(month["start_jd"], offset), "ends": _fmt(month["end_jd"], offset),
                        "note": "Named by the Sun's sidereal sign at the new moon that begins the month (Sun in Meena "
                                "-> Chaitra). A month with no solar sign change is adhika. Purnimanta reckoning, used in "
                                "much of North India, gives the Krishna paksha the next month's name."},
        "moon_event_note": "The first moonrise and the first moonset after local midnight of the requested date. "
                           "The Moon rises about 50 minutes later each day, so on some dates one of them falls "
                           "on the next civil date (on_requested_date is then false), and moonset can come before "
                           "moonrise.",
        "local_time_note": "Local times use the UTC offset in force at the requested instant.",
        "not_calculated": ["Event-specific muhurta selection (marriage, travel and so on)",
                           "Samvatsara names (60-year cycle; regions count it differently)", "Purnimanta month names",
                           "Any auspiciousness judgement"],
    }
