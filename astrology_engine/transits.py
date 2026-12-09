"""Gochar (transits): positions at a chosen moment, sign ingresses, Sade Sati and Dhaiya.

Everything here is a calculated fact: where the Grahas are, when they change
sign, and which traditionally named Saturn periods those positions define.
"Sade Sati" and "Dhaiya" are labels for Saturn's sign position counted from the
natal Moon sign. No effect on a person's life is asserted or implied.

Definitions used:
- House from Moon / Lagna: whole signs, counted inclusively from the natal sign.
- Sade Sati: Saturn in the 12th, 1st or 2nd sign from the natal Moon sign
  (phases "rising", "peak", "setting").
- Dhaiya: Saturn in the 4th sign (Kantaka / Ardhashtama Shani) or the 8th sign
  (Ashtama Shani) from the natal Moon sign.
- An ingress is the instant a Graha's sidereal longitude crosses a sign boundary,
  in either direction; retrograde re-entries are listed as separate events.

Search method: longitudes are sampled at a fixed step (one day; 0.1 day for the
Moon) and each detected sign change is refined by bisection to under one second
of the ephemeris values. A Graha that crossed a boundary and came back within a
single step would be missed; this can only happen for the true node, whose
ingress list should be treated as approximate near its direction changes.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from astronomy_engine import ephemeris

from .constants import RASHIS

GRAHAS = ["Surya", "Chandra", "Mangala", "Budha", "Guru", "Shukra", "Shani", "Rahu", "Ketu"]
J2000 = datetime(2000, 1, 1, 12, tzinfo=timezone.utc)
SADE_SATI_PHASE = {12: "rising (Saturn in the 12th from Moon)", 1: "peak (Saturn in the Moon sign)",
                   2: "setting (Saturn in the 2nd from Moon)"}
DHAIYA = {4: "Kantaka / Ardhashtama Shani (Saturn in the 4th from Moon)",
          8: "Ashtama Shani (Saturn in the 8th from Moon)"}
MAX_HORIZON_YEARS = 60


def jd_to_utc(jd: float) -> datetime:
    return J2000 + timedelta(days=jd - 2451545.0)


def _iso(jd: float) -> str:
    return jd_to_utc(jd).replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S UTC")


def house_from(sign: int, reference_sign: int) -> int:
    """1-based whole-sign house of ``sign`` counted from ``reference_sign`` (both 0-based)."""
    return (sign - reference_sign) % 12 + 1


def _sign(jd: float, name: str, ayanamsha: str, node_type: str) -> int:
    return int(ephemeris.sidereal_longitude(jd, name, ayanamsha, node_type)[0] // 30.0)


def sign_ingresses(name: str, jd_start: float, jd_end: float, ayanamsha: str = "lahiri",
                   node_type: str = "mean") -> list[dict]:
    """Every sign change of one Graha between two Julian Days, in time order."""
    if jd_end <= jd_start:
        raise ValueError("jd_end must be after jd_start")
    step = 0.1 if name == "Chandra" else 1.0
    out = []
    t0, s0 = jd_start, _sign(jd_start, name, ayanamsha, node_type)
    while t0 < jd_end:
        t1 = min(t0 + step, jd_end)
        s1 = _sign(t1, name, ayanamsha, node_type)
        if s1 != s0:
            lo, hi = t0, t1
            while hi - lo > 1.0 / 345600.0:  # a quarter of a second
                mid = (lo + hi) / 2
                if _sign(mid, name, ayanamsha, node_type) == s0:
                    lo = mid
                else:
                    hi = mid
            forward = (s1 - s0) % 12 == 1
            out.append({"graha": name, "jd_ut": hi, "utc": _iso(hi),
                        "from_rashi": RASHIS[s0], "to_rashi": RASHIS[s1],
                        "from_rashi_index": s0 + 1, "to_rashi_index": s1 + 1,
                        "motion": "direct" if forward else "retrograde"})
        t0, s0 = t1, s1
    return out


def snapshot(jd: float, natal_moon_sign: int, natal_lagna_sign: int, ayanamsha: str = "lahiri",
             node_type: str = "mean") -> list[dict]:
    """Where each Graha is at ``jd`` and which house that is from the natal Moon and Lagna."""
    rows = []
    for name in GRAHAS:
        lon, speed = ephemeris.sidereal_longitude(jd, name, ayanamsha, node_type)
        sign = int(lon // 30.0)
        rows.append({
            "name": name, "longitude": round(lon, 6), "rashi_index": sign + 1, "rashi": RASHIS[sign],
            "degree_in_rashi": round(lon % 30.0, 4),
            "retrograde": speed < 0 if name not in ("Rahu", "Ketu") else None,
            "house_from_moon": house_from(sign, natal_moon_sign),
            "house_from_lagna": house_from(sign, natal_lagna_sign),
        })
    return rows


def saturn_status(saturn_sign: int, natal_moon_sign: int) -> dict:
    h = house_from(saturn_sign, natal_moon_sign)
    return {"saturn_house_from_moon": h,
            "sade_sati": h in SADE_SATI_PHASE, "sade_sati_phase": SADE_SATI_PHASE.get(h),
            "dhaiya": h in DHAIYA, "dhaiya_type": DHAIYA.get(h)}


def saturn_periods(natal_moon_sign: int, jd_start: float, jd_end: float,
                   ayanamsha: str = "lahiri") -> list[dict]:
    """Saturn's stay in each sign between two dates, labelled relative to the natal Moon sign.

    The first interval starts at ``jd_start`` and the last ends at ``jd_end``; those two
    edges are the limits of the search window, not ingresses, and are flagged as such.
    """
    events = sign_ingresses("Shani", jd_start, jd_end, ayanamsha)
    sign = _sign(jd_start, "Shani", ayanamsha, "mean")
    edges = [jd_start] + [e["jd_ut"] for e in events] + [jd_end]
    signs = [sign] + [e["to_rashi_index"] - 1 for e in events]
    out = []
    for i, s in enumerate(signs):
        status = saturn_status(s, natal_moon_sign)
        out.append({"rashi": RASHIS[s], "rashi_index": s + 1,
                    "from_utc": _iso(edges[i]), "to_utc": _iso(edges[i + 1]),
                    "starts_at_window_edge": i == 0, "ends_at_window_edge": i == len(signs) - 1,
                    **status})
    return out


def sade_sati_spans(periods: list[dict]) -> list[dict]:
    """Merge consecutive Sade Sati intervals (including retrograde dips that stay inside the
    three signs) into continuous spans."""
    spans, current = [], None
    for p in periods:
        if p["sade_sati"]:
            if current is None:
                current = {"from_utc": p["from_utc"], "starts_at_window_edge": p["starts_at_window_edge"]}
            current["to_utc"] = p["to_utc"]
            current["ends_at_window_edge"] = p["ends_at_window_edge"]
        elif current is not None:
            spans.append(current)
            current = None
    if current is not None:
        spans.append(current)
    return spans


STATION_GRAHAS = ("Budha", "Shukra", "Mangala", "Guru", "Shani")


def stations(name: str, jd_start: float, jd_end: float, ayanamsha: str = "lahiri",
             node_type: str = "mean") -> list[dict]:
    """Moments when a Graha's apparent motion in longitude turns retrograde or direct.

    Found as sign changes of the daily speed, sampled once a day and bisected to under a minute.
    Surya and Chandra never turn; the mean node is always retrograde; so only five Grahas apply.
    """
    if name not in STATION_GRAHAS:
        raise ValueError(f"{name} has no stations")
    if jd_end <= jd_start:
        raise ValueError("jd_end must be after jd_start")

    def speed(jd: float) -> float:
        return ephemeris.sidereal_longitude(jd, name, ayanamsha, node_type)[1]

    out, t0, v0 = [], jd_start, speed(jd_start)
    while t0 < jd_end:
        t1 = min(t0 + 1.0, jd_end)
        v1 = speed(t1)
        if (v0 < 0) != (v1 < 0):
            lo, hi = t0, t1
            while hi - lo > 1.0 / 2880.0:  # half a minute
                mid = (lo + hi) / 2
                if (speed(mid) < 0) == (v0 < 0):
                    lo = mid
                else:
                    hi = mid
            lon = ephemeris.sidereal_longitude(hi, name, ayanamsha, node_type)[0]
            out.append({"graha": name, "jd_ut": hi, "utc": _iso(hi),
                        "turns": "retrograde" if v1 < 0 else "direct",
                        "rashi": RASHIS[int(lon // 30.0)], "rashi_index": int(lon // 30.0) + 1,
                        "degree_in_rashi": round(lon % 30.0, 4)})
        t0, v0 = t1, v1
    return out


def calendar(jd_start: float, jd_end: float, natal_moon_sign: int, natal_lagna_sign: int,
             ayanamsha: str = "lahiri", node_type: str = "mean", include_moon: bool = False) -> list[dict]:
    """Sign ingresses of every Graha and stations of the five that turn, in time order."""
    events = []
    for name in GRAHAS:
        if name == "Chandra" and not include_moon:
            continue
        for e in sign_ingresses(name, jd_start, jd_end, ayanamsha, node_type):
            sign = e["to_rashi_index"] - 1
            events.append({"kind": "ingress", "graha": name, "jd_ut": e["jd_ut"], "utc": e["utc"],
                           "from_rashi": e["from_rashi"], "rashi": e["to_rashi"], "motion": e["motion"],
                           "house_from_moon": house_from(sign, natal_moon_sign),
                           "house_from_lagna": house_from(sign, natal_lagna_sign)})
    for name in STATION_GRAHAS:
        for e in stations(name, jd_start, jd_end, ayanamsha, node_type):
            sign = e["rashi_index"] - 1
            events.append({"kind": "station", "graha": name, "jd_ut": e["jd_ut"], "utc": e["utc"],
                           "turns": e["turns"], "rashi": e["rashi"], "degree_in_rashi": e["degree_in_rashi"],
                           "house_from_moon": house_from(sign, natal_moon_sign),
                           "house_from_lagna": house_from(sign, natal_lagna_sign)})
    for e in eclipses(jd_start, jd_end):
        lon = ephemeris.sidereal_longitude(e["jd_ut"], e["body"], ayanamsha, node_type)[0]
        sign = int(lon // 30.0)
        events.append({"kind": "eclipse", "graha": e["body"], "jd_ut": e["jd_ut"], "utc": e["utc"],
                       "eclipse_type": e["eclipse_type"], "rashi": RASHIS[sign], "degree_in_rashi": round(lon % 30.0, 4),
                       "house_from_moon": house_from(sign, natal_moon_sign),
                       "house_from_lagna": house_from(sign, natal_lagna_sign)})
    return sorted(events, key=lambda e: e["jd_ut"])


def eclipses(jd_start: float, jd_end: float) -> list[dict]:
    """Solar and lunar eclipses anywhere on Earth between two Julian Days (time of greatest eclipse).
    Local visibility is not worked out."""
    import swisseph as swe
    kinds = [(swe.ECL_ANNULAR_TOTAL, "hybrid"), (swe.ECL_TOTAL, "total"), (swe.ECL_ANNULAR, "annular"),
             (swe.ECL_PARTIAL, "partial"), (swe.ECL_PENUMBRAL, "penumbral")]
    out = []
    for body, finder in (("Surya", swe.sol_eclipse_when_glob), ("Chandra", swe.lun_eclipse_when)):
        t = jd_start
        while True:
            flags, tret = finder(t, swe.FLG_MOSEPH, 0, False)
            peak = tret[0]
            if peak >= jd_end or peak <= t:
                break
            kind = next(name for bit, name in kinds if flags & bit)
            out.append({"body": body, "jd_ut": peak, "utc": _iso(peak), "eclipse_type": kind})
            t = peak + 1.0
    return sorted(out, key=lambda e: e["jd_ut"])
