"""Chart drawings must show exactly the placements they were given, in every layout, for every
Lagna, including several Grahas in one house. Positions are checked against the published
layout conventions written out below, not against the renderer's own tables."""
import random
import re
import xml.etree.ElementTree as ET

import pytest

from services import chart_svg as C

NS = {"s": "http://www.w3.org/2000/svg"}


def houses_for(lagna: int, placements: dict[str, int]) -> list[dict]:
    """placements: graha -> sign (1-12)."""
    out = []
    for h in range(12):
        sign = (lagna - 1 + h) % 12 + 1
        out.append({"house": h + 1, "rashi_index": sign, "grahas": [g for g in C.GRAHAS if placements.get(g) == sign]})
    return out


def cells(svg: str) -> dict[int, dict]:
    """sign -> {house, label, names, x, y} read back from the drawing."""
    root = ET.fromstring(svg)
    out = {}
    for g in root.findall("s:g", NS):
        texts = g.findall("s:text", NS)
        names = " ".join(t.text or "" for t in texts[1:]).split()
        out[int(g.get("data-sign"))] = {"house": int(g.get("data-house")), "label": texts[0].text, "names": names,
                                        "x": float(texts[0].get("x")), "y": float(texts[0].get("y"))}
    return out


def random_cases():
    rng = random.Random(20261208)
    cases = []
    for lagna in range(1, 13):
        cases.append((lagna, {g: rng.randint(1, 12) for g in C.GRAHAS}))
        cases.append((lagna, {g: lagna for g in C.GRAHAS}))                      # all nine in the Lagna
        cases.append((lagna, {g: (lagna + 5) % 12 + 1 for g in C.GRAHAS}))       # all nine in the 7th
        cases.append((lagna, {}))                                                # empty chart
    return cases


@pytest.mark.parametrize("style", C.STYLES)
def test_every_drawing_shows_exactly_the_given_placements(style):
    for lagna, placements in random_cases():
        houses = houses_for(lagna, placements)
        svg = C.render(houses, "D1", style)
        drawn = cells(svg)
        assert sorted(drawn) == list(range(1, 13)), (style, lagna)
        for h in houses:
            cell = drawn[h["rashi_index"]]
            expected = ([C.LAGNA] if h["house"] == 1 else []) + [C.ABBR[g] for g in h["grahas"]]
            assert cell["names"] == expected, (style, lagna, h)
            assert cell["house"] == h["house"]
        assert sum(C.LAGNA in c["names"] for c in drawn.values()) == 1
        root = ET.fromstring(svg)                                                  # well-formed, inside the box
        for t in root.iter("{http://www.w3.org/2000/svg}text"):
            assert 0 <= float(t.get("x")) <= 400 and 0 <= float(t.get("y")) <= 400, (style, lagna)
        assert f"Lagna in {C.SIGN_NAMES[lagna - 1]}" in root.get("aria-label")


def test_north_layout_houses_are_fixed_and_numbers_are_signs():
    # House 1 top centre, then anticlockwise: 2 top-left, 4 left centre, 7 bottom centre, 10 right centre.
    for lagna in range(1, 13):
        drawn = cells(C.north(houses_for(lagna, {}), "D1"))
        by_house = {c["house"]: (sign, c) for sign, c in drawn.items()}
        assert by_house[1][1]["x"] == 200 and by_house[1][1]["y"] < 150
        assert by_house[4][1]["x"] < 150 and 150 < by_house[4][1]["y"] < 250
        assert by_house[7][1]["x"] == 200 and by_house[7][1]["y"] > 250
        assert by_house[10][1]["x"] > 250 and 150 < by_house[10][1]["y"] < 250
        assert by_house[2][1]["x"] < 200 and by_house[2][1]["y"] < 100 and by_house[12][1]["x"] > 200
        for house, (sign, c) in by_house.items():
            assert c["label"] == str(sign) == str((lagna - 1 + house - 1) % 12 + 1)
    assert len({(c["x"], c["y"]) for c in cells(C.north(houses_for(1, {}), "D1")).values()}) == 12


def test_south_layout_signs_are_fixed_clockwise_from_meena_top_left():
    # Top row left to right: Meena, Mesha, Vrishabha, Mithuna. Right column down: Karka, Simha.
    # Bottom row right to left: Kanya, Tula, Vrishchika, Dhanu. Left column up: Makara, Kumbha.
    grid = {12: (0, 0), 1: (1, 0), 2: (2, 0), 3: (3, 0), 4: (3, 1), 5: (3, 2), 6: (3, 3), 7: (2, 3), 8: (1, 3),
            9: (0, 3), 10: (0, 2), 11: (0, 1)}
    reference = None
    for lagna in range(1, 13):
        drawn = cells(C.south(houses_for(lagna, {"Surya": 5}), "D1"))
        where = {sign: (int(c["x"] // 100), int(c["y"] // 100)) for sign, c in drawn.items()}
        assert where == grid
        assert drawn[5]["names"][-1] == "Su"                                      # Simha never moves
        assert all(c["label"] == C.SIGN_ABBR[sign - 1] for sign, c in drawn.items())
        positions = {sign: (c["x"], c["y"]) for sign, c in drawn.items()}
        reference = reference or positions
        assert positions == reference                                             # layout independent of the Lagna
    assert not any(v in ((1, 1), (2, 1), (1, 2), (2, 2)) for v in grid.values())   # centre block stays empty


def test_east_layout_signs_are_fixed_anticlockwise_from_mesha_top_centre():
    third = 400 / 3
    drawn = cells(C.east(houses_for(1, {}), "D1"))
    box = {sign: (int(c["x"] // third), int(c["y"] // third)) for sign, c in drawn.items()}
    # Full cells: Mesha top, Karka left, Tula bottom, Makara right. Corners hold two signs each.
    assert (box[1], box[4], box[7], box[10]) == ((1, 0), (0, 1), (1, 2), (2, 1))
    assert box[2] == box[3] == (0, 0) and box[5] == box[6] == (0, 2)
    assert box[8] == box[9] == (2, 2) and box[11] == box[12] == (2, 0)
    # Within a corner, each sign lies on the side of its neighbour: Vrishabha beside Mesha (top
    # edge), Mithuna beside Karka (left edge), and so on round the chart.
    assert drawn[2]["x"] > drawn[3]["x"] and drawn[2]["y"] < drawn[3]["y"]
    assert drawn[5]["y"] < drawn[6]["y"] and drawn[5]["x"] < drawn[6]["x"]
    assert drawn[8]["x"] < drawn[9]["x"] and drawn[8]["y"] > drawn[9]["y"]
    assert drawn[11]["y"] > drawn[12]["y"] and drawn[11]["x"] > drawn[12]["x"]
    for lagna in range(1, 13):
        again = cells(C.east(houses_for(lagna, {}), "D1"))
        assert {s: (c["x"], c["y"]) for s, c in again.items()} == {s: (c["x"], c["y"]) for s, c in drawn.items()}
    assert len({(c["x"], c["y"]) for c in drawn.values()}) == 12


def test_circular_layout_is_twelve_equal_sectors_anticlockwise_from_the_left():
    import math
    drawn = cells(C.circular(houses_for(4, {}), "D1"))
    angles = {}
    for sign, c in drawn.items():
        # the label sits one line (10 px) above the cell anchor; use the anchor's direction from the centre
        angles[sign] = math.degrees(math.atan2(200 - (c["y"] + 10), c["x"] - 200)) % 360
    for sign in range(1, 13):
        expected = (180 + (sign - 1) * 30 + 15) % 360
        assert abs((angles[sign] - expected + 180) % 360 - 180) < 3, sign
    assert 180 < angles[1] < 210 and 270 < angles[4] < 300 and 0 < angles[7] < 30   # left, bottom, right


def test_nine_grahas_in_one_cell_fit_inside_it():
    for style in C.STYLES:
        for lagna in (1, 6, 12):
            svg = C.render(houses_for(lagna, {g: lagna for g in C.GRAHAS}), "D1", style)
            cell = cells(svg)[lagna]
            assert len(cell["names"]) == 10
            root = ET.fromstring(svg)
            ys = [float(t.get("y")) for g in root.findall("s:g", NS) if g.get("data-sign") == str(lagna)
                  for t in g.findall("s:text", NS)]
            assert max(ys) - min(ys) <= 80, (style, lagna)                         # stays within one cell's height


def test_invalid_input_is_refused_and_titles_are_escaped():
    good = houses_for(3, {"Surya": 3})
    for bad in ([], good[:11], good + good[:1], [dict(h, rashi_index=1) for h in good],
                [dict(good[0], grahas=["Pluto"])] + good[1:], [dict(good[0], grahas=["Surya"])] + [dict(good[1], grahas=["Surya"])] + good[2:],
                [dict(good[0], grahas="Surya")] + good[1:], [dict(good[0], rashi_index=13)] + good[1:], "houses", [None] * 12):
        with pytest.raises(C.ChartError):
            C.render(bad, "x", "north")
    with pytest.raises(C.ChartError):
        C.render(good, "x", "west")
    svg = C.render(good, '<script>alert(1)</script>"', "south")
    assert "<script" not in svg and "&lt;script&gt;" in svg
    ET.fromstring(svg)
    assert not re.search(r"on\w+=", svg)


def test_chart_render_api(client):
    houses = houses_for(12, {"Guru": 1, "Shani": 1, "Chandra": 7})
    for style in C.STYLES:
        r = client.post("/api/v1/charts/render", json={"houses": houses, "style": style, "title": "D1"})
        assert r.status_code == 200 and r.json()["style"] == style
        drawn = cells(r.json()["svg"])
        assert drawn[1]["names"] == ["Gu", "Sa"] and drawn[12]["names"] == ["Lg"] and drawn[7]["names"] == ["Ch"]
    assert client.post("/api/v1/charts/render", json={"houses": houses, "style": "west"}).status_code == 422
    r = client.post("/api/v1/charts/render", json={"houses": houses[:5], "style": "north"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_chart"
    assert set(client.get("/api/v1/charts/styles").json()["styles"]) == set(C.STYLES)


def test_report_html_uses_the_chosen_chart_style(client):
    birth = {"birth_date": "2000-01-01", "birth_time": "12:00:00", "timezone": "Asia/Kolkata",
             "latitude": 28.6139, "longitude": 77.2090}
    rid = client.post("/api/v1/reports", json={"birth": birth, "depth": "concise", "transit_date": "2024-01-01"}).json()["id"]
    default = client.get(f"/api/v1/reports/{rid}/html").text
    south = client.get(f"/api/v1/reports/{rid}/html", params={"chart": "south"}).text
    assert "chart-north" in default and "chart-south" in south and "chart-north" not in south
    svg = re.search(r"<svg.*?</svg>", south, flags=re.S).group(0)
    drawn = cells(svg)
    assert drawn[12]["names"][0] == "Lg" and drawn[1]["names"] == ["Gu", "Sa"]     # Meena Lagna; Guru, Shani in Mesha
    assert client.get(f"/api/v1/reports/{rid}/html", params={"chart": "west"}).status_code == 422
