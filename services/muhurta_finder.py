"""Find traditionally favourable time windows over the coming days (general purpose).

Candidate windows: the good daytime Choghadiyas (Amrit, Shubh, Labh) and Abhijit Muhurta (not on
Wednesdays), with Rahu Kalam, Yamaganda and Gulika Kalam cut out. At the middle of each window the
Panchang is recalculated and these common rules are checked:
  1. the tithi is not Rikta (4th, 9th or 14th of either half) and not Amavasya;
  2. the karana is not Vishti (Bhadra);
  3. the yoga is not Vyatipata or Vaidhriti;
  4. with a birth star: Tarabala is favourable (count from the birth star, not the 3rd, 5th or 7th tara);
  5. with a birth Moon sign: Chandrabala is favourable (the Moon in the 1st, 3rd, 6th, 7th, 10th or 11th sign).
Purpose-specific rules (marriage, travel, property) differ between texts and are not applied.
These are the tradition's classifications of time, not forecasts.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from astrology_engine import extras
from astrology_engine.constants import NAKSHATRAS, RASHIS
from astronomy_engine import ephemeris, time_conversion
from core.errors import invalid
from services import charts

GOOD_CHOGHADIYA = {"Amrit", "Shubh", "Labh"}
BAD_YOGAS = {17, 27}  # Vyatipata, Vaidhriti


def _local(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")


def _cut(window: tuple[datetime, datetime], blocks: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    pieces = [window]
    for b0, b1 in blocks:
        nxt = []
        for a0, a1 in pieces:
            if b1 <= a0 or b0 >= a1:
                nxt.append((a0, a1))
                continue
            if a0 < b0:
                nxt.append((a0, b0))
            if b1 < a1:
                nxt.append((b1, a1))
        pieces = nxt
    return [p for p in pieces if (p[1] - p[0]) >= timedelta(minutes=15)]


def find(start: date, days: int, tz: str, lat: float, lon: float, birth_nakshatra: str | None = None,
         birth_rashi: str | None = None, from_time: time | None = None) -> dict:
    """``from_time``: on the first day, drop windows that end before this local time (they have passed)."""
    if not 1 <= days <= 31:
        raise invalid("days must be 1 to 31", "days")
    if birth_nakshatra and birth_nakshatra not in NAKSHATRAS:
        raise invalid("Unknown nakshatra", "birth_nakshatra")
    if birth_rashi and birth_rashi not in RASHIS:
        raise invalid("Unknown rashi", "birth_rashi")
    req = lambda d, t: {"date": d, "time": t, "timezone": tz, "latitude": lat, "longitude": lon, "ayanamsha": "lahiri", "fold": None}  # noqa: E731
    out_days = []
    for i in range(days):
        d = start + timedelta(days=i)
        p = charts.panchang(req(d, time(12, 0)))
        tw = p["time_windows"]
        blocks = [(_local(tw[k]["start"]["local"]), _local(tw[k]["end"]["local"])) for k in ("rahu_kalam", "yamaganda", "gulika_kalam")]
        cands = [(c["name"], _local(c["start"]["local"]), _local(c["end"]["local"])) for c in tw["choghadiya"]
                 if c["period"] == "day" and c["name"] in GOOD_CHOGHADIYA]
        ab = tw["abhijit_muhurta"]
        if ab and not ab.get("wednesday"):
            cands.append(("Abhijit", _local(ab["start"]["local"]), _local(ab["end"]["local"])))
        windows = []
        for name, a, b in cands:
            if i == 0 and from_time is not None:
                a = max(a, datetime.combine(d, from_time))
                if b <= a:
                    continue
            for a1, b1 in _cut((a, b), blocks):
                mid = a1 + (b1 - a1) / 2
                q = charts.panchang(req(mid.date(), mid.time().replace(microsecond=0)))
                tn = q["tithi"]["number"]
                in_half = (tn - 1) % 15 + 1
                checks = [
                    {"rule": "tithi", "ok": in_half not in (4, 9, 14) and tn != 30, "value": f"{q['tithi']['paksha']} {q['tithi']['name']}"},
                    {"rule": "karana", "ok": q["karana"]["name"] != "Vishti", "value": q["karana"]["name"]},
                    {"rule": "yoga", "ok": q["yoga"]["number"] not in BAD_YOGAS, "value": q["yoga"]["name"]},
                ]
                if birth_nakshatra:
                    tb = extras.tarabala(NAKSHATRAS.index(birth_nakshatra) + 1, q["nakshatra"]["number"])
                    checks.append({"rule": "tarabala", "ok": tb["favourable_in_tradition"], "value": tb["tara"]})
                if birth_rashi:
                    jd = time_conversion.julian_day_ut(time_conversion.local_to_utc_lenient(mid.replace(microsecond=0), tz))
                    moon_sign = int(ephemeris.sun_moon_sidereal(jd, "lahiri")[1] // 30) + 1
                    cb = extras.chandrabala(RASHIS.index(birth_rashi) + 1, moon_sign)
                    checks.append({"rule": "chandrabala", "ok": cb["favourable_in_tradition"], "value": f"{RASHIS[moon_sign - 1]} ({cb['count']})"})
                windows.append({"window": name, "start": a1.strftime("%Y-%m-%d %H:%M"), "end": b1.strftime("%H:%M"),
                                "nakshatra": q["nakshatra"]["name"], "checks": checks,
                                "passed": sum(c["ok"] for c in checks), "total": len(checks)})
        windows.sort(key=lambda w: (-w["passed"], w["start"]))
        out_days.append({"date": d.isoformat(), "vara": p["vara"]["name"], "windows": windows,
                         "best": windows[0] if windows and windows[0]["passed"] == windows[0]["total"] else None})
    good = [w for d in out_days for w in d["windows"] if w["passed"] == w["total"]]
    return {"category": "TRADITIONAL TIME CLASSIFICATION", "from": start.isoformat(), "days": out_days,
            "all_rules_met": len(good), "rules": __doc__.split("these common rules are checked:")[1].split("Purpose-specific")[0].strip(),
            "boundary": "Purpose-specific rules (marriage, travel, property) differ between texts and are not applied. These are the "
                        "tradition's classifications of time, not forecasts."}
