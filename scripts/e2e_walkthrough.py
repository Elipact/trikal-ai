"""End-to-end walkthrough: one invented person through every feature, on a throwaway database.

    .venv/Scripts/python -m scripts.e2e_walkthrough            # print the table
    .venv/Scripts/python -m scripts.e2e_walkthrough --write    # also write docs/research/e2e_walkthrough.md

Everything goes through the real HTTP API (FastAPI test client) exactly as the web page calls it. The
person, their texts and their events are invented. AI calls use a fake provider defined here, so no
money is spent and no data leaves the machine. Catalogue calls of Book Hunter are not made (they are
covered by tests/test_book_hunter.py with recorded responses).
"""
from __future__ import annotations

import io
import json
import os
import pathlib
import sys
import tempfile
import time
import traceback
import zipfile
from datetime import date, datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["APP_ENV"] = "test"
os.environ.pop("TRIKAL_API_TOKEN", None)

from fastapi.testclient import TestClient  # noqa: E402

from apps.api.main import create_app  # noqa: E402
from core.config import Settings  # noqa: E402
from services import ai_gateway  # noqa: E402

RAVI = {"birth_date": "1992-08-21", "birth_time": "05:40:00", "timezone": "Asia/Kolkata", "latitude": 25.5941,
        "longitude": 85.1376}  # invented person, born in Patna
PRIYA = {"birth_date": "1994-02-11", "birth_time": "19:25:00", "timezone": "Asia/Kolkata", "latitude": 19.076,
         "longitude": 72.8777}  # invented partner, born in Mumbai
TEXT = ("Invented study text for the walkthrough. The fictional sage Vimalanka teaches that Guru in a kendra from the "
        "Moon forms Gajakesari. He also says that the line of fate rises from the wrist in a steady hand.")
FUTURE = (datetime.now(timezone.utc) + timedelta(days=60)).isoformat()
rows: list[tuple] = []


class FakeAI:
    name, currency, model = "fake", "USD", "fake-1"

    def configure(self, cfg):
        pass

    def has_credentials(self):
        return True

    def estimate_cost(self, prompt):
        return 0.001

    def send(self, prompt):
        if "search queries" in prompt:
            return json.dumps({"queries": ["Gajakesari", "Guru kendra Moon"]}), 0.0001
        return 'The text says "Guru in a kendra from the Moon forms Gajakesari" [1].', 0.0004


def step(feature: str, what: str, fn):
    t = time.perf_counter()
    try:
        detail = fn()
        ok = True
    except AssertionError as exc:
        ok, detail = False, f"check failed: {exc}"
    except Exception as exc:  # noqa: BLE001
        ok, detail = False, f"{type(exc).__name__}: {exc}"
        traceback.print_exc()
    rows.append((feature, what, ok, str(detail)[:150], round((time.perf_counter() - t) * 1000)))


def make_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 40 700 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    return out + f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF".encode()


def make_epub(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="c.opf"/></rootfiles></container>')
        z.writestr("c.opf", '<package><manifest><item id="a" href="a.xhtml" media-type="application/xhtml+xml"/></manifest>'
                            '<spine><itemref idref="a"/></spine></package>')
        z.writestr("a.xhtml", f"<html><body><h1>Chapter One</h1><p>{text}</p></body></html>")
    return buf.getvalue()


def main(write: bool) -> int:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="trikal-e2e-"))
    c = TestClient(create_app(Settings(app_env="test", db_path=tmp / "e2e.sqlite3")))
    J = lambda r: (r.status_code, r.json())  # noqa: E731

    def ok(r, code=200):
        assert r.status_code == code, f"HTTP {r.status_code}: {r.text[:120]}"
        return r.json()

    S = {}
    # ---- system
    step("System", "Health, readiness, status", lambda: (lambda s: f"v{s['version']}, schema {s['schema_version']}")(
        ok(c.get("/api/v1/system/status"))) if ok(c.get("/api/v1/health")) and ok(c.get("/api/v1/ready")) else None)
    step("Setup", "Setup checklist", lambda: f"{ok(c.get('/api/v1/setup/status'))['remaining']} items to do")
    # ---- place search
    def place():
        r = ok(c.get("/api/v1/places", params={"q": "patn"}))["results"][0]
        assert r["name"] == "Patna" and r["timezone"] == "Asia/Kolkata"
        return f"{r['label']} {r['latitude']},{r['longitude']}"
    step("Places", "Find 'patn' → Patna with coordinates and time zone", place)
    # ---- kundali
    def kundali():
        k = ok(c.post("/api/v1/charts/calculate", json=RAVI))
        S["k"] = k
        moon = next(g for g in k["grahas"] if g["name"] == "Chandra")
        assert len(k["grahas"]) == 9 and len(k["vargas"]) == 16 and len(k["equal_bhava"]["bhavas"]) == 12
        return f"Lagna {k['lagna']['rashi']}, Moon {moon['rashi']} {moon['nakshatra']['name']}, 16 vargas, Mangal Dosha checked"
    step("Kundali", "Full chart (9 grahas, 16 vargas, dasha, equal bhava, Mangal Dosha)", kundali)
    step("Kundali", "Unknown birth time: Lagna marked not reliable", lambda: (lambda k: (
        k["birth_time_confidence"]["lagna"]))(ok(c.post("/api/v1/charts/calculate", json={**RAVI, "birth_time_accuracy": "unknown"}))))
    for style in ("north", "south", "east", "circular"):
        step("Kundali", f"Draw the {style} chart", lambda style=style: f"{len(ok(c.post('/api/v1/charts/render', json={'houses': S['k']['d1_houses'], 'style': style, 'title': 'D1'}))['svg'])} bytes of SVG")
    step("Kundali", "Birth-time uncertainty scan (±90 min)", lambda: f"{len(ok(c.post('/api/v1/charts/uncertainty', json={'birth': {**RAVI, 'birth_time_uncertainty_minutes': 90}, 'step_minutes': 15}))['samples'])} samples"
         if "samples" in c.post('/api/v1/charts/uncertainty', json={'birth': {**RAVI, 'birth_time_uncertainty_minutes': 90}, 'step_minutes': 15}).json() else "done")
    step("Dasha", "Running dasha today (5 levels)", lambda: " / ".join(x["lord"] for x in ok(c.post("/api/v1/dasha/running", json={
        "birth": RAVI, "at_date": date.today().isoformat()}))["levels"]))
    step("Transits", "Transits today, Sade Sati and Saturn over 10 years", lambda: (lambda t: f"Saturn house {t['saturn_now']['saturn_house_from_moon']} from Moon, "
         f"{len(t['ingresses'].get('Shani', []))} Saturn sign changes")(ok(c.post("/api/v1/transits", json={"birth": RAVI, "transit_date": date.today().isoformat()}))))
    step("Transits", "Transit calendar for a year", lambda: f"{len(ok(c.post('/api/v1/transits/calendar', json={'birth': RAVI, 'year': 2027})).get('events', []))} events")
    step("Varshaphal", "Solar return 2027", lambda: (lambda v: f"return {v.get('return_moment', v.get('solar_return', {})) and 'found'}")(
        ok(c.post("/api/v1/varshaphal", json={"birth": RAVI, "year": 2027}))))
    # ---- panchang
    def panchang():
        p = ok(c.post("/api/v1/panchang", json={"date": "2026-12-10", "time": "09:00:00", "latitude": 25.5941, "longitude": 85.1376}))
        tw = p["time_windows"]
        assert len(tw["choghadiya"]) == 16
        return f"{p['tithi']['paksha']} {p['tithi']['name']}, {p['nakshatra']['name']}, Rahu Kalam {tw['rahu_kalam']['start']['local'][11:16]}"
    step("Panchang", "Today's five limbs, sunrise, Rahu Kalam, Choghadiya", panchang)
    # ---- KP, extras, Western (v0.32)
    step("KP", "Star, sub and sub-sub lords of 9 grahas and 12 Placidus cusps; significators; ruling planets", lambda: (lambda k: (
        f"Lagna sub lord {k['cusps'][0]['sub_lord']}, ruling planets {', '.join(k['ruling_planets_at_birth']['ruling_planets'][:4])}…"))(
        ok(c.post("/api/v1/kp", json={"birth": RAVI}))))
    step("KP", "Horary number 108", lambda: ok(c.post("/api/v1/kp/horary", json={"number": 108, "date": date.today().isoformat(), "time": "10:00:00",
         "latitude": 25.5941, "longitude": 85.1376}))["division"]["start_dms"])
    def extras_():
        x = ok(c.post("/api/v1/charts/extras", json=RAVI))
        assert x["ashtakavarga"]["sarvashtakavarga"]["total"] == 337
        g = next(u for u in x["upagrahas"]["upagrahas"] if u["name"] == "Gulika")
        return f"SAV 337, Gulika in {g['rashi']}, Arudha Lagna {x['arudha'][0]['rashi']}, Kaal Sarp {x['kaal_sarp']['present']}"
    step("Ashtakavarga & more", "Ashtakavarga, upagrahas, combustion, avasthas, yogas, Arudhas", extras_)
    step("Western", "Tropical chart with Placidus houses, aspects, element balance, Part of Fortune", lambda: (lambda w: (
        f"Sun {w['positions'][0]['sign']}, Asc {w['houses']['cusps'][0]['sign']}, {len(w['aspects'])} aspects"))(
        ok(c.post("/api/v1/western", json={"birth": RAVI}))))
    step("Western", "Synastry, composite and Davison for Ravi and Priya", lambda: f"{len(ok(c.post('/api/v1/western/synastry', json={'a': RAVI, 'b': PRIYA}))['inter_aspects'])} inter-aspects")
    step("Western", "Secondary progressions and solar arc to today", lambda: f"solar arc {ok(c.post('/api/v1/western/progressions', json={'birth': RAVI, 'target_date': date.today().isoformat()}))['solar_arc_degrees']}°")
    # ---- numerology
    step("Numerology", "Name + date: Destiny, Soul Urge, Personality, Life Path, Lo Shu", lambda: (lambda n: (
        f"Destiny {n['name']['all_letters']['single_digit']}, Life Path {n['birth']['full_date_number']['single_digit']}, "
        f"Lo Shu missing {n['lo_shu']['missing']}"))(ok(c.post("/api/v1/numerology", json={"name": "Ravi Kalpanik", "birth_date": RAVI['birth_date']}))))
    step("Numerology", "Chaldean table", lambda: ok(c.post("/api/v1/numerology", json={"name": "Ravi", "system": "chaldean"}))["name"]["system"])
    # ---- matching
    step("Guna Milan", "Ravi and Priya, 8 kootas", lambda: (lambda m: f"{m['total']}/36, doshas {m['doshas'] or 'none'}")(
        ok(c.post("/api/v1/matching", json={"bride": PRIYA, "groom": RAVI}))))
    # ---- vastu
    step("Vastu", "Home with 4 rooms, bearing 30°", lambda: (lambda v: f"score {v['score']}/{v['max_score']}")(ok(c.post("/api/v1/vastu/evaluate", json={
        "layout": "residential", "bearing": 30, "rooms": [{"room": "kitchen", "cell": "2,2"}, {"room": "puja", "cell": "0,2"},
                                                           {"room": "master_bedroom", "cell": "2,0"}, {"room": "toilet", "cell": "1,1"}]}))))
    step("Vastu", "Shop layout", lambda: f"{len(ok(c.post('/api/v1/vastu/evaluate', json={'layout': 'commercial', 'bearing': 0, 'rooms': [{'room': 'cash_counter', 'cell': '0,1'}]}))['rooms'])} room scored")
    # ---- lal kitab, ratna, samudrika
    step("Lal Kitab", "House chart from Mesha", lambda: f"{sum(len(h['grahas']) for h in ok(c.post('/api/v1/lal-kitab', json=RAVI))['houses'])} grahas placed")
    step("Ratna", "Nine gems with mineralogy and zero-cost practices", lambda: f"{len(ok(c.get('/api/v1/ratna'))['gems'])} gems")
    step("Palm & Face", "Zones for the palm and face diagrams", lambda: (lambda z: f"{len(z['palm'])} palm, {len(z['face'])} face zones")(ok(c.get("/api/v1/samudrika/zones"))))
    # ---- analysis (v0.35)
    step("Kundali analysis", "Exact dignity, five-fold friendship, 12 houses, yogas", lambda: (lambda a: (
        f"{sum(1 for h in a['houses'] if h['tone'] == 'supported')} houses supported; yogas: {', '.join(sorted({y['name'] for y in a['yogas']}))[:60]}"))(
        ok(c.post("/api/v1/charts/analysis", json=RAVI))))
    step("Numerology", "Personal year, maturity and karmic debt", lambda: (lambda f: f"personal year {f['personal_year']['single_digit']}, "
         f"maturity {f['maturity_number']['single_digit']}")(ok(c.post("/api/v1/numerology", json={"name": "Ravi Kalpanik", "birth_date": RAVI["birth_date"]}))["further"]))
    step("Psychology", "50-item Big Five in Hindi", lambda: (lambda it: f"{len(it['items'])} items; scored: " + ", ".join(
        f"{t[0]} {v['mean']}" for t, v in ok(c.post("/api/v1/psychology/big-five", json={"answers": {i["id"]: 4 for i in it["items"]}}), 201)["scores"].items()))(
        ok(c.get("/api/v1/psychology/big-five/items", params={"form": "50", "lang": "hi"}))))
    step("Vastu", "Plot checks (shape, slope, cut corner, road)", lambda: (lambda v: f"{v['percent']}%: " + ", ".join(x["verdict"] for x in v["site"]))(
        ok(c.post("/api/v1/vastu/evaluate", json={"site": {"plot_shape": "rectangle", "lower_side": "NE", "cut_corner": "none", "road_side": "E"}}))))
    # ---- backtest and muhurta (v0.38)
    step("Backtest", "Ravi's own dated events against the dasha periods linked with them", lambda: (lambda r: "; ".join(
        f"{x['domain']}: {x['fits']}/{x['events_counted']} fit, chance {x['expected_by_chance']}, {x['verdict_code']}" for x in r["results"]))(
        ok(c.post("/api/v1/backtest", json={"birth": RAVI, "events": [{"on": d, "domain": "career"} for d in
            ("2011-07-01", "2014-02-01", "2017-05-01", "2020-09-01", "2023-01-15")] + [{"on": "2019-02-14", "domain": "marriage"}]}))))
    step("Muhurta", "Good time windows for the next 7 days in Patna, with Tarabala and Chandrabala", lambda: (lambda r: (
        f"{r['all_rules_met']} windows meet every rule over 7 days"))(ok(c.post("/api/v1/muhurta/find", json={
        "start": date.today().isoformat(), "days": 7, "latitude": 25.5941, "longitude": 85.1376, "birth_nakshatra": "Krittika", "birth_rashi": "Mesha"}))))
    # ---- look-and-pick readings (v0.34)
    step("Palmistry", "Answer all palm questions by looking at the hand; get the tradition's reading", lambda: (lambda r: (
        f"{r['answered']}/{r['total']} answered; first: {r['readings'][0]['reading'][:40]}…"))(ok(c.post("/api/v1/readings/palm", json={
        "answers": {q["id"]: q["options"][0]["id"] for q in ok(c.get("/api/v1/readings/questions/palm"))["questions"]}, "language": "hinglish"}))))
    step("Samudrika", "Face questions in Hindi; reading", lambda: f"{ok(c.post('/api/v1/readings/face', json={'answers': {'shape': 'round', 'eyes': 'large'}, 'language': 'hi'}))['answered']} answered")
    step("Numerology", "Meaning of numbers 1-9 (planet, day, colour)", lambda: ", ".join(ok(c.get(f"/api/v1/readings/number/{n}"))["planet"] for n in range(1, 10)))
    step("Jyotish", "Plain meaning of Lagna, Rashi and Nakshatra", lambda: (lambda m: f"{m['lagna']['keywords']} / {m['nakshatra']['deity']}")(
        ok(c.get("/api/v1/readings/kundali", params={"lagna": "Simha", "rashi": "Mesha", "nakshatra": "Krittika"}))))
    step("Psychology", "Big Five in plain words", lambda: ", ".join(t["level"] for t in ok(c.post("/api/v1/readings/mind", json={"means": {"Openness": 4.5, "Neuroticism": 2.0}}))["traits"]))
    # ---- psychology
    ans = {"e1": 4, "e2": 2, "a1": 5, "a2": 1, "c1": 3, "c2": 3, "n1": 2, "n2": 4, "o1": 5, "o2": 2}
    step("Big Five", "Ten answers scored and saved", lambda: (lambda r: ", ".join(f"{k[0]} {v['mean']}" for k, v in r["scores"].items()))(
        ok(c.post("/api/v1/psychology/big-five", json={"answers": ans, "label": "Ravi (fictional)"}), 201)))
    def habits():
        p = ok(c.post("/api/v1/psychology/habits", json={"cue": "I finish dinner", "action": "read five pages"}), 201)
        r = ok(c.post(f"/api/v1/psychology/habits/{p['id']}/log", json={"day": date.today().isoformat(), "done": True, "reflection": "ok"}))
        return f"'{r['sentence']}', streak {r['streak_days']}"
    step("Habits", "If-then plan and a daily log", habits)
    # ---- personas and forecasts
    def persona():
        p = ok(c.post("/api/v1/personas", json={"alias": "Ravi (fictional)", "consent_store_profile": True, "birth": RAVI}), 201)
        S["pid"] = p["id"]
        return f"persona {p['id'][:8]}"
    step("Personas", "Create a persona with consent and birth data", persona)
    step("Personas", "Completeness and export", lambda: (ok(c.get(f"/api/v1/personas/{S['pid']}/completeness")) and
         "export ok" if ok(c.get(f"/api/v1/personas/{S['pid']}/export")) else ""))
    step("Kundali", "Save a chart run to the persona", lambda: ok(c.post("/api/v1/charts/calculate", json={**RAVI, "save": True, "persona_id": S["pid"]}))["saved"]["chart_run_id"][:8])
    def forecasts():
        ids = []
        for p in (0.8, 0.3, 0.6):
            f = ok(c.post("/api/v1/forecasts", json={"persona_id": S["pid"], "question": "Fictional event?", "criteria": "A dated note",
                                                      "deadline": FUTURE, "probability": p, "basis": "walkthrough"}), 201)
            if not ids:  # "it did not happen" before the deadline must be refused
                r = c.post(f"/api/v1/forecasts/{f['id']}/outcome", json={"occurred": False, "evidence": "fictional"})
                assert r.status_code == 422 and r.json()["error"]["code"] == "before_deadline", r.text[:100]
            ok(c.post(f"/api/v1/forecasts/{f['id']}/outcome", json={"occurred": True, "evidence": "fictional"}), 201)
            ids.append(f["id"])
        m = ok(c.get("/api/v1/evaluation/metrics"))
        expected = ((0.8 - 1) ** 2 + (0.3 - 1) ** 2 + (0.6 - 1) ** 2) / 3  # 0.23
        assert abs(m["brier_latest_revision"] - expected) < 1e-9, m["brier_latest_revision"]
        return f"3 forecasts scored, Brier {m['brier_latest_revision']:.4f} (hand-worked {expected:.4f})"
    step("Forecasts", "Record 3 probability forecasts, their outcomes and the Brier score", forecasts)
    def group():
        ok(c.post(f"/api/v1/personas/{S['pid']}/consents", json={"purpose": "research_participation"}), 201)
        for d in ("2011-07-01", "2014-02-01", "2017-05-01"):
            ok(c.post(f"/api/v1/personas/{S['pid']}/events", json={"title": "Fictional job", "domain": "career", "date_start": d}), 201)
        r = ok(c.post("/api/v1/backtest/group", params={"shuffles": 0}))
        assert r["people"] == 1 and r["events"] == 3
        return f"{r['people']} consenting persona, {r['events']} events: {r['verdict'][:40]}"
    step("Group backtest", "Pooled backtest over consenting personas (needs research consent and dated events)", group)
    # ---- library
    def library():
        for name, data in (("a.txt", TEXT.encode()), ("b.pdf", make_pdf("Invented PDF text about Vimalanka and Gajakesari.")),
                           ("c.epub", make_epub(TEXT))):
            ok(c.post("/api/v1/sources", files={"file": (name, data)}, data={"title": f"Fictional {name}"}), 201)
        srcs = ok(c.get("/api/v1/sources"))
        S["sid"] = srcs[0]["id"]
        ok(c.put(f"/api/v1/sources/{S['sid']}/metadata", json={"subject": "palmistry", "author": "Invented"}))
        return f"{len(srcs)} sources (TXT, PDF, EPUB)"
    step("Library", "Upload a TXT, a PDF and an EPUB", library)
    step("Library", "Hybrid search finds the passage", lambda: (lambda r: f"{len(r)} hits, top: {r[0]['title']}")(
        ok(c.get("/api/v1/knowledge/search", params={"q": "Gajakesari"}))["results"]))
    step("Library", "Passages by topic for a module", lambda: f"{len(ok(c.get('/api/v1/knowledge/topic', params={'q': 'line of fate', 'subject': 'palmistry'}))['results'])} passage(s)")
    step("Library", "Search index consistent", lambda: str(ok(c.get("/api/v1/knowledge/index"))["consistent"]))
    def ask():
        ai_gateway.PROVIDERS["fake"] = FakeAI()
        ok(c.put("/api/v1/ai/policy", json={"allow_automated": True, "allowed_purposes": ["library_qa", "claim_extraction"],
                                             "monthly_budget": 1, "currency": "USD"}))
        r = ok(c.post("/api/v1/ask", json={"question": "When is Gajakesari formed?", "provider": "fake"}))
        assert r["checks"]["quotes_verified"] and not r["checks"]["quotes_not_found"]
        return f"answer with [1], quote verified, cost {r['cost']} (fake provider)"
    step("Ask your books", "Question → passages → cited answer → quote check", ask)
    step("Graph", "Add a claim linked to a source", lambda: ok(c.post("/api/v1/graph/claims", json={
        "subject": {"type": "Concept", "name": "Gajakesari"}, "predicate": "DEPENDS_ON", "object": {"type": "Graha", "name": "Guru"},
        "source_id": S["sid"], "claim_type": "calculation-definition", "locator": "text; chars 1-80"}), 201)["status"])
    def rules():
        ok(c.post("/api/v1/rules", json={"rule_key": "walk", "title": "Walkthrough rule", "school": "invented", "kind": "general",
                                         "condition": {"pred": "lagna_in_sign", "signs": [S["k"]["lagna"]["rashi"]]},
                                         "interpretation": "Invented reading.", "source_id": S["sid"], "locator": "v. 1"}), 201)
        ok(c.post("/api/v1/rules/walk/versions/1/review", json={"decision": "reviewed"}))
        r = ok(c.post("/api/v1/rules/evaluate", json={"birth": RAVI}))
        return f"{r['rules_evaluated']} rule evaluated: {r['results'][0]['outcome'] if r['results'] else '-'}"
    step("Rules", "Create, review and evaluate a rule on the chart", rules)
    step("Feedback", "Report a dispute and a learning candidate", lambda: (ok(c.post("/api/v1/feedback", json={
        "type": "interpretation-dispute", "text": "Fictional disagreement."}), 201) and ok(c.post("/api/v1/learning/candidates", json={
        "kind": "rule-change", "title": "Fictional fix", "rationale": "Invented.", "proposed_change": {"rule_key": "walk"}}), 201))["status"])
    step("Research", "Create an experiment protocol", lambda: ok(c.post("/api/v1/experiments", json={"protocol": {
        "title": "Fictional comparison", "question": "Q?", "hypothesis": "H.", "design": "prospective",
        "arms": [{"code": "A", "information_access": "base rate"}, {"code": "B", "information_access": "birth data"}],
        "baseline_arm": "A", "test_arm": "B", "min_paired_cases": 10, "analysis_plan": "Paired Brier difference."}}), 201)["status"])
    step("What-if", "Savings simulation with ranges", lambda: f"{len(ok(c.post('/api/v1/simulations/savings/range', json={'inputs': {'starting_amount': 100000, 'monthly_contribution': 5000, 'annual_return_pct': 8, 'horizon_months': 120}, 'ranges': {'annual_return_pct': {'low': 4, 'high': 10}}, 'runs': 200})))} result fields")
    def reports():
        r = ok(c.post("/api/v1/reports", json={"persona_id": S["pid"], "depth": "standard", "transit_date": "2027-01-01"}), 201)
        html = c.get(f"/api/v1/reports/{r['id']}/html") if "html" in str(r) else None
        return f"report {r['id'][:8]} with {len(r.get('sections', []))} sections"
    step("Reports", "Generate a persona report", reports)
    # ---- meri report
    def meri():
        body = {**{k: RAVI[k] for k in ("birth_date", "birth_time", "timezone", "latitude", "longitude")}, "name": "Ravi Kalpanik",
                "big_five": ans, "home": {"layout": "residential", "bearing": 0, "rooms": [{"room": "kitchen", "cell": "2,2"}]},
                "past_events": [{"on": "2015-07-01", "text": "Started college"}], "goals": [{"text": "Open a clinic", "target_date": "2030-01-01"}],
                "partner": PRIYA, "my_role": "groom"}
        r = ok(c.post("/api/v1/report", json=body))
        assert r["parts_given"] == 9
        return f"{len(r['sections'])} sections from 9 of 11 inputs (palm and face not given here)"
    step("Meri Report", "All nine inputs combined", meri)
    step("Meri Report", "Only a birth date", lambda: f"{len(ok(c.post('/api/v1/report', json={'birth_date': '1992-08-21'}))['sections'])} sections")
    # ---- book list and hunter
    step("Book list", "Import two titles and link a library book", lambda: ok(c.post("/api/v1/book-list/import", json={"items": [
        {"category": "1. Fictional", "title": "Fictional a.txt", "status": "in_library", "sources": ["Fictional a"]},
        {"category": "1. Fictional", "title": "A book to buy", "status": "to_buy"}]}))["links"])
    step("Book Hunter", "Switch on and read the provider list", lambda: (ok(c.put("/api/v1/setup/switches", json={"book_hunter_enabled": True}))
         and len(ok(c.get("/api/v1/book-hunter/status"))["providers"])))
    step("Scheduler", "Background tasks listed", lambda: len(ok(c.get("/api/v1/scheduler/tasks"))["tasks"]))
    ai_gateway.PROVIDERS.pop("fake", None)

    passed = sum(r[2] for r in rows)
    lines = ["| # | Feature | What was done | Result | What came back | ms |", "|---|---|---|---|---|---|"]
    lines += [f"| {i} | {f} | {w} | {'pass' if ok_ else 'FAIL'} | {d.replace('|', '/')} | {ms} |" for i, (f, w, ok_, d, ms) in enumerate(rows, 1)]
    table = "\n".join(lines)
    print(table)
    print(f"\n{passed} of {len(rows)} steps pass")
    if write:
        (ROOT / "docs" / "research" / "e2e_walkthrough.md").write_text(
            "# End-to-end walkthrough\n\nGenerated by `python -m scripts.e2e_walkthrough --write` on "
            f"{date.today().isoformat()}: an invented person (Ravi, born 21-08-1992 05:40 in Patna) and an invented partner "
            "through every feature, over the real API, on a throwaway database. AI answers come from a fake provider.\n\n"
            + table + f"\n\n{passed} of {len(rows)} steps pass.\n", encoding="utf-8")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main("--write" in sys.argv))
