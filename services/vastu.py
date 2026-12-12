"""Vastu Mandala evaluator: rooms placed on a 3 x 3 plan, turned by a compass bearing, scored against
common Vastu placement conventions, with no-demolition remedies and plain building-science advice.

Model:
- The owner draws the plan as a 3 x 3 grid (cell "r,c", r and c 0..2; row 0 is the top of the drawing).
- ``bearing`` is the compass direction the top of the drawing faces (0 = north, 90 = east, 0-359).
- A cell's direction is the angle from the plan's centre to the cell, turned by the bearing, rounded
  to the nearest of eight directions (45 degree sectors). The centre cell is the Brahmasthan.

The placement table follows the conventions repeated across modern Vastu books (for example kitchen
south-east, puja north-east, master bedroom south-west). Classical texts (Mayamata, Manasara,
Samarangana Sutradhara, Brihat Samhita) plan temples and settlements in far more detail and do not
all agree; this is a simplified household reading, labelled as such.
"""
from __future__ import annotations

import math

DIRECTIONS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
DIRECTION_INFO = {
    "N": {"name": "North (Uttara)", "deity": "Kubera", "element": "Jala (water)"},
    "NE": {"name": "North-east (Ishanya)", "deity": "Ishana", "element": "Jala (water)"},
    "E": {"name": "East (Purva)", "deity": "Indra / Surya", "element": "Vayu-Agni boundary, morning sun"},
    "SE": {"name": "South-east (Agneya)", "deity": "Agni", "element": "Agni (fire)"},
    "S": {"name": "South (Dakshina)", "deity": "Yama", "element": "Agni-Prithvi"},
    "SW": {"name": "South-west (Nairritya)", "deity": "Nirriti", "element": "Prithvi (earth)"},
    "W": {"name": "West (Paschima)", "deity": "Varuna", "element": "Jala-Vayu, evening sun"},
    "NW": {"name": "North-west (Vayavya)", "deity": "Vayu", "element": "Vayu (air)"},
    "C": {"name": "Centre (Brahmasthan)", "deity": "Brahma", "element": "Akasha (space)"},
}
PANCHA_TATTVA = {"Akasha": ["C"], "Vayu": ["NW"], "Agni": ["SE"], "Jala": ["NE", "N"], "Prithvi": ["SW"]}

# room -> (preferred directions, acceptable directions). Anything else is "discouraged".
ROOMS = {
    "residential": {
        "entrance": (["N", "NE", "E"], ["NW", "W"]), "living": (["N", "NE", "E"], ["NW", "W"]),
        "kitchen": (["SE"], ["NW", "E"]), "master_bedroom": (["SW"], ["S", "W"]), "bedroom": (["W", "S", "NW"], ["SW", "E"]),
        "children_bedroom": (["W", "NW"], ["E", "N"]), "puja": (["NE"], ["E", "N"]), "dining": (["W", "E"], ["S", "N"]),
        "toilet": (["NW", "W"], ["S", "SE"]), "bathroom": (["E", "N", "NW"], ["W"]), "study": (["NE", "E", "N", "W"], ["NW"]),
        "store": (["SW", "S", "W"], ["NW"]), "staircase": (["S", "W", "SW"], ["SE", "NW"]), "guest_room": (["NW"], ["W", "N"]),
        "open_courtyard": (["C"], ["NE", "N", "E"]), "water_tank_underground": (["NE", "N"], ["E"]),
        "water_tank_overhead": (["SW", "W"], ["S"]), "borewell": (["NE", "N", "E"], ["W"]), "septic_tank": (["NW", "W"], ["S", "E"]),
        "parking": (["NW", "SE"], ["N", "E"]),
    },
    "workspace": {
        "entrance": (["N", "NE", "E"], ["NW", "W"]), "owner_cabin": (["SW"], ["S", "W"]), "workstations": (["N", "E", "W"], ["NW"]),
        "meeting_room": (["NW", "W"], ["N", "E"]), "reception": (["NE", "N", "E"], ["NW"]), "accounts": (["N", "SE"], ["E"]),
        "server_room": (["SE"], ["S", "NW"]), "pantry": (["SE"], ["NW"]), "toilet": (["NW", "W"], ["S"]),
        "store": (["SW", "S", "W"], ["NW"]), "open_area": (["C"], ["N", "E", "NE"]),
    },
    "commercial": {
        "entrance": (["N", "NE", "E"], ["NW", "W"]), "cash_counter": (["N", "SW"], ["E", "W"]), "display": (["N", "E", "NE"], ["W", "NW"]),
        "storage": (["SW", "S", "W"], ["NW"]), "owner_seat": (["SW"], ["S", "W"]), "pantry": (["SE"], ["NW"]),
        "toilet": (["NW", "W"], ["S"]), "fitting_room": (["W", "NW"], ["S"]), "open_area": (["C"], ["N", "E", "NE"]),
    },
}
HEAVY = {"store", "storage", "staircase", "water_tank_overhead", "master_bedroom", "owner_cabin", "owner_seat"}
WET = {"toilet", "bathroom"}

PRACTICAL = {
    "kitchen": "Put the hob where you face east while cooking if you can, near a window or an exhaust fan; cross-ventilation "
               "clears heat and smoke.",
    "toilet": "Keep the door closed and an exhaust fan running; a window on an outside wall keeps the room dry.",
    "bathroom": "An outside window or an exhaust fan prevents damp and mould.",
    "master_bedroom": "Thick walls on the south and west keep the room cooler in the afternoon in most of India.",
    "bedroom": "Darkness and a quiet wall matter most for sleep; keep screens out of reach of the bed.",
    "study": "Morning light from the east or north light is steady and glare-free for reading.",
    "puja": "A clean, quiet corner with daylight; avoid sharing a wall with a toilet.",
    "workstations": "Place desks at right angles to windows to avoid glare on screens; keep walkways at least 90 cm wide.",
    "living": "North and east windows give daylight without harsh afternoon heat.",
    "entrance": "Good lighting and a clear, uncluttered path at the door.",
    "server_room": "Equipment needs cooling and airflow; avoid rooms that take the afternoon sun.",
}


def direction_of(cell: str, bearing: float) -> str:
    try:
        r, c = (int(x) for x in cell.split(","))
    except ValueError as exc:
        raise ValueError("cell must look like '0,2'") from exc
    if not (0 <= r <= 2 and 0 <= c <= 2):
        raise ValueError("cell row and column must be 0, 1 or 2")
    if (r, c) == (1, 1):
        return "C"
    dx, dy = c - 1, 1 - r  # right and up on the drawing
    angle = (math.degrees(math.atan2(dx, dy)) + bearing) % 360.0  # 0 = top of drawing, clockwise
    return DIRECTIONS[int(((angle + 22.5) % 360.0) // 45.0)]


# The plot itself, as the common Vastu texts describe it: (preferred answers, acceptable answers, reason)
SITE = {
    "plot_shape": ({"square", "rectangle"}, {"rectangle_long"}, "A square or rectangular plot is preferred; irregular and "
                   "triangular plots are discouraged."),
    "cut_corner": ({"none"}, {"SE", "NW"}, "A missing (cut) corner is discouraged, the north-east most of all, then the south-west."),
    "extended_corner": ({"none", "NE"}, {"N", "E"}, "An extension towards the north-east is welcomed; extensions to the "
                        "south-west, south-east or north-west are discouraged."),
    "lower_side": ({"N", "E", "NE"}, {"flat"}, "Ground sloping down towards the north or east (water flowing to the north-east) "
                   "is preferred; sloping down to the south or west is discouraged."),
    "road_side": ({"N", "E", "NE"}, {"S", "W", "NW", "SE", "SW"}, "Every road side is usable with a well-placed entrance; north "
                  "and east roads are often called most favourable."),
}


def site_checks(site: dict) -> list[dict]:
    out = []
    for key, val in site.items():
        if key not in SITE:
            raise ValueError(f"Unknown site question {key!r}; use one of {sorted(SITE)}")
        if val in (None, "", "unknown"):
            continue
        good, ok, why = SITE[key]
        points = 2 if val in good else 1 if val in ok else 0
        out.append({"check": key, "answer": val, "points": points, "verdict": ["discouraged", "acceptable", "preferred"][points],
                    "rule": why})
    return out


def evaluate(layout: str, bearing: float, rooms: list[dict], site: dict | None = None) -> dict:
    if layout not in ROOMS:
        raise ValueError(f"layout must be one of {sorted(ROOMS)}")
    if not 0 <= bearing < 360:
        raise ValueError("bearing must be from 0 to 359 degrees")
    table = ROOMS[layout]
    results, score, best = [], 0, 0
    used_cells: dict[str, list[str]] = {}
    for room in rooms:
        kind, cell = room.get("room"), room.get("cell")
        if kind not in table:
            raise ValueError(f"room {kind!r} is not known for a {layout} layout; use one of {sorted(table)}")
        d = direction_of(cell, bearing)
        used_cells.setdefault(d, []).append(kind)
        preferred, acceptable = table[kind]
        points = 2 if d in preferred else 1 if d in acceptable else 0
        score, best = score + points, best + 2
        remedies = []
        if points < 2:
            remedies.append(f"Preferred zone: {', '.join(DIRECTION_INFO[x]['name'] for x in preferred)}. If moving is not "
                            "possible, use the room lightly for this purpose and keep the preferred zone free for it later.")
        if d == "C" and kind != "open_area" and kind != "open_courtyard":
            remedies.append("The Brahmasthan is traditionally kept open: keep the centre clutter-free and well lit.")
        if d in ("NE", "N") and kind in HEAVY:
            remedies.append("Heavy storage in the north-east is discouraged: move heavy items to south or west walls.")
        if d == "NE" and kind in WET | {"kitchen"}:
            remedies.append("Keep this room especially clean and dry; no structural change is needed to follow that.")
        results.append({"room": kind, "cell": cell, "direction": d, "zone": DIRECTION_INFO[d],
                        "points": points, "verdict": ["discouraged", "acceptable", "preferred"][points],
                        "preferred": preferred, "acceptable": acceptable, "no_demolition_remedies": remedies,
                        "practical": PRACTICAL.get(kind)})
    site_results = site_checks(site or {})
    for x in site_results:
        score, best = score + x["points"], best + 2
    if not results and not site_results:
        raise ValueError("Give at least one room or one answer about the plot")
    elements = {t: {"zones": z, "rooms": [r["room"] for r in results if r["direction"] in z]} for t, z in PANCHA_TATTVA.items()}
    return {
        "category": "TRADITIONAL CONVENTION", "layout": layout, "bearing": bearing,
        "rooms": results, "site": site_results, "score": score, "max_score": best,
        "percent": round(100 * score / best) if best else None,
        "brahmasthan": {"rooms": used_cells.get("C", []),
                        "note": "The centre is traditionally left open or light." if used_cells.get("C") else
                                "The centre is open, as the tradition prefers."},
        "pancha_tattva": elements,
        "daylight_airflow": ["Openings on opposite walls give cross-ventilation; in most of India the prevailing breezes come "
                             "from the south-west in summer.",
                             "East and north windows bring daylight with less heat; shade west windows against afternoon sun.",
                             "These are building-science points and hold whatever the Vastu score."],
        "rule_pack": "Common modern Vastu placement conventions, simplified to eight directions and the centre",
        "boundary": "Vastu scores are a traditional convention, not a measure of health, wealth or safety. Nothing here "
                    "asks for demolition; prefer rearranging use, light and airflow.",
    }


def catalogue() -> dict:
    return {"layouts": {k: sorted(v) for k, v in ROOMS.items()}, "directions": DIRECTION_INFO,
            "site_questions": {k: v[2] for k, v in SITE.items()},
            "room_labels": __import__("services.i18n_tabs", fromlist=["room_labels"]).room_labels(sorted({r for t in ROOMS.values() for r in t})),
            "pancha_tattva": PANCHA_TATTVA}
