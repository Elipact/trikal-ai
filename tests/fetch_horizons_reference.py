"""Fetch apparent geocentric ecliptic longitudes from NASA JPL Horizons.

Writes tests/fixtures/horizons_reference.json, used as an independent
reference for the astronomy engine. Only generic dates are sent; no personal
data. Run:  .venv/Scripts/python tests/fetch_horizons_reference.py
"""
from __future__ import annotations

import json
import pathlib
import urllib.parse
import urllib.request

API = "https://ssd.jpl.nasa.gov/api/horizons.api"
BODIES = {"Sun": "10", "Moon": "301", "Mercury": "199", "Venus": "299",
          "Mars": "499", "Jupiter": "599", "Saturn": "699"}
# Julian Days (UT), ascending: 1955-03-10 02:15, 1990-05-15 06:30,
# 2000-01-01 12:00, 2024-10-02 18:45
JDS = [2435176.59375, 2448026.7708333335, 2451545.0, 2460586.28125]


def fetch(command: str) -> list[tuple[float, float]]:
    params = {
        "format": "text", "COMMAND": f"'{command}'", "OBJ_DATA": "NO",
        "MAKE_EPHEM": "YES", "EPHEM_TYPE": "OBSERVER", "CENTER": "'500@399'",
        "TLIST": "'" + " ".join(repr(j) for j in JDS) + "'",
        "QUANTITIES": "'31'", "CSV_FORMAT": "YES", "ANG_FORMAT": "DEG",
    }
    url = API + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=60) as resp:
        text = resp.read().decode()
    if "$$SOE" not in text:
        raise RuntimeError(f"Unexpected Horizons response:\n{text[:1500]}")
    rows = []
    for line in text.split("$$SOE")[1].split("$$EOE")[0].strip().splitlines():
        nums = []
        for field in line.split(","):
            try:
                nums.append(float(field.strip()))
            except ValueError:
                pass
        rows.append((nums[-2], nums[-1]))  # ObsEcLon, ObsEcLat
    if len(rows) != len(JDS):
        raise RuntimeError(f"Expected {len(JDS)} rows, got {len(rows)}")
    return rows


def main() -> None:
    records = []
    for name, cmd in BODIES.items():
        for jd, (lon, lat) in zip(JDS, fetch(cmd)):
            records.append({"body": name, "jd_ut": jd, "ecl_lon": lon, "ecl_lat": lat})
            print(name, jd, lon, lat)
    out = pathlib.Path(__file__).parent / "fixtures" / "horizons_reference.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({
        "source": "NASA JPL Horizons API, observer table, geocentric (500@399), "
                  "quantity 31 (apparent ecliptic lon/lat of date)",
        "records": records,
    }, indent=1))
    print("wrote", out)


if __name__ == "__main__":
    main()
