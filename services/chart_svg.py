"""Kundali chart drawings as SVG, in four layouts. One implementation serves the web page and
the printable report, so what is drawn is tested once.

Input is always the same: twelve houses in order from the Lagna, each with its sign number
(1 = Mesha ... 12 = Meena) and the Grahas in it. Nothing is calculated here.

Layouts
  north     North Indian diamond. Houses are fixed in place (house 1 top centre, running
            anticlockwise); the number in each house is its sign.
  south     South Indian square. Signs are fixed in place (Meena top-left, running clockwise);
            the Lagna's sign is marked.
  east      East Indian (Bengal/Odisha) square. Signs are fixed in place (Mesha top centre,
            running anticlockwise, two signs sharing each corner); the Lagna's sign is marked.
  circular  A wheel of twelve fixed 30-degree sign sectors (Mesha starting at the left, running
            anticlockwise); the Lagna's sector is marked.

Every cell is emitted as <g data-sign="n" data-house="h"> so the contents of a drawing can be
checked against the data it was made from.
"""
from __future__ import annotations

import math
from html import escape

STYLES = ("north", "south", "east", "circular")
GRAHAS = ("Surya", "Chandra", "Mangala", "Budha", "Guru", "Shukra", "Shani", "Rahu", "Ketu")
ABBR = {"Surya": "Su", "Chandra": "Ch", "Mangala": "Ma", "Budha": "Bu", "Guru": "Gu", "Shukra": "Sk",
        "Shani": "Sa", "Rahu": "Ra", "Ketu": "Ke"}
SIGN_ABBR = ["Mes", "Vrb", "Mit", "Kar", "Sim", "Kan", "Tul", "Vrc", "Dha", "Mak", "Kum", "Mee"]
SIGN_NAMES = ["Mesha", "Vrishabha", "Mithuna", "Karka", "Simha", "Kanya", "Tula", "Vrishchika", "Dhanu",
              "Makara", "Kumbha", "Meena"]
LAGNA = "Lg"

# North Indian: text anchor of house 1..12.
NORTH_POS = [(200, 105), (100, 48), (48, 105), (100, 200), (48, 300), (100, 358), (200, 300), (300, 358),
             (352, 300), (300, 200), (352, 105), (300, 48)]
# South Indian: (column, row) of sign 1..12 in a 4 x 4 grid.
SOUTH_CELL = [(1, 0), (2, 0), (3, 0), (3, 1), (3, 2), (3, 3), (2, 3), (1, 3), (0, 3), (0, 2), (0, 1), (0, 0)]
# East Indian: text anchor of sign 1..12 (corner cells are split by a diagonal into two triangles).
EAST_POS = [(200, 62), (89, 40), (40, 92), (62, 200), (40, 308), (89, 360), (200, 338), (311, 360),
            (360, 308), (338, 200), (360, 92), (311, 40)]


class ChartError(ValueError):
    pass


def validate(houses: list[dict]) -> None:
    """Twelve consecutive signs starting anywhere, each Graha in at most one house."""
    if not isinstance(houses, list) or len(houses) != 12:
        raise ChartError("exactly twelve houses are required")
    seen: set[str] = set()
    first = houses[0].get("rashi_index") if isinstance(houses[0], dict) else None
    if not isinstance(first, int) or isinstance(first, bool) or not 1 <= first <= 12:
        raise ChartError("rashi_index must be a whole number from 1 to 12")
    for i, h in enumerate(houses):
        if not isinstance(h, dict) or h.get("rashi_index") != (first - 1 + i) % 12 + 1:
            raise ChartError("houses must list consecutive signs starting from the Lagna's sign")
        grahas = h.get("grahas")
        if not isinstance(grahas, list):
            raise ChartError("each house needs a list of grahas")
        for g in grahas:
            if g not in GRAHAS:
                raise ChartError(f"unknown graha {g!r}")
            if g in seen:
                raise ChartError(f"{g} appears in more than one house")
            seen.add(g)


def _lines(names: list[str], per_line: int) -> list[str]:
    return [" ".join(names[i:i + per_line]) for i in range(0, len(names), per_line)]


def _cell(sign: int, house: int, x: float, y: float, label: str, names: list[str], *, per_line: int = 3,
          line_height: int = 15, small: bool = False, centre: bool = False) -> str:
    """One sign's label and occupants. With ``centre`` the block of lines is centred on (x, y)
    instead of growing downward from it, so a crowded cell near an edge stays inside the chart."""
    cls = ' class="small"' if small else ""
    lines = _lines(names, per_line)
    if centre:
        y -= max(len(lines) - 1, 0) * line_height / 2  # an empty cell is not shifted
    parts = [f'<g data-sign="{sign}" data-house="{house}">',
             f'<text x="{x:g}" y="{y - line_height + 1:g}" class="sign">{label}</text>']
    for i, line in enumerate(lines):
        parts.append(f'<text x="{x:g}" y="{y + 4 + i * line_height:g}"{cls}>{line}</text>')
    return "".join(parts) + "</g>"


def _names(house: dict, is_lagna: bool) -> list[str]:
    return ([LAGNA] if is_lagna else []) + [ABBR[g] for g in house["grahas"]]


def _open(title: str, style: str, lagna_sign: int) -> str:
    label = f"{title}: {style} layout, Lagna in {SIGN_NAMES[lagna_sign - 1]}"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400" class="chart chart-{style}" '
            f'role="img" aria-label="{escape(label, quote=True)}"><title>{escape(label)}</title>')


def north(houses: list[dict], title: str = "Chart") -> str:
    out = [_open(title, "north", houses[0]["rashi_index"]), '<rect x="2" y="2" width="396" height="396"/>']
    for x1, y1, x2, y2 in ((2, 2, 398, 398), (398, 2, 2, 398), (200, 2, 2, 200), (2, 200, 200, 398),
                           (200, 398, 398, 200), (398, 200, 200, 2)):
        out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"/>')
    for i, h in enumerate(houses):
        x, y = NORTH_POS[i]
        out.append(_cell(h["rashi_index"], i + 1, x, y, str(h["rashi_index"]), _names(h, i == 0)))
    return "".join(out) + "</svg>"


def south(houses: list[dict], title: str = "Chart") -> str:
    lagna = houses[0]["rashi_index"]
    out = [_open(title, "south", lagna), '<rect x="2" y="2" width="396" height="396"/>']
    for k in (100, 200, 300):
        if k == 200:  # the centre lines stop at the empty middle block
            out += [f'<line x1="{k}" y1="2" x2="{k}" y2="100"/>', f'<line x1="{k}" y1="300" x2="{k}" y2="398"/>',
                    f'<line x1="2" y1="{k}" x2="100" y2="{k}"/>', f'<line x1="300" y1="{k}" x2="398" y2="{k}"/>']
        else:
            out += [f'<line x1="{k}" y1="2" x2="{k}" y2="398"/>', f'<line x1="2" y1="{k}" x2="398" y2="{k}"/>']
    for i, h in enumerate(houses):
        sign = h["rashi_index"]
        col, row = SOUTH_CELL[sign - 1]
        if i == 0:  # Lagna mark: a short diagonal in the cell's top-left corner
            out.append(f'<line class="lagna" x1="{col * 100 + 2}" y1="{row * 100 + 26}" x2="{col * 100 + 26}" y2="{row * 100 + 2}"/>')
        out.append(_cell(sign, i + 1, col * 100 + 50, row * 100 + 46, SIGN_ABBR[sign - 1], _names(h, i == 0)))
    out.append(f'<text x="200" y="204" class="centre">{escape(title)}</text>')
    return "".join(out) + "</svg>"


def east(houses: list[dict], title: str = "Chart") -> str:
    lagna = houses[0]["rashi_index"]
    a, b = 400 / 3, 800 / 3
    out = [_open(title, "east", lagna), '<rect x="2" y="2" width="396" height="396"/>']
    for k in (a, b):
        out += [f'<line x1="{k:.1f}" y1="2" x2="{k:.1f}" y2="398"/>', f'<line x1="2" y1="{k:.1f}" x2="398" y2="{k:.1f}"/>']
    for x1, y1, x2, y2 in ((2, 2, a, a), (398, 2, b, a), (2, 398, a, b), (398, 398, b, b)):
        out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>')
    for i, h in enumerate(houses):
        sign = h["rashi_index"]
        x, y = EAST_POS[sign - 1]
        corner = sign % 3 != 1  # signs 1, 4, 7, 10 have a full cell; the others share a corner
        names = _names(h, i == 0)
        if i == 0:  # Lagna mark: a bar along the outer edge of the Lagna sign's cell
            edge = {1: (140, 5, 260, 5), 4: (5, 140, 5, 260), 7: (140, 395, 260, 395), 10: (395, 140, 395, 260),
                    2: (40, 5, 128, 5), 12: (272, 5, 360, 5), 3: (5, 40, 5, 128), 5: (5, 272, 5, 360),
                    6: (40, 395, 128, 395), 8: (272, 395, 360, 395), 9: (395, 272, 395, 360), 11: (395, 40, 395, 128)}[sign]
            out.append('<line class="lagna" x1="{}" y1="{}" x2="{}" y2="{}"/>'.format(*edge))
        out.append(_cell(sign, i + 1, x, y, SIGN_ABBR[sign - 1], names, per_line=3,
                         line_height=11 if corner else 15, small=corner, centre=corner))
    out.append(f'<text x="200" y="204" class="centre">{escape(title)}</text>')
    return "".join(out) + "</svg>"


def circular(houses: list[dict], title: str = "Chart") -> str:
    lagna = houses[0]["rashi_index"]
    out = [_open(title, "circular", lagna), '<circle cx="200" cy="200" r="196"/>', '<circle cx="200" cy="200" r="70"/>']

    def point(deg: float, r: float) -> tuple[float, float]:
        # Sign 1 starts at the left; angles increase anticlockwise on screen.
        rad = math.radians(180 + deg)
        return 200 + r * math.cos(rad), 200 - r * math.sin(rad)
    for s in range(12):
        x1, y1 = point(s * 30, 70)
        x2, y2 = point(s * 30, 196)
        out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>')
    for i, h in enumerate(houses):
        sign = h["rashi_index"]
        mid = (sign - 1) * 30 + 15
        if i == 0:
            (ax, ay), (bx, by) = point(mid - 15, 196), point(mid + 15, 196)
            out.append(f'<path class="lagna" d="M{ax:.1f} {ay:.1f} A196 196 0 0 0 {bx:.1f} {by:.1f}"/>')
        x, y = point(mid, 138)
        out.append(_cell(sign, i + 1, round(x, 1), round(y, 1), SIGN_ABBR[sign - 1], _names(h, i == 0),
                         per_line=3, line_height=11, small=True, centre=True))
    out.append(f'<text x="200" y="204" class="centre">{escape(title)}</text>')
    return "".join(out) + "</svg>"


RENDERERS = {"north": north, "south": south, "east": east, "circular": circular}


def render(houses: list[dict], title: str = "Chart", style: str = "north") -> str:
    if style not in RENDERERS:
        raise ChartError(f"style must be one of {STYLES}")
    validate(houses)
    return RENDERERS[style](houses, title[:60])


# One stylesheet for charts wherever they are shown.
CSS = """svg.chart line, svg.chart rect, svg.chart circle, svg.chart path { stroke: currentColor; stroke-width: 1.5; fill: none; }
svg.chart text { font-size: 13px; text-anchor: middle; fill: currentColor; }
svg.chart text.small { font-size: 11px; }
svg.chart text.sign { fill: var(--accent, #b4531a); font-size: 10px; }
svg.chart text.centre { font-size: 12px; opacity: .75; }
svg.chart .lagna { stroke: var(--accent, #b4531a); stroke-width: 3; }"""
