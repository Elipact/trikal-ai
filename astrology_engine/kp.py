"""Krishnamurti Paddhati (KP): star lord, sub lord, sub-sub lord, Placidus cusps, significators,
ruling planets and the 1-249 horary chart.

Definitions (K. S. Krishnamurti, "KP Reader" I-VI):
- Each nakshatra (13 deg 20 min) is divided into nine subs in Vimshottari order starting from the
  nakshatra's own lord; a sub's span is proportional to its lord's dasha years (years / 120).
  Each sub is divided again the same way, starting from the sub's lord (the sub-sub).
- 27 x 9 = 243 subs; six of them cross a sign boundary and are counted twice, giving the 249
  divisions used for horary numbers.
- Cusps: Placidus, sidereal, with a KP ayanamsha.
- Boundaries are computed with exact fractions of an arcsecond, never from a typed table (a
  widely copied table has typing errors at divisions 172, 202 and 213).

Rules that vary between KP authors are stated where they are applied. No meaning is attached.
"""
from __future__ import annotations

from fractions import Fraction

import swisseph as swe

from astronomy_engine import ephemeris

from .constants import NAKSHATRAS, RASHIS, SIGN_LORDS, VIMSHOTTARI

LORDS = [name for name, _ in VIMSHOTTARI]
YEARS = {name: years for name, years in VIMSHOTTARI}
NAK = Fraction(48000)            # arcseconds in a nakshatra (13 deg 20 min)
SIGN = Fraction(108000)          # arcseconds in a sign
CIRCLE = Fraction(1296000)
WEEKDAY_LORDS = ["Surya", "Chandra", "Mangala", "Budha", "Guru", "Shukra", "Shani"]  # Sunday first


def _seq(start: str) -> list[str]:
    i = LORDS.index(start)
    return LORDS[i:] + LORDS[:i]


def _arcsec(longitude: float) -> Fraction:
    return Fraction(longitude % 360.0).limit_denominator(10 ** 9) * 3600


def lords(longitude: float) -> dict:
    """Sign, star, sub and sub-sub lord of a sidereal longitude (degrees)."""
    a = _arcsec(longitude) % CIRCLE
    n = int(a // NAK)
    star = LORDS[n % 9]
    pos = a - n * NAK
    sub = subsub = None
    for s in _seq(star):
        span = NAK * YEARS[s] / 120
        if pos < span:
            sub = s
            for ss in _seq(s):
                span2 = span * YEARS[ss] / 120
                if pos < span2:
                    subsub = ss
                    break
                pos -= span2
            break
        pos -= span
    if sub is None:          # only reachable through rounding at the very end of a nakshatra
        sub = subsub = _seq(star)[-1]
    if subsub is None:
        subsub = _seq(sub)[-1]
    sign = int(a // SIGN)
    return {"sign": RASHIS[sign], "sign_lord": SIGN_LORDS[sign], "nakshatra": NAKSHATRAS[n], "star_lord": star,
            "sub_lord": sub, "sub_sub_lord": subsub}


def divisions() -> list[dict]:
    """The 249 KP divisions in zodiac order: start/end (degrees), sign, star and sub lord."""
    out = []
    for n in range(27):
        start = n * NAK
        for s in _seq(LORDS[n % 9]):
            end = start + NAK * YEARS[s] / 120
            cut = (start // SIGN + 1) * SIGN
            pieces = [(start, cut), (cut, end)] if start < cut < end else [(start, end)]
            for a, b in pieces:
                out.append({"number": len(out) + 1, "start_deg": float(a / 3600), "end_deg": float(b / 3600),
                            "start_dms": _dms(a), "sign": RASHIS[int(a // SIGN)], "sign_lord": SIGN_LORDS[int(a // SIGN)],
                            "star_lord": LORDS[n % 9], "sub_lord": s})
            start = end
    return out


def _dms(arcsec: Fraction) -> str:
    total = round(arcsec)
    d, rem = divmod(total, 3600)
    return f"{d % 30:02d}°{rem // 60:02d}′{rem % 60:02d}″ {RASHIS[(d // 30) % 12]}"


@ephemeris.locked
def placidus_cusps(jd_ut: float, latitude: float, longitude: float, ayanamsha: str = "kp") -> dict:
    """Twelve sidereal Placidus cusps. Above about 66 degrees of latitude Placidus is undefined
    and Swiss Ephemeris returns Porphyry cusps; that is reported."""
    ephemeris._sid_mode(ayanamsha)
    try:
        cusps, ascmc = swe.houses_ex(jd_ut, latitude, longitude, b"P", swe.FLG_SIDEREAL)
        system = "Placidus"
    except swe.Error:
        cusps, ascmc = swe.houses_ex(jd_ut, latitude, longitude, b"O", swe.FLG_SIDEREAL)
        system = "Porphyry (Placidus is undefined at this latitude)"
    return {"system": system, "cusps": [c % 360.0 for c in cusps[:12]], "mc": ascmc[1] % 360.0}


def house_of(longitude: float, cusps: list[float]) -> int:
    """Cuspal house: house i runs from cusp i up to (not including) cusp i+1."""
    for i in range(12):
        a, b = cusps[i], cusps[(i + 1) % 12]
        span = (b - a) % 360.0
        if (longitude - a) % 360.0 < span:
            return i + 1
    return 12


def significators(grahas: list[dict], cusps: list[float]) -> dict:
    """Four-level significators (A strongest to D weakest), planet-wise and house-wise.

    For a planet P with star lord S:
      A = house occupied by S; B = house occupied by P; C = houses whose cusp sign is owned by S;
      D = houses whose cusp sign is owned by P.
    Rahu and Ketu, which own no sign, also signify what their sign lord signifies (as its agent);
    authors who add conjunction and aspect agency go further, which is not applied here.
    """
    house = {g["name"]: house_of(g["longitude"], cusps) for g in grahas}
    star = {g["name"]: lords(g["longitude"])["star_lord"] for g in grahas}
    sign_lord = {g["name"]: SIGN_LORDS[int(g["longitude"] // 30) % 12] for g in grahas}
    owned = {name: [i + 1 for i, c in enumerate(cusps) if SIGN_LORDS[int(c // 30) % 12] == name] for name in house}
    planet_wise = {}
    for g in grahas:
        p = g["name"]
        levels = {"A": [house[star[p]]] if star[p] in house else [], "B": [house[p]], "C": owned.get(star[p], []), "D": owned.get(p, [])}
        if p in ("Rahu", "Ketu"):
            levels["agent_of"] = sign_lord[p]
            levels["agent_houses"] = sorted({*([house[sign_lord[p]]] if sign_lord[p] in house else []), *owned.get(sign_lord[p], [])})
        planet_wise[p] = levels
    house_wise = {}
    for h in range(1, 13):
        occupants = [p for p in house if house[p] == h]
        lord = SIGN_LORDS[int(cusps[h - 1] // 30) % 12]
        house_wise[h] = {"A": [p for p in house if star[p] in occupants], "B": occupants,
                         "C": [p for p in house if star[p] == lord], "D": [lord]}
    return {"planet_wise": planet_wise, "house_wise": house_wise,
            "rule": "A: planets in the star of occupants; B: occupants; C: planets in the star of the cusp's sign lord; "
                    "D: the cusp's sign lord. Rahu/Ketu also act for their sign lord."}


def ruling_planets(weekday: int, lagna_lon: float, moon_lon: float, grahas: list[dict]) -> dict:
    """KP ruling planets at a moment. weekday: 0 = Sunday (the Vedic day runs from sunrise; the caller
    decides). Rahu/Ketu are added when they occupy a sign owned by a ruling planet (one common rule)."""
    la, mo = lords(lagna_lon), lords(moon_lon)
    items = [("Day lord", WEEKDAY_LORDS[weekday]), ("Lagna sign lord", la["sign_lord"]), ("Lagna star lord", la["star_lord"]),
             ("Lagna sub lord", la["sub_lord"]), ("Moon sign lord", mo["sign_lord"]), ("Moon star lord", mo["star_lord"]),
             ("Moon sub lord", mo["sub_lord"])]
    names = []
    for _, n in items:
        if n not in names:
            names.append(n)
    for g in grahas:
        if g["name"] in ("Rahu", "Ketu") and SIGN_LORDS[int(g["longitude"] // 30) % 12] in names and g["name"] not in names:
            names.append(g["name"])
    return {"items": [{"role": r, "planet": n} for r, n in items], "ruling_planets": names,
            "rule": "Rahu/Ketu are included when placed in a sign owned by a ruling planet."}


@ephemeris.locked
def horary_cusps(number: int, jd_ut: float, latitude: float, ayanamsha: str = "kp") -> dict:
    """KP horary: the Ascendant is set to the start of division ``number`` (1-249) and the other
    Placidus cusps follow for the question's latitude. Solved on the sidereal time (ARMC) by
    bisection, so no clock-time search is needed. Planets are taken at the question time."""
    if not 1 <= number <= 249:
        raise ValueError("Horary number must be 1 to 249")
    if not -66.0 < latitude < 66.0:
        raise ValueError("KP horary needs Placidus cusps, which are undefined beyond 66 degrees of latitude")
    div = divisions()[number - 1]
    ephemeris._sid_mode(ayanamsha)
    ayan = swe.get_ayanamsa_ut(jd_ut)
    eps = swe.calc_ut(jd_ut, swe.ECL_NUT)[0][0]
    target = (div["start_deg"] + ayan) % 360.0
    asc = lambda armc: swe.houses_armc(armc, latitude, eps, b"P")[1][0]  # noqa: E731
    diff = lambda armc: (asc(armc) - target + 180.0) % 360.0 - 180.0  # noqa: E731
    lo = None
    for i in range(360):
        if diff(i) < 0 <= diff(i + 1) and diff(i + 1) - diff(i) < 90:
            lo, hi = float(i), float(i + 1)
            break
    if lo is None:
        raise ValueError("No Ascendant solution found")
    for _ in range(60):
        mid = (lo + hi) / 2
        if diff(mid) < 0:
            lo = mid
        else:
            hi = mid
    cusps, ascmc = swe.houses_armc(hi, latitude, eps, b"P")
    sid = [(c - ayan) % 360.0 for c in cusps[:12]]
    return {"number": number, "division": div, "armc": hi, "cusps": sid, "mc": (ascmc[1] - ayan) % 360.0,
            "check_lagna_error_arcsec": abs(((sid[0] - div["start_deg"] + 180) % 360) - 180) * 3600}


def table(grahas: list[dict], cusps: list[float]) -> dict:
    """Planet and cusp lords table."""
    return {"planets": [{"name": g["name"], "longitude": g["longitude"], "house": house_of(g["longitude"], cusps),
                         **lords(g["longitude"])} for g in grahas],
            "cusps": [{"house": i + 1, "longitude": c, **lords(c)} for i, c in enumerate(cusps)]}
