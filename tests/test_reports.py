"""Phase 12: report contract, honesty about unavailable sections, immutability, HTML safety."""
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from core import db
from core.errors import ApiError
from services import reporting

BIRTH = {"birth_date": "2000-01-01", "birth_time": "12:00:00", "timezone": "Asia/Kolkata",
         "latitude": 28.6139, "longitude": 77.2090}
FUTURE = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()


def persona(client, **extra) -> str:
    r = client.post("/api/v1/personas", json={"alias": "Fictional", "consent_store_profile": True, **extra})
    return r.json()["id"]


def report(client, **body):
    r = client.post("/api/v1/reports", json={"transit_date": "2024-01-01", **body})
    assert r.status_code == 201, r.text
    return r.json()


def by_key(rep) -> dict:
    return {s["key"]: s for s in rep["sections"]}


def test_all_thirty_sections_are_accounted_for_at_every_depth(client):
    pid = persona(client, birth=BIRTH)
    for depth in reporting.DEPTHS:
        rep = report(client, persona_id=pid, depth=depth)
        assert [s["no"] for s in rep["sections"]] == list(range(1, 31))
        for s in rep["sections"]:
            assert s["status"] in ("included", "unavailable", "omitted")
            assert set(s["title"]) == {"en", "hinglish", "hi"}
            assert ("content" in s) == (s["status"] == "included")
            assert ("reason" in s and s["reason"]) if s["status"] != "included" else True
    concise = by_key(report(client, persona_id=pid, depth="concise"))
    assert [k for k, s in concise.items() if s["status"] == "included"] == \
        ["summary", "inputs", "d1", "timing", "forecasts", "missing", "manifest"]
    assert concise["vargas"]["status"] == "omitted" and "concise" in concise["vargas"]["reason"]
    research = by_key(report(client, persona_id=pid, depth="research"))
    assert not [k for k, s in research.items() if s["status"] == "omitted"]


def test_sections_without_a_module_are_named_never_filled(client):
    rep = by_key(report(client, persona_id=persona(client, birth=BIRTH), depth="research"))
    for key in ("graha_bhava", "palm", "samudrika", "vastu", "numerology", "career", "finance", "relationships",
                "education", "lifestyle", "futures", "council", "actions"):
        assert rep[key]["status"] == "unavailable" and "content" not in rep[key], key
    assert "No AI provider" in rep["council"]["reason"] and "no basis" in rep["actions"]["reason"]
    assert rep["rules"]["status"] == "unavailable" and "no reviewed rule" in rep["rules"]["reason"]
    assert rep["evaluation"]["status"] == "unavailable" and rep["knowledge"]["status"] == "unavailable"
    s = rep["summary"]["content"]
    assert "no reading, interpretation, advice or prediction" in s["what_this_is"]
    assert set(s["unavailable"]) >= {6, 10, 11, 12, 13, 16, 24, 26} and 4 in s["included"]
    assert rep["manifest"]["content"]["ai_models_used"] == "none"
    assert rep["updates"]["content"]["changes_made"] == []


def test_calculated_sections_match_the_chart_and_carry_categories(client):
    rep = by_key(report(client, persona_id=persona(client, birth=BIRTH), depth="standard"))
    chart = client.post("/api/v1/charts/calculate", json=BIRTH).json()
    d1 = rep["d1"]
    assert d1["category"] == "CALCULATED FACT" and d1["content"]["lagna"]["rashi"] == chart["lagna"]["rashi"]
    assert [(g["name"], g["rashi"], g["house"]) for g in d1["content"]["grahas"]] == \
        [(g["name"], g["rashi"], g["house"]) for g in chart["grahas"]]
    matrix = rep["vargas"]["content"]["matrix"]
    assert list(matrix) == list(chart["vargas"]) and matrix["D9"]["placements"]["Chandra"] == "Meena"
    assert "not compared with other software" in rep["vargas"]["content"]["verification"]
    timing = rep["timing"]["content"]
    now = timing["dasha"]["at_report_moment"]
    assert now["within_cycle"] and now["mahadasha"]["start"] <= "2024-01-01 12:00 UTC" < now["mahadasha"]["end"]
    assert now["antardasha"]["start"] >= now["mahadasha"]["start"] and now["pratyantardasha"]["end"] <= now["antardasha"]["end"]
    assert timing["transits"]["saturn_now"]["saturn_house_from_moon"] == 5
    assert "not a statement about lifespan" in timing["note"]
    assert rep["persona"]["category"] == "SELF-REPORTED FACT" and rep["forecasts"]["category"] == "EXPERIMENTAL HYPOTHESIS"
    boundary = " ".join(rep["evidence"]["content"]["scientific_boundary"])
    assert "not evidence" in boundary and "no prediction" in boundary


def test_report_from_birth_only_and_from_persona_without_birth(client):
    rep = by_key(report(client, birth=BIRTH))
    assert rep["d1"]["status"] == "included"
    for key in ("persona", "past", "present", "forecasts"):
        assert rep[key]["status"] == "unavailable" and "no persona" in rep[key]["reason"]
    bare = by_key(report(client, persona_id=persona(client)))
    for key in ("inputs", "d1", "vargas", "nakshatra", "timing", "rules"):
        assert bare[key]["status"] == "unavailable" and "No birth date" in bare[key]["reason"], key
    assert bare["persona"]["status"] == "included" and bare["missing"]["status"] == "included"
    assert bare["summary"]["content"]["known"]["chart_calculated"] is False

    def code(**body):
        r = client.post("/api/v1/reports", json=body)
        return r.status_code
    assert code() == 422 and code(persona_id="x", birth=BIRTH) == 422
    assert code(birth=BIRTH, depth="deluxe") == 422 and code(birth=BIRTH, language="fr") == 422
    assert code(persona_id="nope") == 404 and code(birth=BIRTH, regenerated_from="nope") == 404


def test_twin_rules_and_forecasts_flow_into_the_report(client):
    pid = persona(client, birth={**BIRTH, "birth_time_uncertainty_minutes": 180})
    client.post(f"/api/v1/personas/{pid}/events", json={"title": "Fictional degree", "domain": "education",
                                                        "date_start": "2022-06-30"})
    client.post(f"/api/v1/personas/{pid}/goals", json={"title": "Fictional exam", "domain": "education"})
    client.post(f"/api/v1/personas/{pid}/facts", json={"key": "city", "value": "Jaipur"})
    fid = client.post("/api/v1/forecasts", json={"persona_id": pid, "question": "Fictional Q?", "criteria": "C",
                                                 "deadline": FUTURE, "probability": 0.7, "basis": "b"}).json()["id"]
    client.post(f"/api/v1/forecasts/{fid}/outcome", json={"occurred": True, "evidence": "fictional"})
    sid = client.post("/api/v1/sources", files={"file": ("s.txt", b"Invented rule text.")}, data={"title": "Invented text"}).json()["id"]
    for key, cond in (("needs-lagna", {"pred": "lagna_in_sign", "signs": ["Meena"]}),
                      ("sun-sign", {"pred": "graha_in_sign", "graha": "Surya", "signs": ["Dhanu"]})):
        client.post("/api/v1/rules", json={"rule_key": key, "title": key, "school": "invented", "kind": "general",
                                           "condition": cond, "interpretation": "Invented reading.", "source_id": sid,
                                           "locator": "v. 1"})
        client.post(f"/api/v1/rules/{key}/versions/1/review", json={"decision": "reviewed"})
    rep = by_key(report(client, persona_id=pid, depth="research"))
    assert [e["title"] for e in rep["past"]["content"]["events"]] == ["Fictional degree"]
    assert rep["past"]["content"]["events"][0]["age"] == 22
    assert rep["present"]["content"]["facts_holding_now"] == [{"key": "city", "value": "Jaipur", "category": "SELF-REPORTED FACT"}]
    assert rep["present"]["content"]["goals"][0]["category"].startswith("GOAL")
    assert rep["forecasts"]["content"]["forecasts"][0]["status"] == "occurred"
    outcomes = {r["rule_key"]: r for r in rep["rules"]["content"]["results"]}
    assert outcomes["sun-sign"]["outcome"] == "present" and outcomes["sun-sign"]["interpretation"] == "Invented reading."
    assert outcomes["needs-lagna"]["outcome"] == "indeterminate" and outcomes["needs-lagna"]["interpretation"] is None
    assert "condition_trace" in outcomes["sun-sign"]                                   # traces at research depth
    assert rep["evidence"]["content"]["indeterminate_rules"] == ["needs-lagna"]
    assert rep["knowledge"]["content"]["passages_cited_by_rules_in_this_report"] == [{"source": "Invented text", "locator": "v. 1"}]
    assert rep["evaluation"]["content"]["brier_latest_revision"] == pytest.approx(0.09)
    assert "±180 minutes" in rep["summary"]["content"]["main_uncertainty"]
    standard = by_key(report(client, persona_id=pid, depth="standard"))
    assert "condition_trace" not in standard["rules"]["content"]["results"][0]


def test_generating_a_report_changes_nothing_else(client, settings):
    pid = persona(client, birth=BIRTH)
    conn = db.connect(settings.db_path)
    tables = ("personas", "persona_versions", "life_events", "goals", "persona_facts", "forecasts", "chart_runs",
              "sources", "claims", "rules")
    before = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
    report(client, persona_id=pid, depth="research")
    assert {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables} == before
    conn.close()


def test_reports_are_immutable_hashed_and_regeneration_links_back(client, settings):
    pid = persona(client, birth=BIRTH)
    first = report(client, persona_id=pid)
    assert first["integrity_ok"] is True and re.fullmatch(r"[0-9a-f]{64}", first["content_sha256"])
    again = client.get(f"/api/v1/reports/{first['id']}").json()
    assert again["sections"] == first["sections"] and again["content_sha256"] == first["content_sha256"]
    client.post(f"/api/v1/personas/{pid}/events", json={"title": "Added later", "domain": "career", "date_start": "2023-01-01"})
    second = report(client, persona_id=pid, regenerated_from=first["id"])
    assert second["regenerated_from"] == first["id"] and second["content_sha256"] != first["content_sha256"]
    assert by_key(client.get(f"/api/v1/reports/{first['id']}").json())["past"]["content"]["events"] == []   # old one unchanged
    assert [r["id"] for r in client.get("/api/v1/reports").json()] == [second["id"], first["id"]]
    conn = db.connect(settings.db_path)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE reports SET content='{}' WHERE id=?", (first["id"],))
    # Tampering outside the application is detected by the hash check.
    conn.execute("DROP TRIGGER reports_immutable")
    conn.execute("UPDATE reports SET content=replace(content, 'Dhanu', 'Mesha') WHERE id=?", (first["id"],))
    conn.commit()
    conn.close()
    assert client.get(f"/api/v1/reports/{first['id']}").json()["integrity_ok"] is False


def test_html_is_self_contained_escaped_and_scriptless(client):
    evil = '<script>alert(1)</script><img src=x onerror=alert(2)>'
    pid = persona(client, alias=evil, birth=BIRTH, context={"note": evil})
    client.post(f"/api/v1/personas/{pid}/events", json={"title": evil, "domain": "career", "date_start": "2020-01-01"})
    rep = report(client, persona_id=pid, depth="research")
    r = client.get(f"/api/v1/reports/{rep['id']}/html")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "default-src 'none'" in r.headers["content-security-policy"]
    page = r.text
    # The hostile text appears only in escaped form; no script, image or event-handler markup exists.
    assert not re.search(r"<\s*(script|img|iframe|object|embed|link)", page, flags=re.I)
    assert not re.search(r"<[^>]*\son\w+\s*=", page)
    assert page.count("&lt;script&gt;alert(1)&lt;/script&gt;") >= 3      # title, heading, persona section, event
    assert not re.search(r'(src|href)\s*=\s*["\']?https?:', page)                    # nothing loaded from outside
    assert page.count("<svg") >= 3 and page.count("<section") == 30
    assert "Uplabdh nahi" in page and "koi reading, salah ya bhavishyavani nahi" in page
    assert rep["content_sha256"] in page


def test_html_chart_matches_the_calculated_houses(client):
    rep = report(client, birth=BIRTH, depth="concise")
    houses = by_key(rep)["d1"]["content"]["houses"]
    svg = reporting.north_chart_svg(houses, "D1")
    signs = re.findall(r'class="sign">(\d+)<', svg)
    assert [int(x) for x in signs] == [h["rashi_index"] for h in houses] and signs[0] == "12"   # Meena lagna
    assert svg.count("<text") >= 12 and ">Lg" in svg
    cells = dict(zip([h["house"] for h in houses], re.findall(r'class="sign">\d+</text>((?:<text x="\d+" y="\d+">[^<]*</text>)*)', svg)))
    assert "Gu" in cells[2] and "Sa" in cells[2] and "Su" in cells[10] and "Bu" in cells[10] and "Ch" in cells[8]


def test_languages_change_headings_only(client):
    pid = persona(client, birth=BIRTH)
    pages = {}
    for lang in reporting.LANGUAGES:
        rep = report(client, persona_id=pid, language=lang, depth="concise")
        pages[lang] = client.get(f"/api/v1/reports/{rep['id']}/html").text
    assert "जन्म कुंडली (D1)" in pages["hi"] and "Janam Kundali (D1) aur graha sthiti" in pages["hinglish"]
    assert "Janam Kundali (D1) and planetary positions" in pages["en"] and "उपलब्ध नहीं" not in pages["en"]
    assert 'lang="hi"' in pages["hi"] and 'lang="en"' in pages["en"]


def test_persona_delete_removes_its_reports_and_owner_isolation(client, settings):
    pid = persona(client, birth=BIRTH)
    rid = report(client, persona_id=pid)["id"]
    loose = report(client, birth=BIRTH)["id"]
    conn = db.connect(settings.db_path)
    conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES('other','x','owner','active',?)", (db.now(),))
    assert reporting.list_reports(conn, "other") == []
    for call in (lambda: reporting.get(conn, "other", rid), lambda: reporting.delete(conn, "other", rid),
                 lambda: reporting.generate(conn, "other", persona_id=pid)):
        with pytest.raises(ApiError) as e:
            call()
        assert e.value.status == 404
    conn.close()
    assert client.delete(f"/api/v1/personas/{pid}").json()["deleted_rows"]["reports"] == 1
    assert client.get(f"/api/v1/reports/{rid}").status_code == 404
    assert client.get(f"/api/v1/reports/{rid}/html").status_code == 404
    assert [r["id"] for r in client.get("/api/v1/reports").json()] == [loose]
    assert client.delete(f"/api/v1/reports/{loose}").status_code == 200 and client.get("/api/v1/reports").json() == []


# ---- CSV export -------------------------------------------------------------------------------

def test_csv_export_lists_every_section_and_the_calculated_values(client):
    import csv
    import io
    rep = report(client, birth=BIRTH)
    r = client.get(f"/api/v1/reports/{rep['id']}/csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"] and r.headers["cache-control"] == "no-store"
    text = r.content.decode("utf-8")
    assert text.startswith("﻿")
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    assert rows[0] == reporting.CSV_COLUMNS and all(len(x) == 8 for x in rows)
    body = rows[1:]
    assert {int(x[0]) for x in body} == {s["no"] for s in rep["sections"]}        # all thirty, built or not
    by_status = {x[1]: x[3] for x in body}
    assert by_status == {s["key"]: s["status"] for s in rep["sections"]}
    # one graha row can be reassembled from the long format and matches the chart
    cells = {}
    for no, key, _, _, table, row, col, value in body:
        cells.setdefault((key, table, row), {})[col] = value
    surya = [c for c in cells.values() if c.get("name") == "Surya" and "rashi" in c]
    assert surya and all(c["rashi"] == "Dhanu" for c in surya)
    assert client.get("/api/v1/reports/does-not-exist/csv").status_code == 404


def test_csv_cells_cannot_become_spreadsheet_formulas():
    fake = {"sections": [{"no": 1, "key": "k", "title": {"en": "=T()"}, "status": "built",
                          "items": [{"note": "=HYPERLINK(\"http://x\")", "delta": -0.88, "flag": True, "none": None,
                                     "plus": "+1", "at": "@cmd", "dash": "-x"}],
                          "nested": {"a": {"b": [1, "two"]}}, "plain": "ok"},
                         {"no": 2, "key": "empty", "title": {"en": "Empty"}, "status": "unavailable"}]}
    import csv
    import io
    rows = list(csv.reader(io.StringIO(reporting.export_csv(fake).lstrip("﻿"))))[1:]
    values = {(r[4], r[5], r[6]): r[7] for r in rows}
    assert rows[0][2] == "'=T()"
    assert values[("items", "1", "note")].startswith("'=HYPERLINK")
    assert values[("items", "1", "plus")] == "'+1" and values[("items", "1", "at")] == "'@cmd"
    assert values[("items", "1", "dash")] == "'-x"
    assert values[("items", "1", "delta")] == "-0.88"                             # a number stays a number
    assert values[("items", "1", "flag")] == "true" and values[("items", "1", "none")] == ""
    assert values[("nested.a.b", "1", "value")] == "1" and values[("nested.a.b", "2", "value")] == "two"
    assert values[("plain", "", "value")] == "ok"
    assert [r for r in rows if r[1] == "empty"] == [["2", "empty", "Empty", "unavailable", "", "", "", ""]]
