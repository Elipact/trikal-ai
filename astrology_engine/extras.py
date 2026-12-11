"""Further classical calculations on a natal chart.

Sources: Brihat Parashara Hora Shastra (BPHS) ch. 3 (upagrahas), ch. 29 (Arudha), ch. 45 (Baladi
avasthas), ch. 66-72 (Ashtakavarga, contribution tables as given by B. V. Raman, "Ashtakavarga
System of Prediction"); Surya Siddhanta / Phaladeepika (combustion distances); common muhurta
texts (Tarabala, Chandrabala). Where authors differ, the convention used is stated in the
output. Everything here is a calculation or a label; no effect on life is asserted.
"""
from __future__ import annotations

import swisseph as swe

from astronomy_engine import ephemeris

from .constants import NAKSHATRAS, RASHIS, SIGN_LORDS

SEVEN = ["Surya", "Chandra", "Mangala", "Budha", "Guru", "Shukra", "Shani"]
WEEKDAY_LORDS = SEVEN  # Sunday first

# ---- Ashtakavarga: houses (counted from each contributor, contributor = 1) that give a bindu
AV = {
    "Surya": {"Surya": [1, 2, 4, 7, 8, 9, 10, 11], "Chandra": [3, 6, 10, 11], "Mangala": [1, 2, 4, 7, 8, 9, 10, 11],
              "Budha": [3, 5, 6, 9, 10, 11, 12], "Guru": [5, 6, 9, 11], "Shukra": [6, 7, 12],
              "Shani": [1, 2, 4, 7, 8, 9, 10, 11], "Lagna": [3, 4, 6, 10, 11, 12]},
    "Chandra": {"Surya": [3, 6, 7, 8, 10, 11], "Chandra": [1, 3, 6, 7, 10, 11], "Mangala": [2, 3, 5, 6, 9, 10, 11],
                "Budha": [1, 3, 4, 5, 7, 8, 10, 11], "Guru": [1, 4, 7, 8, 10, 11, 12], "Shukra": [3, 4, 5, 7, 9, 10, 11],
                "Shani": [3, 5, 6, 11], "Lagna": [3, 6, 10, 11]},
    "Mangala": {"Surya": [3, 5, 6, 10, 11], "Chandra": [3, 6, 11], "Mangala": [1, 2, 4, 7, 8, 10, 11],
                "Budha": [3, 5, 6, 11], "Guru": [6, 10, 11, 12], "Shukra": [6, 8, 11, 12],
                "Shani": [1, 4, 7, 8, 9, 10, 11], "Lagna": [1, 3, 6, 10, 11]},
    "Budha": {"Surya": [5, 6, 9, 11, 12], "Chandra": [2, 4, 6, 8, 10, 11], "Mangala": [1, 2, 4, 7, 8, 9, 10, 11],
              "Budha": [1, 3, 5, 6, 9, 10, 11, 12], "Guru": [6, 8, 11, 12], "Shukra": [1, 2, 3, 4, 5, 8, 9, 11],
              "Shani": [1, 2, 4, 7, 8, 9, 10, 11], "Lagna": [1, 2, 4, 6, 8, 10, 11]},
    "Guru": {"Surya": [1, 2, 3, 4, 7, 8, 9, 10, 11], "Chandra": [2, 5, 7, 9, 11], "Mangala": [1, 2, 4, 7, 8, 10, 11],
             "Budha": [1, 2, 4, 5, 6, 9, 10, 11], "Guru": [1, 2, 3, 4, 7, 8, 10, 11], "Shukra": [2, 5, 6, 9, 10, 11],
             "Shani": [3, 5, 6, 12], "Lagna": [1, 2, 4, 5, 6, 7, 9, 10, 11]},
    "Shukra": {"Surya": [8, 11, 12], "Chandra": [1, 2, 3, 4, 5, 8, 9, 11, 12], "Mangala": [3, 5, 6, 9, 11, 12],
               "Budha": [3, 5, 6, 9, 11], "Guru": [5, 8, 9, 10, 11], "Shukra": [1, 2, 3, 4, 5, 8, 9, 10, 11],
               "Shani": [3, 4, 5, 8, 9, 10, 11], "Lagna": [1, 2, 3, 4, 5, 8, 9, 11]},
    "Shani": {"Surya": [1, 2, 4, 7, 8, 10, 11], "Chandra": [3, 6, 11], "Mangala": [3, 5, 6, 10, 11, 12],
              "Budha": [6, 8, 9, 10, 11, 12], "Guru": [5, 6, 11, 12], "Shukra": [6, 11, 12],
              "Shani": [3, 5, 6, 11], "Lagna": [1, 3, 4, 6, 10, 11]},
}
AV_TOTALS = {"Surya": 48, "Chandra": 49, "Mangala": 39, "Budha": 54, "Guru": 56, "Shukra": 52, "Shani": 39}

COMBUSTION = {"Chandra": (12, 12), "Mangala": (17, 17), "Budha": (14, 12), "Guru": (11, 11), "Shukra": (10, 8),
              "Shani": (15, 15)}  # (direct, retrograde) degrees from the Sun
NATURAL_MALEFICS = {"Surya", "Mangala", "Shani", "Rahu", "Ketu"}
NATURAL_BENEFICS = {"Guru", "Shukra", "Budha"}
TARAS = ["Janma", "Sampat", "Vipat", "Kshema", "Pratyari", "Sadhaka", "Vadha", "Mitra", "Param Mitra"]
TARA_GOOD = {"Sampat", "Kshema", "Sadhaka", "Mitra", "Param Mitra"}
CHANDRABALA_GOOD = {1, 3, 6, 7, 10, 11}
BALADI = ["Bala (infant)", "Kumara (youth)", "Yuva (adult)", "Vriddha (old)", "Mrita (dead)"]
PHASES = ["New Moon", "Waxing crescent", "First quarter", "Waxing gibbous", "Full Moon", "Waning gibbous",
          "Last quarter", "Waning crescent"]


def _sign(lon: float) -> int:
    return int(lon % 360.0 // 30)


def _pos(natal: dict) -> dict:
    return {g["name"]: g["longitude"] for g in natal["grahas"]}


# ---- Ashtakavarga ------------------------------------------------------------------------------

def ashtakavarga(natal: dict) -> dict:
    signs = {n: _sign(lon) for n, lon in _pos(natal).items()}
    signs["Lagna"] = _sign(natal["lagna"]["longitude"])
    bav = {}
    for planet, table in AV.items():
        row = [0] * 12
        for contributor, houses in table.items():
            for h in houses:
                row[(signs[contributor] + h - 1) % 12] += 1
        bav[planet] = row
    sav = [sum(bav[p][s] for p in bav) for s in range(12)]
    lagna = signs["Lagna"]
    return {"bhinnashtakavarga": {p: {"by_sign": row, "total": sum(row)} for p, row in bav.items()},
            "sarvashtakavarga": {"by_sign": sav, "total": sum(sav),
                                 "by_house": [sav[(lagna + h) % 12] for h in range(12)]},
            "signs": RASHIS,
            "note": "Bindus per sign from the BPHS contribution tables (B. V. Raman's presentation). The totals are "
                    "fixed by the tables: 48, 49, 39, 54, 56, 52, 39 = 337. Trikona/Ekadhipatya reductions are not applied."}


# ---- upagrahas ---------------------------------------------------------------------------------

def _day_frame(jd: float, lat: float, lon: float, offset_hours: float) -> dict:
    """Sunrise before ``jd``, sunset after it, next sunrise, and the weekday of that sunrise."""
    sr = ephemeris.next_sun_event(jd - 1.0, lat, lon, True)
    if sr is None:
        raise ValueError("No sunrise at this place and date (polar day or night)")
    while True:
        nxt = ephemeris.next_sun_event(sr + 0.01, lat, lon, True)
        if nxt is None or nxt > jd:
            break
        sr = nxt
    ss = ephemeris.next_sun_event(sr, lat, lon, False)
    sr2 = ephemeris.next_sun_event(ss, lat, lon, True)
    weekday = int(sr + offset_hours / 24.0 + 1.5) % 7  # 0 = Sunday
    return {"sunrise": sr, "sunset": ss, "next_sunrise": sr2, "weekday": weekday, "is_day": jd < ss}


def upagrahas(natal: dict, ayanamsha: str) -> dict:
    inp = natal["input"]
    jd, lat, lon = inp["julian_day_ut"], inp["latitude"], inp["longitude"]
    sun = _pos(natal)["Surya"]
    dhuma = (sun + 133 + 1 / 3) % 360
    vyatipata = (360 - dhuma) % 360
    parivesha = (vyatipata + 180) % 360
    indrachapa = (360 - parivesha) % 360
    upaketu = (indrachapa + 16 + 2 / 3) % 360
    out = [{"name": n, "longitude": v, "rashi": RASHIS[_sign(v)], "method": "from the Sun (BPHS ch. 3)"}
           for n, v in (("Dhuma", dhuma), ("Vyatipata", vyatipata), ("Parivesha", parivesha),
                        ("Indrachapa", indrachapa), ("Upaketu", upaketu))]
    f = _day_frame(jd, lat, lon, inp["utc_offset_hours"])
    start, end = (f["sunrise"], f["sunset"]) if f["is_day"] else (f["sunset"], f["next_sunrise"])
    part = (end - start) / 8
    first = f["weekday"] if f["is_day"] else (f["weekday"] + 4) % 7
    lord_part = {WEEKDAY_LORDS[(first + k) % 7]: k for k in range(7)}
    for name, lord, frac in (("Kala", "Surya", 0), ("Mrityu", "Mangala", 0), ("Ardhaprahara", "Budha", 0),
                             ("Yamaghantaka", "Guru", 0), ("Gulika", "Shani", 0), ("Mandi", "Shani", 0.5)):
        t = start + (lord_part[lord] + frac) * part
        v = ephemeris.sidereal_ascendant(t, lat, lon, ayanamsha)
        out.append({"name": name, "longitude": v, "rashi": RASHIS[_sign(v)],
                    "method": f"Lagna at the {'middle' if frac else 'start'} of {lord}'s eighth of the "
                              f"{'day' if f['is_day'] else 'night'}"})
    return {"upagrahas": out, "birth_in": "day" if f["is_day"] else "night",
            "note": "Gulika is taken at the start of Saturn's part and Mandi at its middle; some authors treat them as "
                    "one point or use the end of the part."}


# ---- states and yogas -------------------------------------------------------------------------------

def combustion(natal: dict) -> list[dict]:
    pos, out = _pos(natal), []
    retro = {g["name"]: g.get("retrograde", False) for g in natal["grahas"]}
    for name, (direct, rdist) in COMBUSTION.items():
        d = abs((pos[name] - pos["Surya"] + 180) % 360 - 180)
        limit = rdist if retro[name] else direct
        out.append({"graha": name, "distance_from_sun": round(d, 2), "limit": limit, "combust": d <= limit})
    return out


def baladi(natal: dict) -> list[dict]:
    out = []
    for g in natal["grahas"]:
        if g["name"] in ("Rahu", "Ketu"):
            continue
        s, deg = _sign(g["longitude"]), g["longitude"] % 30
        i = min(int(deg // 6), 4)
        out.append({"graha": g["name"], "avastha": BALADI[i if s % 2 == 0 else 4 - i]})
    return out


def gandanta(natal: dict) -> list[dict]:
    pts = {"Lagna": natal["lagna"]["longitude"], **_pos(natal)}
    out = []
    for name, lon in pts.items():
        d = min(abs((lon - b + 180) % 360 - 180) for b in (0, 120, 240))
        if d <= 10 / 3:
            out.append({"point": name, "degrees_from_junction": round(d, 3)})
    return out


def kaal_sarp(natal: dict) -> dict:
    pos = _pos(natal)
    rahu = pos["Rahu"]
    rel = [(pos[p] - rahu) % 360 for p in SEVEN]
    one_side = all(0 < r < 180 for r in rel) or all(180 < r < 360 for r in rel)
    return {"present": one_side, "rule": "All seven grahas strictly within one half of the zodiac bounded by Rahu and "
                                         "Ketu. Partial forms and cancellations are not assessed."}


def kartari(natal: dict) -> list[dict]:
    signs = {}
    for g in natal["grahas"]:
        signs.setdefault(_sign(g["longitude"]), set()).add(g["name"])
    pts = {"Lagna": natal["lagna"]["longitude"], **{p: lon for p, lon in _pos(natal).items()}}
    out = []
    for name, lon in pts.items():
        s = _sign(lon)
        before, after = signs.get((s - 1) % 12, set()) - {name}, signs.get((s + 1) % 12, set()) - {name}
        if before & NATURAL_MALEFICS and after & NATURAL_MALEFICS:
            out.append({"point": name, "type": "Papa kartari (malefics on both sides)"})
        elif before & NATURAL_BENEFICS and after & NATURAL_BENEFICS:
            out.append({"point": name, "type": "Shubha kartari (benefics on both sides)"})
    return out


def vargottama(natal: dict) -> list[str]:
    return [g["name"] for g in natal["grahas"] if g["rashi_index"] == g["navamsa_rashi_index"]]


def arudhas(natal: dict) -> list[dict]:
    """Arudha (pada) of each house, BPHS ch. 29: count from the house to its lord, then as many
    again from the lord. If that lands in the house itself take the 10th from it; if in the 7th
    from the house, take the 4th from the house."""
    pos = _pos(natal)
    lagna = _sign(natal["lagna"]["longitude"])
    out = []
    for h in range(12):
        s = (lagna + h) % 12
        lord = SIGN_LORDS[s]
        ls = _sign(pos[lord])
        a = (ls + (ls - s) % 12) % 12
        if a == s:
            a = (s + 9) % 12
        elif a == (s + 6) % 12:
            a = (s + 3) % 12
        out.append({"house": h + 1, "name": "Arudha Lagna (AL)" if h == 0 else ("Upapada (UL)" if h == 11 else f"A{h + 1}"),
                    "rashi": RASHIS[a], "house_from_lagna": (a - lagna) % 12 + 1})
    return out


# ---- day qualities -------------------------------------------------------------------------------

def tarabala(birth_nakshatra: int, day_nakshatra: int) -> dict:
    """Both 1-based nakshatra numbers. Count from the birth star to the day's star, inclusive."""
    n = (day_nakshatra - birth_nakshatra) % 27 + 1
    t = TARAS[(n - 1) % 9]
    return {"count": n, "tara": t, "favourable_in_tradition": t in TARA_GOOD}


def chandrabala(birth_moon_sign: int, day_moon_sign: int) -> dict:
    """Both 1-based sign numbers."""
    n = (day_moon_sign - birth_moon_sign) % 12 + 1
    return {"count": n, "favourable_in_tradition": n in CHANDRABALA_GOOD}


@ephemeris.locked
def moon_phase(jd: float) -> dict:
    s = swe.calc_ut(jd, swe.SUN, swe.FLG_MOSEPH)[0][0]
    m = swe.calc_ut(jd, swe.MOON, swe.FLG_MOSEPH)[0][0]
    elong = (m - s) % 360
    lit = swe.pheno_ut(jd, swe.MOON, swe.FLG_MOSEPH)[1]
    return {"elongation": round(elong, 3), "illuminated_percent": round(lit * 100, 1),
            "phase": PHASES[int(((elong + 22.5) % 360) // 45)], "waxing": elong < 180}


def all_extras(natal: dict, ayanamsha: str) -> dict:
    return {"ashtakavarga": ashtakavarga(natal), "upagrahas": upagrahas(natal, ayanamsha), "combustion": combustion(natal),
            "baladi_avastha": baladi(natal), "gandanta": gandanta(natal), "kaal_sarp": kaal_sarp(natal),
            "kartari": kartari(natal), "vargottama": vargottama(natal), "arudha": arudhas(natal),
            "moon_phase_at_birth": moon_phase(natal["input"]["julian_day_ut"]),
            "nakshatras": NAKSHATRAS}
