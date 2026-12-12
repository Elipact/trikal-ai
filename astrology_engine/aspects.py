"""Parashari graha drishti (full sign aspects) as a table.

Used for the natal chart (grahas aspecting grahas of the same chart) and for transits (grahas
at a later moment aspecting the natal placements). Geometry only: no meaning is attached.
"""
from __future__ import annotations

from .constants import GRAHA_DRISHTI, RASHIS

CONVENTION = ("Parashari full sign aspects: every graha aspects the 7th sign from itself; Mangala also "
              "the 4th and 8th, Guru the 5th and 9th, Shani the 3rd and 10th. Partial aspects are not "
              "modelled; aspects of Rahu and Ketu are not assigned.")


def drishti_table(aspecting: dict[str, int], targets: dict[str, int], lagna_sign: int,
                  same_chart: bool = True) -> list[dict]:
    """``aspecting`` and ``targets`` map graha name -> sign index 0-11. ``lagna_sign`` numbers the
    houses. With ``same_chart`` a graha is never listed as aspecting itself."""
    rows = []
    for name, offsets in GRAHA_DRISHTI.items():
        if name not in aspecting:
            continue
        own = aspecting[name]
        rows.append({
            "graha": name, "from_rashi": RASHIS[own],
            "aspects": [{"count_from_graha": h, "rashi": RASHIS[(own + h - 1) % 12],
                         "house": ((own + h - 1) % 12 - lagna_sign) % 12 + 1,
                         "grahas": [n for n, x in targets.items()
                                    if x == (own + h - 1) % 12 and not (same_chart and n == name)]}
                        for h in offsets]})
    return rows


# BPHS (Graha Drishti chapter): every graha looks at the 3rd and 10th with a quarter, the 5th and 9th
# with a half, the 4th and 8th with three quarters and the 7th fully. Shani sees the 3rd and 10th,
# Guru the 5th and 9th, and Mangala the 4th and 8th fully. Counted by whole signs.
PARTIAL_STRENGTH = {3: 0.25, 10: 0.25, 5: 0.5, 9: 0.5, 4: 0.75, 8: 0.75, 7: 1.0}
SPECIAL_FULL = {"Shani": (3, 10), "Guru": (5, 9), "Mangala": (4, 8)}
PARTIAL_GRAHAS = ("Surya", "Chandra", "Mangala", "Budha", "Guru", "Shukra", "Shani")
PARTIAL_CONVENTION = ("BPHS graha drishti by whole signs: 3rd and 10th a quarter, 5th and 9th a half, 4th and 8th "
                      "three quarters, 7th full; Shani's 3rd/10th, Guru's 5th/9th and Mangala's 4th/8th are full. "
                      "Rahu and Ketu are given no aspect (BPHS assigns none; later authors disagree).")


def partial_drishti(sign_of: dict[str, int], lagna_sign: int) -> list[dict]:
    """``sign_of`` maps graha -> sign 0-11. One row per graha with the strength (0.25-1) on each counted sign."""
    rows = []
    for name in PARTIAL_GRAHAS:
        if name not in sign_of:
            continue
        own = sign_of[name]
        looks = []
        for count in sorted(PARTIAL_STRENGTH):
            strength = 1.0 if count in SPECIAL_FULL.get(name, ()) else PARTIAL_STRENGTH[count]
            sign = (own + count - 1) % 12
            looks.append({"count_from_graha": count, "strength": strength, "rashi": RASHIS[sign],
                          "house": (sign - lagna_sign) % 12 + 1,
                          "grahas": [n for n, x in sign_of.items() if x == sign and n != name]})
        rows.append({"graha": name, "from_rashi": RASHIS[own], "aspects": looks})
    return rows
