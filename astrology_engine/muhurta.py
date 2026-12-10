"""Daily time windows of the Panchang: Rahu Kalam, Yamaganda, Gulika Kalam, Abhijit Muhurta and the
eight day and eight night Choghadiyas.

All of them divide the actual daytime (sunrise to sunset) or night (sunset to next sunrise) of the
place into equal parts; nothing here uses fixed clock hours. The labels (good, avoid) are the
tradition's own classification, reported as such, not a forecast.

Conventions, as printed in common North Indian panchangs:
- Rahu Kalam, Yamaganda, Gulika: the day is cut into 8 equal parts; the part depends on the weekday.
- Abhijit Muhurta: the 8th of the 15 equal day muhurtas (the one around local midday). Many
  panchangs do not use it on Wednesdays; that is reported, not applied.
- Choghadiya: 8 equal parts of the day and 8 of the night, each named after one of seven
  Choghadiyas. The day starts with the weekday's own and runs Udveg, Char, Labh, Amrit, Kaal, Shubh,
  Rog; the night starts elsewhere and runs Shubh, Amrit, Char, Rog, Kaal, Labh, Udveg.
"""
from __future__ import annotations

# Python weekday numbers: Monday = 0 ... Sunday = 6. The parts below are 1-based (1 = first eighth of the day).
RAHU_PART = {6: 8, 0: 2, 1: 7, 2: 5, 3: 6, 4: 4, 5: 3}
YAMAGANDA_PART = {6: 5, 0: 4, 1: 3, 2: 2, 3: 1, 4: 7, 5: 6}
GULIKA_PART = {6: 7, 0: 6, 1: 5, 2: 4, 3: 3, 4: 2, 5: 1}

DAY_CYCLE = ["Udveg", "Char", "Labh", "Amrit", "Kaal", "Shubh", "Rog"]
NIGHT_CYCLE = ["Shubh", "Amrit", "Char", "Rog", "Kaal", "Labh", "Udveg"]
DAY_START = {6: "Udveg", 0: "Amrit", 1: "Rog", 2: "Labh", 3: "Shubh", 4: "Char", 5: "Kaal"}
NIGHT_START = {6: "Shubh", 0: "Char", 1: "Kaal", 2: "Udveg", 3: "Amrit", 4: "Rog", 5: "Labh"}
CHOGHADIYA = {
    "Amrit": {"lord": "Chandra", "quality": "good"},
    "Shubh": {"lord": "Guru", "quality": "good"},
    "Labh": {"lord": "Budha", "quality": "good"},
    "Char": {"lord": "Shukra", "quality": "neutral"},
    "Udveg": {"lord": "Surya", "quality": "avoid"},
    "Kaal": {"lord": "Shani", "quality": "avoid"},
    "Rog": {"lord": "Mangala", "quality": "avoid"},
}


def _part(start: float, end: float, index_1based: int, parts: int) -> tuple[float, float]:
    size = (end - start) / parts
    return start + size * (index_1based - 1), start + size * index_1based


def _sequence(cycle: list[str], first: str) -> list[str]:
    i = cycle.index(first)
    return [cycle[(i + k) % 7] for k in range(8)]


def windows(sunrise: float, sunset: float, next_sunrise: float, weekday: int) -> dict:
    """Julian Day (UT) start/end of each window. ``weekday`` is the Python weekday of the sunrise date."""
    if not sunrise < sunset < next_sunrise:
        raise ValueError("sunrise, sunset and next sunrise must be in order")
    out = {
        "rahu_kalam": _part(sunrise, sunset, RAHU_PART[weekday], 8),
        "yamaganda": _part(sunrise, sunset, YAMAGANDA_PART[weekday], 8),
        "gulika_kalam": _part(sunrise, sunset, GULIKA_PART[weekday], 8),
        "abhijit_muhurta": _part(sunrise, sunset, 8, 15),
    }
    day = [{"name": n, "period": "day", **CHOGHADIYA[n], "start_jd": a, "end_jd": b}
           for k, n in enumerate(_sequence(DAY_CYCLE, DAY_START[weekday]))
           for a, b in [_part(sunrise, sunset, k + 1, 8)]]
    night = [{"name": n, "period": "night", **CHOGHADIYA[n], "start_jd": a, "end_jd": b}
             for k, n in enumerate(_sequence(NIGHT_CYCLE, NIGHT_START[weekday]))
             for a, b in [_part(sunset, next_sunrise, k + 1, 8)]]
    out["choghadiya"] = day + night
    out["abhijit_on_wednesday"] = weekday == 2
    return out


NOTES = {
    "rahu_kalam": "One eighth of the daytime, chosen by weekday. Traditionally avoided for starting new work.",
    "yamaganda": "One eighth of the daytime, chosen by weekday. Traditionally avoided for starting new work.",
    "gulika_kalam": "One eighth of the daytime, chosen by weekday (Saturn's portion).",
    "abhijit_muhurta": "The 8th of 15 equal day muhurtas, around local midday. Traditionally favourable; many panchangs "
                       "skip it on Wednesdays.",
    "choghadiya": "Eight equal parts of the day and eight of the night. Amrit, Shubh and Labh are traditionally good, Char "
                  "is neutral (often used for travel), Udveg, Kaal and Rog are traditionally avoided.",
    "boundary": "These are the tradition's classifications of time, given for reference. They are not forecasts, and "
                "regional panchangs can differ by a few minutes because they define sunrise differently.",
}
