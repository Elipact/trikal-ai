"""Vimshottari Dasha from the Moon's sidereal longitude: Mahadasha, Antardasha, Pratyantardasha.

Conventions:
- One Dasha year = 365.25 days. Other software may use a different year length
  (e.g. 360 days or the tropical year), which shifts dates slightly.
- A sub-period lasts parent length x sub-lord years / 120, and the sequence of
  sub-periods starts from the parent's own lord.
- The last sub-period ends exactly when its parent ends (no rounding drift).
- The 120-year cycle is a counting scheme, not a statement about lifespan.
The full table stops at Pratyantardasha. Sookshma and Prana (6,561 and 59,049 rows) are not
tabulated; `running()` works out all five levels for one chosen moment instead.

Every Dasha date moves with the Moon's longitude at birth, so an error in the birth time shifts
the whole timeline. `running()` reports that shift per minute of birth-time error and marks the
levels that are shorter than the stated uncertainty can resolve.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from .constants import VIMSHOTTARI, VIMSHOTTARI_TOTAL_YEARS

DAYS_PER_YEAR = 365.25
LEVEL_KEYS = ["antardashas", "pratyantardashas"]


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M UTC")


def _subperiods(start: datetime, end: datetime, years: float, lord_idx: int, depth: int) -> list[dict]:
    out, s = [], start
    for j in range(9):
        idx = (lord_idx + j) % 9
        lord, lord_years = VIMSHOTTARI[idx]
        length = years * lord_years / VIMSHOTTARI_TOTAL_YEARS
        e = end if j == 8 else s + timedelta(days=length * DAYS_PER_YEAR)
        period = {"lord": lord, "start": _iso(s), "end": _iso(e)}
        if depth + 1 < len(LEVEL_KEYS):
            period[LEVEL_KEYS[depth + 1]] = _subperiods(s, e, length, idx, depth + 1)
        out.append(period)
        s = e
    return out


def vimshottari(moon_longitude: float, birth_utc: datetime, cycles: int = 1) -> dict:
    """Return the Vimshottari timeline starting with the Dasha running at birth."""
    lon = moon_longitude % 360.0
    nak_position = lon * 27.0 / 360.0  # multiply first: exact at boundaries
    nak_index = int(nak_position) % 27
    fraction_elapsed = nak_position - int(nak_position)
    start_idx = nak_index % 9
    first_lord, first_years = VIMSHOTTARI[start_idx]

    # The first Mahadasha notionally began before birth.
    start = birth_utc - timedelta(days=first_years * fraction_elapsed * DAYS_PER_YEAR)
    mahadashas = []
    for i in range(9 * cycles):
        idx = (start_idx + i) % 9
        lord, years = VIMSHOTTARI[idx]
        end = start + timedelta(days=years * DAYS_PER_YEAR)
        mahadashas.append({
            "lord": lord, "years": years, "start": _iso(start), "end": _iso(end),
            "antardashas": _subperiods(start, end, years, idx, 0),
        })
        start = end

    return {
        "system": "Vimshottari",
        "levels": ["mahadasha", "antardasha", "pratyantardasha"],
        "year_length_days": DAYS_PER_YEAR,
        "birth_dasha_lord": first_lord,
        "balance_at_birth_years": round(first_years * (1.0 - fraction_elapsed), 4),
        "mahadashas": mahadashas,
    }


ALL_LEVELS = ["mahadasha", "antardasha", "pratyantardasha", "sookshmadasha", "pranadasha"]
NAKSHATRA_SPAN = 360.0 / 27.0


def running(moon_longitude: float, birth_utc: datetime, at_utc: datetime,
            moon_speed_deg_per_day: float | None = None, uncertainty_minutes: float = 0.0) -> dict:
    """The five nested Vimshottari periods that contain ``at_utc``.

    Uses the same arithmetic as ``vimshottari()``, so the first three levels agree with the table.
    Raises ValueError when the moment is before birth or beyond the 120-year cycle.
    """
    if at_utc < birth_utc:
        raise ValueError("The moment is before the birth")
    lon = moon_longitude % 360.0
    nak_position = lon * 27.0 / 360.0
    fraction_elapsed = nak_position - int(nak_position)
    start_idx = int(nak_position) % 27 % 9
    first_years = VIMSHOTTARI[start_idx][1]
    start = birth_utc - timedelta(days=first_years * fraction_elapsed * DAYS_PER_YEAR)

    chosen = None
    for i in range(9):
        idx = (start_idx + i) % 9
        lord, years = VIMSHOTTARI[idx]
        end = start + timedelta(days=years * DAYS_PER_YEAR)
        if start <= at_utc < end:
            chosen = (idx, lord, float(years), start, end)
            break
        start = end
    if chosen is None:
        raise ValueError("The moment is beyond the 120-year Vimshottari cycle that starts at birth")

    levels = []
    idx, lord, years, s, e = chosen
    for depth, level in enumerate(ALL_LEVELS):
        if depth:
            parent_idx, parent_years, parent_end = idx, years, e
            for j in range(9):
                idx = (parent_idx + j) % 9
                lord = VIMSHOTTARI[idx][0]
                years = parent_years * VIMSHOTTARI[idx][1] / VIMSHOTTARI_TOTAL_YEARS
                e = parent_end if j == 8 else s + timedelta(days=years * DAYS_PER_YEAR)
                if at_utc < e or j == 8:
                    break
                s = e
        levels.append({"level": level, "lord": lord, "start": _iso(s), "end": _iso(e),
                       "start_utc": s, "end_utc": e,
                       "duration_days": round((e - s).total_seconds() / 86400.0, 4)})

    shift = None
    if moon_speed_deg_per_day:
        # d(start)/d(birth time): the Moon moves, the elapsed fraction of the birth nakshatra changes.
        shift = abs(first_years * DAYS_PER_YEAR * (moon_speed_deg_per_day / 1440.0) / NAKSHATRA_SPAN - 1 / 1440.0)
    for row in levels:
        if shift is None:
            row["resolvable"] = None
        else:
            # A period is called resolvable when it is longer than the whole range of possible shifts.
            row["resolvable"] = row["duration_days"] > 2 * shift * max(uncertainty_minutes, 1.0)
    return {
        "system": "Vimshottari", "year_length_days": DAYS_PER_YEAR, "at": _iso(at_utc), "levels": levels,
        "shift_days_per_minute_of_birth_time_error": None if shift is None else round(shift, 4),
        "uncertainty_minutes_used": max(uncertainty_minutes, 1.0) if shift is not None else None,
        "resolvable_rule": "A level is marked resolvable when its length exceeds twice the shift caused by the "
                           "stated birth-time uncertainty (at least one minute is always assumed).",
    }


# Yogini dasha: eight yoginis, 36-year cycle. The first is found from the birth nakshatra:
# (nakshatra number + 3) divided by 8, remainder 1 = Mangala ... 7 = Siddha, 0 = Sankata.
# Definition as commonly printed; quoted from memory and not yet compared with a reference program.
YOGINIS = [("Mangala", "Chandra", 1), ("Pingala", "Surya", 2), ("Dhanya", "Guru", 3), ("Bhramari", "Mangala", 4),
           ("Bhadrika", "Budha", 5), ("Ulka", "Shani", 6), ("Siddha", "Shukra", 7), ("Sankata", "Rahu", 8)]
YOGINI_TOTAL_YEARS = 36


def yogini(moon_longitude: float, birth_utc: datetime, cycles: int = 3) -> dict:
    lon = moon_longitude % 360.0
    nak_position = lon * 27.0 / 360.0
    nak_number = int(nak_position) % 27 + 1
    fraction_elapsed = nak_position - int(nak_position)
    start_idx = ((nak_number + 3) % 8 - 1) % 8
    first_name, first_lord, first_years = YOGINIS[start_idx]
    start = birth_utc - timedelta(days=first_years * fraction_elapsed * DAYS_PER_YEAR)
    periods = []
    for i in range(8 * cycles):
        idx = (start_idx + i) % 8
        name, lord, years = YOGINIS[idx]
        end = start + timedelta(days=years * DAYS_PER_YEAR)
        subs, s = [], start
        for j in range(8):
            sidx = (idx + j) % 8
            length = years * YOGINIS[sidx][2] / YOGINI_TOTAL_YEARS
            e = end if j == 7 else s + timedelta(days=length * DAYS_PER_YEAR)
            subs.append({"yogini": YOGINIS[sidx][0], "lord": YOGINIS[sidx][1], "start": _iso(s), "end": _iso(e)})
            s = e
        periods.append({"yogini": name, "lord": lord, "years": years, "start": _iso(start), "end": _iso(end),
                        "antardashas": subs})
        start = end
    return {
        "system": "Yogini", "year_length_days": DAYS_PER_YEAR, "cycle_years": YOGINI_TOTAL_YEARS,
        "birth_nakshatra_number": nak_number, "birth_yogini": first_name, "birth_yogini_lord": first_lord,
        "balance_at_birth_years": round(first_years * (1.0 - fraction_elapsed), 4),
        "mahadashas": periods,
        "definition": "First yogini: remainder of (birth nakshatra number + 3) / 8 (1 Mangala ... 0 Sankata); "
                      "balance in proportion to the part of the nakshatra still to run; sub-periods start from "
                      "the period's own yogini and last years x sub-years / 36.",
        "verification": "Definition quoted from common references; not yet compared with another program.",
    }


# Ashtottari dasha (Brihat Parashara Hora Shastra, Ashtottari chapter): eight lords, 108 years.
# The 28-nakshatra scheme includes Abhijit (276°40' to 280°53'20" sidereal: the last pada of
# Uttarashadha and the first fifteenth of Shravana). Counting from Ardra the lords take 4, 3, 4, 3,
# 4, 3, 4, 3 nakshatras in turn. Lords and years as printed in BPHS.
ASHTOTTARI = [("Surya", 6), ("Chandra", 15), ("Mangala", 8), ("Budha", 17), ("Shani", 10), ("Guru", 19),
              ("Rahu", 12), ("Shukra", 21)]
ASHTOTTARI_TOTAL_YEARS = 108
# Nakshatra names in the 28-star order used here (Abhijit sits between Uttarashadha and Shravana).
_AO_STARS = ["Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra", "Punarvasu", "Pushya", "Ashlesha",
             "Magha", "Purva Phalguni", "Uttara Phalguni", "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha",
             "Jyeshtha", "Mula", "Purva Ashadha", "Uttara Ashadha", "Abhijit", "Shravana", "Dhanishta",
             "Shatabhisha", "Purva Bhadrapada", "Uttara Bhadrapada", "Revati"]
_AO_GROUPS = [4, 3, 4, 3, 4, 3, 4, 3]  # stars per lord, starting with Surya at Ardra


def _ao_star_bounds() -> list[tuple[float, float]]:
    span = NAKSHATRA_SPAN
    bounds = [(i * span, (i + 1) * span) for i in range(20)]           # Ashwini .. Purva Ashadha
    bounds.append((20 * span, 276.0 + 40.0 / 60.0))                     # Uttara Ashadha (three padas)
    bounds.append((276.0 + 40.0 / 60.0, 280.0 + 53.0 / 60.0 + 20.0 / 3600.0))  # Abhijit
    bounds.append((280.0 + 53.0 / 60.0 + 20.0 / 3600.0, 22 * span))     # Shravana (less its first fifteenth)
    bounds += [(i * span, (i + 1) * span) for i in range(22, 27)]       # Dhanishta .. Revati
    return bounds


_AO_BOUNDS = _ao_star_bounds()


def _ao_lord_of_star(star: int) -> tuple[int, int, int]:
    """(lord index, position of the star inside the lord's group, stars in the group)."""
    k = (star - 5) % 28  # Ardra = 0
    for lord, n in enumerate(_AO_GROUPS):
        if k < n:
            return lord, k, n
        k -= n
    raise AssertionError("unreachable")


def ashtottari(moon_longitude: float, birth_utc: datetime, cycles: int = 1) -> dict:
    lon = moon_longitude % 360.0
    star = next(i for i, (a, b) in enumerate(_AO_BOUNDS) if a <= lon < b)
    a, b = _AO_BOUNDS[star]
    within = (lon - a) / (b - a)
    lord_idx, pos, n = _ao_lord_of_star(star)
    lord, years = ASHTOTTARI[lord_idx]
    elapsed_fraction = (pos + within) / n
    start = birth_utc - timedelta(days=years * elapsed_fraction * DAYS_PER_YEAR)
    periods = []
    for i in range(8 * cycles):
        idx = (lord_idx + i) % 8
        name, yrs = ASHTOTTARI[idx]
        end = start + timedelta(days=yrs * DAYS_PER_YEAR)
        subs, s = [], start
        for j in range(8):
            sidx = (idx + j) % 8
            length = yrs * ASHTOTTARI[sidx][1] / ASHTOTTARI_TOTAL_YEARS
            e = end if j == 7 else s + timedelta(days=length * DAYS_PER_YEAR)
            subs.append({"lord": ASHTOTTARI[sidx][0], "start": _iso(s), "end": _iso(e)})
            s = e
        periods.append({"lord": name, "years": yrs, "start": _iso(start), "end": _iso(end), "antardashas": subs})
        start = end
    return {
        "system": "Ashtottari", "year_length_days": DAYS_PER_YEAR, "cycle_years": ASHTOTTARI_TOTAL_YEARS,
        "birth_nakshatra": _AO_STARS[star], "birth_lord": lord,
        "balance_at_birth_years": round(years * (1.0 - elapsed_fraction), 4),
        "mahadashas": periods,
        "definition": "BPHS Ashtottari: 108 years; Surya 6, Chandra 15, Mangala 8, Budha 17, Shani 10, Guru 19, "
                      "Rahu 12, Shukra 21. Counting from Ardra in a 28-nakshatra scheme that includes Abhijit, the "
                      "lords rule 4, 3, 4, 3, 4, 3, 4, 3 nakshatras. The balance treats every nakshatra of the lord's "
                      "group as an equal share of the lord's years; the Moon's part of its own nakshatra is measured "
                      "by arc. Sub-periods start from the period's own lord and last years x sub-years / 108.",
        "verification": "Lords, years and nakshatra groups as printed in BPHS; checked by tests against that "
                        "definition, not against another program. Some programs measure the balance on the arc of "
                        "the whole group instead, which moves dates slightly for Abhijit and its neighbours.",
    }


def ashtottari_applicability(lagna_rashi: int, lagna_lord: str, lagna_lord_rashi: int, rahu_rashi: int) -> dict:
    """BPHS condition as commonly quoted: Ashtottari applies when Rahu, not in the Lagna, is in a kendra
    or trikona counted from the Lagna lord. Signs are 1-12. Reported; the table is shown either way."""
    from_lord = (rahu_rashi - lagna_lord_rashi) % 12 + 1
    applies = rahu_rashi != lagna_rashi and from_lord in (1, 4, 5, 7, 9, 10)
    return {"rule": "Rahu, not in the Lagna, in a kendra (1, 4, 7, 10) or trikona (5, 9) from the Lagna lord",
            "lagna_lord": lagna_lord, "rahu_house_from_lagna_lord": from_lord, "rahu_in_lagna": rahu_rashi == lagna_rashi,
            "applies": applies,
            "note": "Other texts add conditions based on the paksha and day or night birth; they are not applied."}
