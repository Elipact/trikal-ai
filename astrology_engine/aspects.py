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
