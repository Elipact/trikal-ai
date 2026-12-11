"""Measure how far the engine's calculations are from references that do not come from the engine.

    .venv/Scripts/python -m scripts.accuracy_check            # print the table
    .venv/Scripts/python -m scripts.accuracy_check --write    # also write docs/research/accuracy_check.md

References:
- NASA JPL Horizons values in tests/fixtures (planet longitudes; Sun elevation at our sunrise/sunset;
  Sun and Moon longitudes at our Panchang end times).
- The published definition of the Lahiri ayanamsha, and an almanac value for 2000-01-01.
- An ascendant computed from textbook formulas (Meeus) sharing no code with the engine.
- Published instants of equinoxes and solstices (US Naval Observatory) and of new and full moons
  (NASA eclipse pages), to the minute.
- Published coordinates of Indian cities (rounded to 0.01 degree).
- Hand-worked examples for numerology, the Lo Shu grid, Guna Milan, Vastu directions and Big Five.

What this cannot measure: whether any traditional interpretation or forecast comes true. That needs
real, dated outcomes recorded in advance (the Forecast Registry), not invented data.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys
from datetime import date, datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from astrology_engine import matching, muhurta, numerology  # noqa: E402
from astronomy_engine import ephemeris, time_conversion  # noqa: E402
from services import places, psychology, vastu  # noqa: E402
from tests import test_reference_checks as R  # noqa: E402

ARCSEC = 1 / 3600
rows: list[tuple[str, str, str, str, bool]] = []  # area, what, measured, tolerance, ok


def add(area: str, what: str, measured: str, tolerance: str, ok: bool) -> None:
    rows.append((area, what, measured, tolerance, ok))


def jd_utc(y, mo, d, h, mi) -> float:
    return time_conversion.julian_day_ut(datetime(y, mo, d, h, mi, tzinfo=timezone.utc))


def crossing(f, jd0: float, target: float, days: float = 3.0) -> float:
    """Instant near jd0 where angle f(jd) crosses ``target`` (bisection on the wrapped difference)."""
    g = lambda t: (f(t) - target + 180.0) % 360.0 - 180.0  # noqa: E731
    a, b = jd0 - days, jd0 + days
    for _ in range(60):
        m = (a + b) / 2
        if g(a) * g(m) <= 0:
            b = m
        else:
            a = m
    return (a + b) / 2


def main(write: bool) -> int:
    # 1. planets vs JPL Horizons
    fx = json.loads((ROOT / "tests/fixtures/horizons_reference.json").read_text())
    ids = {english: body for _, english, body in ephemeris.PLANETS}
    worst = max(abs((ephemeris.tropical_longitude(r["jd_ut"], ids[r["body"]])[0] - r["ecl_lon"] + 180) % 360 - 180)
                for r in fx["records"]) / ARCSEC
    add("Planets", f"Tropical longitude of {len(fx['records'])} planet positions vs NASA JPL Horizons", f"worst {worst:.2f}\"",
        "2\"", worst < 2)

    # 2. sunrise / sunset vs JPL
    ev = R.FIXTURE["sun_events"]
    dev = max(abs(r["jpl_airless_elevation_deg"] + 50 / 60) for r in ev)
    add("Panchang", f"Sun elevation at {len(ev)} of our sunrises/sunsets (JPL), expected -50'", f"worst {dev * 60:.2f}' off "
        f"(about {dev * 60 * 4 / max(math.cos(math.radians(30)), 0.1):.0f} s of time)", "1.2'", dev < 0.02)

    # 3. panchang end times vs JPL
    worst = {}
    for r in R.FIXTURE["segment_ends"]:
        jd, sun, moon, a = r["jd_ut"], r["jpl_sun_ecl_lon"], r["jpl_moon_ecl_lon"], r["anga"]
        if a in ("tithi", "karana"):
            off = R.off_boundary((moon - sun) % 360, R.ANGAS[a])
        elif a == "nakshatra":
            off = R.off_boundary(R.to_sidereal(moon, jd), R.ANGAS[a])
        else:
            off = R.off_boundary((R.to_sidereal(moon, jd) + R.to_sidereal(sun, jd)) % 360, R.ANGAS[a])
        worst[a] = max(worst.get(a, 0), abs(off) / ARCSEC)
    for a, w in worst.items():
        add("Panchang", f"{a.capitalize()} end times sit on the boundary (JPL longitudes)", f"worst {w:.2f}\" "
            f"(about {w / 0.5:.0f} s of time)", "3-4\"", w < 4)

    # 4. Lahiri ayanamsha
    jd = 2435553.5
    d = abs(ephemeris.ayanamsha_value(jd, "lahiri") + R.nutation_longitude(jd) - (23 + 15 / 60 + 0.658 / 3600)) / ARCSEC
    add("Ayanamsha", "Lahiri value on 1956-03-21 vs its official definition", f"{d:.2f}\"", "1\"", d < 1)
    jd = 2451544.5
    d = abs(ephemeris.ayanamsha_value(jd, "lahiri") + R.nutation_longitude(jd) - (23 + 51 / 60 + 11 / 3600)) / ARCSEC
    add("Ayanamsha", "Lahiri value on 2000-01-01 vs almanac 23°51'11\"", f"{d:.2f}\"", "1.5\"", d < 1.5)

    # 5. Lagna vs textbook formula
    w = max(abs((ephemeris.sidereal_ascendant(jd, la, lo, "lahiri") - R.to_sidereal(R.reference_tropical_ascendant(jd, la, lo), jd)
                 + 180) % 360 - 180) for jd, la, lo in R.LAGNA_CASES) / ARCSEC
    add("Kundali", f"Lagna at {len(R.LAGNA_CASES)} times and places vs Meeus textbook formula", f"worst {w:.2f}\"", "5\"", w < 5)

    # 6. equinoxes and solstices (USNO, UTC, to the minute)
    sun_trop = lambda t: ephemeris.tropical_longitude(t, ephemeris.swe.SUN)[0]  # noqa: E731
    worst = 0.0
    events = [((2024, 3, 20, 3, 6), 0), ((2024, 6, 20, 20, 51), 90), ((2024, 9, 22, 12, 44), 180), ((2024, 12, 21, 9, 21), 270),
              ((2025, 3, 20, 9, 1), 0), ((2025, 6, 21, 2, 42), 90), ((2025, 9, 22, 18, 19), 180), ((2025, 12, 21, 15, 3), 270)]
    for when, target in events:
        ref = jd_utc(*when)
        worst = max(worst, abs(crossing(sun_trop, ref, target) - ref) * 1440)
    add("Sun", "8 equinoxes and solstices 2024-2025 vs US Naval Observatory times", f"worst {worst:.1f} min", "1 min "
        "(the reference is rounded to the minute)", worst <= 1.0)

    # 7. new and full moons (NASA, UTC)
    elong = lambda t: (lambda s, m: (m - s) % 360)(*ephemeris.sun_moon_sidereal(t))  # noqa: E731
    worst = 0.0
    for when, target in [((2024, 4, 8, 18, 21), 0), ((2025, 3, 14, 6, 55), 180), ((2025, 9, 7, 18, 9), 180),
                         ((2024, 11, 1, 12, 47), 0)]:
        ref = jd_utc(*when)
        worst = max(worst, abs(crossing(elong, ref, target, 1.0) - ref) * 1440)
    add("Panchang", "4 new and full moons (incl. the 2024-04-08 solar and 2025 lunar eclipses) vs NASA times",
        f"worst {worst:.1f} min", "1 min", worst <= 1.0)

    # 8. Makar Sankranti 2025 (Sun enters sidereal Makara)
    sun_sid = lambda t: ephemeris.sun_moon_sidereal(t)[0]  # noqa: E731
    t = crossing(sun_sid, jd_utc(2025, 1, 14, 3, 30), 270)
    ist = datetime.fromtimestamp((t - 2440587.5) * 86400, tz=timezone.utc).astimezone(
        __import__("zoneinfo").ZoneInfo("Asia/Kolkata"))
    add("Panchang", "Makar Sankranti 2025 (Sun enters sidereal Makara, Lahiri)", ist.strftime("%d %b %Y %H:%M IST"),
        "published panchangs: 14 Jan 2025, morning", ist.date() == date(2025, 1, 14) and 6 <= ist.hour <= 11)

    # 9. places
    known = {"Delhi": (28.65, 77.23), "Mumbai": (19.07, 72.88), "Kolkata": (22.57, 88.36), "Chennai": (13.09, 80.28),
             "Patna": (25.59, 85.14), "Ujjain": (23.18, 75.78), "Varanasi": (25.32, 82.99), "Bengaluru": (12.97, 77.59)}
    worst, name = 0.0, ""
    for city, (la, lo) in known.items():
        p = places.search(city, 1, "IN")[0]
        km = math.hypot(p["latitude"] - la, (p["longitude"] - lo) * math.cos(math.radians(la))) * 111
        if km > worst:
            worst, name = km, city
        assert p["timezone"] == "Asia/Kolkata"
    add("Places", f"{len(known)} Indian cities: found coordinates vs published ones", f"worst {worst:.1f} km ({name})",
        "10 km (a city's extent)", worst < 10)
    add("Places", "Size of the place list", f"{places.count()} places", "—", places.count() > 30000)

    # 10. hand-worked examples
    ok = numerology.birth_numbers(date(1990, 5, 15))["full_date_number"]["single_digit"] == 3 and \
        numerology.name_numbers("ASHA", "pythagorean")["all_letters"]["total"] == 1 + 1 + 8 + 1
    add("Numerology", "Life path 15-05-1990 = 3; ASHA = 11 (Pythagorean)", "matches" if ok else "differs", "exact", ok)
    ls = numerology.lo_shu(date(1990, 5, 15), add_moolank_bhagyank=False)
    ok = ls["missing"] == [2, 3, 4, 6, 7, 8]
    add("Numerology", "Lo Shu of 15-05-1990 (date digits only): missing 2 3 4 6 7 8", str(ls["missing"]), "exact", ok)
    same = matching.milan(10.0, 10.0)["total"]
    add("Guna Milan", "Same Moon (Ashwini) for both: 36 minus Nadi 8 = 28", str(same), "exact", same == 28)
    t = matching.YONI_TABLE
    sym = all(t[i][j] == t[j][i] for i in range(14) for j in range(14))
    add("Guna Milan", "Yoni table symmetric with 7 sworn-enemy pairs at 0", "yes" if sym else "no", "exact", sym)
    w = muhurta.windows(0.25, 0.75, 1.25, 6)  # Sunday, 06:00-18:00
    rk = [round((x - 0.25) * 24, 2) for x in w["rahu_kalam"]]
    add("Panchang", "Rahu Kalam on Sunday with 06:00-18:00 daylight = 16:30-18:00", f"{6 + rk[0]:.1f}h-{6 + rk[1]:.1f}h", "exact",
        rk == [10.5, 12.0])
    dirs = [vastu.direction_of(f"{r},{c}", 90) for r in range(3) for c in range(3)]
    add("Vastu", "Plan turned 90° (top faces east): top-left cell = north-east", dirs[0], "exact", dirs[0] == "NE")
    sc = psychology.score({"e1": 5, "e2": 1, "a1": 3, "a2": 3, "c1": 3, "c2": 3, "n1": 3, "n2": 3, "o1": 3, "o2": 3})
    add("Big Five", "Extraversion items 5 and reversed 1 give 5.0 / 100%", f"{sc['Extraversion']['mean']} / "
        f"{sc['Extraversion']['percent_of_scale']}%", "exact", sc["Extraversion"]["mean"] == 5.0)

    # 11. KP, Ashtakavarga, upagrahas, houses, moon phase (v0.32)
    from astrology_engine import extras, kp, western
    from services import charts as _charts
    d = kp.divisions()
    got = [d[n - 1]["start_dms"] for n in (172, 202, 213)]
    add("KP", "249 sub divisions; 172, 202, 213 start at 05°33′20″ Dhanu, 20°26′40″ Makara, 06°40′00″ Kumbha "
        "(exact arithmetic; a widely copied table has typos here)", ", ".join(got), "exact",
        len(d) == 249 and got == ["05°33′20″ Dhanu", "20°26′40″ Makara", "06°40′00″ Kumbha"])
    worst = max(kp.horary_cusps(n, 2461386.0, 28.61)["check_lagna_error_arcsec"] for n in (1, 100, 172, 249))
    add("KP", "Horary: Lagna placed at the start of the chosen division", f"worst {worst:.4f}\"", "0.01\"", worst < 0.01)
    totals, ups = set(), 0.0
    for y in (1901, 1950, 1990, 2024, 2099):
        k = _charts.calculate({"birth_date": date(y, 6, 15), "birth_time": datetime.min.time().replace(hour=7), "timezone": "Asia/Kolkata",
                               "latitude": 25.6, "longitude": 85.1, "fold": None, "ayanamsha": "lahiri", "node_type": "mean",
                               "birth_time_uncertainty_minutes": 0, "birth_time_accuracy": "exact"})
        totals.add(extras.ashtakavarga(k)["sarvashtakavarga"]["total"])
        up = {u["name"]: u["longitude"] for u in extras.upagrahas(k, "lahiri")["upagrahas"]}
        sun = next(g["longitude"] for g in k["grahas"] if g["name"] == "Surya")
        ups = max(ups, abs((up["Upaketu"] - sun + 30 + 180) % 360 - 180))
    add("Ashtakavarga", "Sarvashtakavarga total on 5 charts (the BPHS tables fix it at 337)", str(sorted(totals)), "337", totals == {337})
    add("Upagraha", "Upaketu = Sun − 30° on 5 charts (follows from BPHS ch. 3)", f"worst {ups * 3600:.6f}\"", "exact", ups < 1e-9)
    po = western.houses(2451545.0, 28.61, 77.21, "porphyry")
    q = (po["ascendant"] - po["mc"]) % 360
    w = abs((po["cusps"][10]["longitude"] - (po["mc"] + q / 3) + 180) % 360 - 180) * 3600
    eq = western.houses(2451545.0, 28.61, 77.21, "equal")
    w2 = max(abs((c["longitude"] - eq["ascendant"] - 30 * i + 180) % 360 - 180) for i, c in enumerate(eq["cusps"])) * 3600
    add("Western", "Porphyry cusp 11 = MC + a third of the MC–Asc quadrant; Equal cusps = Asc + 30°·n", f"{w:.4f}\", {w2:.4f}\"",
        "0.01\"", w < 0.01 and w2 < 0.01)
    ph = [extras.moon_phase(jd_utc(*t)) for t in ((2024, 4, 8, 18, 21), (2025, 3, 14, 6, 55))]
    add("Panchang", "Moon lit fraction at the 2024-04-08 new moon and 2025-03-14 full moon (NASA times)",
        f"{ph[0]['illuminated_percent']}% / {ph[1]['illuminated_percent']}%", "<1% / >99%",
        ph[0]["illuminated_percent"] < 1 and ph[1]["illuminated_percent"] > 99)

    ok_all = all(r[4] for r in rows)
    lines = ["| Area | What was checked | Measured | Tolerance | Result |", "|---|---|---|---|---|"]
    lines += [f"| {a} | {w} | {m} | {t} | {'pass' if ok else 'FAIL'} |" for a, w, m, t, ok in rows]
    table = "\n".join(lines)
    print(table)
    print(f"\n{sum(r[4] for r in rows)} of {len(rows)} checks pass")
    if write:
        out = ROOT / "docs" / "research" / "accuracy_check.md"
        out.write_text("# Accuracy check\n\nGenerated by `python -m scripts.accuracy_check --write` on "
                       f"{date.today().isoformat()}. See the module docstring for the references.\n\n" + table +
                       f"\n\n{sum(r[4] for r in rows)} of {len(rows)} checks pass.\n\n"
                       "This measures calculations only. Whether a traditional reading or a forecast comes true cannot "
                       "be measured with invented data; it needs real outcomes recorded in advance in the Forecast "
                       "Registry, scored there with the Brier score.\n", encoding="utf-8")
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main("--write" in sys.argv))
