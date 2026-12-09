"""The sixteen Parashari divisional charts (Shodashavarga).

Each Varga has its own rule; there is deliberately no single generic formula.
The rules are the standard Parashari ones as described in Brihat Parashara
Hora Shastra's chapter on the sixteen divisions and used as defaults by
mainstream Jyotish software. Some Vargas have other variants in other schools
(for example Parivritti or Kashinatha Hora, Jagannatha Drekkana); those are
NOT implemented and would be separate, explicitly selected methods.

Signs are 0-based (0 = Mesha). "Odd" signs are Mesha, Mithuna, ... (index even).
Sign quality: movable = index % 3 == 0, fixed = 1, dual = 2.
Element: fire = index % 4 == 0, earth = 1, air = 2, water = 3.
"""
from __future__ import annotations

VARGAS: dict[int, tuple[str, str]] = {
    1: ("Rashi", "the sign itself"),
    2: ("Hora", "odd signs: first half Simha (Sun), second half Karka (Moon); even signs reversed"),
    3: ("Drekkana", "three 10-degree parts: the sign itself, the 5th from it, the 9th from it"),
    4: ("Chaturthamsha", "four parts: the sign itself, the 4th, 7th and 10th from it"),
    7: ("Saptamsha", "seven parts counted from the sign itself (odd signs) or the 7th from it (even signs)"),
    9: ("Navamsa", "nine parts counted from the sign itself (movable), the 9th (fixed) or the 5th (dual)"),
    10: ("Dashamsha", "ten parts counted from the sign itself (odd signs) or the 9th from it (even signs)"),
    12: ("Dwadashamsha", "twelve parts counted from the sign itself"),
    16: ("Shodashamsha", "sixteen parts counted from Mesha (movable), Simha (fixed) or Dhanu (dual)"),
    20: ("Vimshamsha", "twenty parts counted from Mesha (movable), Dhanu (fixed) or Simha (dual)"),
    24: ("Chaturvimshamsha", "twenty-four parts counted from Simha (odd signs) or Karka (even signs)"),
    27: ("Saptavimshamsha", "twenty-seven parts counted from Mesha (fire), Karka (earth), Tula (air) or Makara (water)"),
    30: ("Trimshamsha", "five unequal parts ruled by Mars, Saturn, Jupiter, Mercury, Venus (odd signs) "
                        "or Venus, Mercury, Jupiter, Saturn, Mars (even signs)"),
    40: ("Khavedamsha", "forty parts counted from Mesha (odd signs) or Tula (even signs)"),
    45: ("Akshavedamsha", "forty-five parts counted from Mesha (movable), Simha (fixed) or Dhanu (dual)"),
    60: ("Shashtiamsha", "sixty parts counted from the sign itself"),
}

BOUNDARY_TOLERANCE = 1e-9  # in units of one part

# Trimshamsha: (upper bound in degrees, resulting sign).
_D30_ODD = [(5, 0), (10, 10), (18, 8), (25, 2), (30, 6)]    # Mesha, Kumbha, Dhanu, Mithuna, Tula
_D30_EVEN = [(5, 1), (12, 5), (20, 11), (25, 9), (30, 7)]   # Vrishabha, Kanya, Meena, Makara, Vrishchika


def _part(deg: float, n: int) -> int:
    """0-based index of the n-fold part that ``deg`` (0..30) falls in.

    Boundaries such as 30/7 degrees cannot be stored exactly as binary floats, so a value
    within BOUNDARY_TOLERANCE of a part's start is counted as inside that part. The
    tolerance is at most 3e-8 degrees (about a ten-thousandth of an arcsecond), far below
    the precision of any ephemeris."""
    return min(int(deg * n / 30.0 + BOUNDARY_TOLERANCE), n - 1)


def varga_sign(division: int, longitude: float) -> int:
    """0-based sign occupied in the given divisional chart."""
    if division not in VARGAS:
        raise ValueError(f"Unsupported Varga D{division}; supported: {sorted(VARGAS)}")
    lon = longitude % 360.0
    sign, deg = int(lon // 30.0), lon % 30.0
    odd, quality, element = sign % 2 == 0, sign % 3, sign % 4

    if division == 1:
        return sign
    if division == 2:
        first_half = deg < 15.0
        return 4 if first_half == odd else 3
    if division == 3:
        return (sign + 4 * _part(deg, 3)) % 12
    if division == 4:
        return (sign + 3 * _part(deg, 4)) % 12
    if division == 30:
        for upper, result in (_D30_ODD if odd else _D30_EVEN):
            if deg < upper:
                return result
        return (_D30_ODD if odd else _D30_EVEN)[-1][1]

    part = _part(deg, division)
    if division == 7:
        start = sign if odd else sign + 6
    elif division == 9:
        start = sign + (0, 8, 4)[quality]
    elif division == 10:
        start = sign if odd else sign + 8
    elif division in (12, 60):
        start = sign
    elif division in (16, 45):
        start = (0, 4, 8)[quality]
    elif division == 20:
        start = (0, 8, 4)[quality]
    elif division == 24:
        start = 4 if odd else 3
    elif division == 27:
        start = (0, 3, 6, 9)[element]
    else:  # 40
        start = 0 if odd else 6
    return (start + part) % 12
