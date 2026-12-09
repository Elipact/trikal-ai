"""Phase 08: rule language, three-valued logic, traces, review gates, references, uncertainty.

Every rule in this file is an invented test fixture with an invented source. None is offered as
a classical rule, and the shipped catalogue is empty.
"""
from datetime import datetime

import pytest

from astrology_engine import rule_engine as E
from astrology_engine.kundali import build_kundali
from core import db
from core.errors import ApiError
from services import rules

T, F, U = E.TRUE, E.FALSE, E.UNKNOWN
BIRTH = {"birth_date": "2000-01-01", "birth_time": "12:00:00", "timezone": "Asia/Kolkata",
         "latitude": 28.6139, "longitude": 77.2090}
# Calculated for this fictional birth (see the Varga matrix test output in earlier sessions):
# Lagna Meena; Surya Dhanu, Chandra Tula, Mangala Kumbha, Budha Dhanu, Guru Mesha, Shukra Vrishchika,
# Shani Mesha, Rahu Karka, Ketu Makara.


@pytest.fixture(scope="module")
def facts():
    return E.chart_facts(build_kundali(datetime(2000, 1, 1, 12, 0), "Asia/Kolkata", 28.6139, 77.2090))


@pytest.fixture(scope="module")
def fuzzy():
    return E.chart_facts(build_kundali(datetime(2000, 1, 1, 12, 0), "Asia/Kolkata", 28.6139, 77.2090,
                                       birth_time_uncertainty_minutes=180))


def val(node, f):
    return E.evaluate_node(node, f, lambda key: ("indeterminate", "no catalogue"))["value"]


def P(pred, **args):
    return {"pred": pred, **args}


def src(client, title="Fictional rule source"):
    r = client.post("/api/v1/sources", files={"file": (title + ".txt", ("Invented text: " + title).encode())},
                    data={"title": title})
    return r.json()["id"]


def new_rule(client, key, condition, **extra):
    body = {"rule_key": key, "title": "Fictional " + key, "school": "invented school", "kind": "yoga",
            "condition": condition, **extra}
    return client.post("/api/v1/rules", json=body)


# ---- chart facts and predicates -------------------------------------------

def test_facts_match_the_calculated_chart(facts):
    d1 = facts["charts"]["D1"]
    assert E.RASHIS[d1["lagna"]] == "Meena"
    assert {g: E.RASHIS[s] for g, s in d1["placements"].items()} == {
        "Surya": "Dhanu", "Chandra": "Tula", "Mangala": "Kumbha", "Budha": "Dhanu", "Guru": "Mesha",
        "Shukra": "Vrishchika", "Shani": "Mesha", "Rahu": "Karka", "Ketu": "Makara"}
    assert sorted(facts["charts"]) == sorted(E.CHARTS) and facts["uncertainty_minutes"] == 0


@pytest.mark.parametrize("node,expected", [
    (P("graha_in_sign", graha="Surya", signs=["Dhanu", "Makara"]), T),
    (P("graha_in_sign", graha="Surya", signs=["Mesha"]), F),
    (P("graha_in_house", graha="Guru", houses=[2]), T),                        # Mesha is 2nd from Meena
    (P("graha_in_house", graha="Guru", houses=[1, 4, 7, 10], **{"from": "Chandra"}), T),   # Mesha is 7th from Tula
    (P("graha_in_house", graha="Surya", houses=[1, 4, 7, 10], **{"from": "Chandra"}), F),  # Dhanu is 3rd from Tula
    (P("grahas_conjunct", grahas=["Surya", "Budha"]), T),
    (P("grahas_conjunct", grahas=["Guru", "Shani"]), T),
    (P("grahas_conjunct", grahas=["Surya", "Budha", "Guru"]), F),
    (P("graha_dignity", graha="Shani", dignity="debilitated"), T),             # Shani in Mesha
    (P("graha_dignity", graha="Chandra", dignity="exalted"), F),
    (P("graha_dignity", graha="Rahu", dignity="exalted"), U),                  # not assigned
    (P("graha_retrograde", graha="Surya"), F),
    (P("graha_retrograde", graha="Ketu"), U),
    (P("lagna_in_sign", signs=["Meena"]), T),
    (P("moon_nakshatra_in", nakshatras=["Swati"]), T),
    (P("house_lord_in_house", house=1, in_houses=[2]), T),                     # Meena's lord Guru is in the 2nd
    (P("house_lord_in_house", house=10, in_houses=[2]), T),                    # 10th Dhanu, lord Guru, 2nd
    (P("house_lord_in_house", house=7, in_houses=[1, 4, 7]), F),               # 7th Kanya, lord Budha in the 10th
    (P("graha_in_sign", graha="Chandra", signs=["Tula"], chart="D9"), F),      # D9 Moon is in Meena
    (P("graha_in_sign", graha="Chandra", signs=["Meena"], chart="D9"), T),
])
def test_predicates_on_a_known_chart(facts, node, expected):
    E.validate(node)
    assert val(node, facts) == expected


def test_trace_shows_the_facts_used(facts):
    t = E.evaluate_node(P("graha_in_house", graha="Guru", houses=[7], **{"from": "Chandra"}), facts, None)
    assert t == {"pred": "graha_in_house", "args": {"graha": "Guru", "houses": [7], "from": "Chandra"},
                 "value": T, "used": {"Guru": "Mesha", "Chandra": "Tula", "house": 7}}


# ---- three-valued logic ---------------------------------------------------

def test_kleene_truth_tables(facts):
    t = P("lagna_in_sign", signs=["Meena"])
    f = P("lagna_in_sign", signs=["Mesha"])
    u = P("graha_retrograde", graha="Rahu")
    table = {"all": {(T, T): T, (T, F): F, (T, U): U, (F, U): F, (U, U): U, (F, F): F},
             "any": {(T, T): T, (T, F): T, (T, U): T, (F, U): U, (U, U): U, (F, F): F}}
    node = {T: t, F: f, U: u}
    for op, rows in table.items():
        for (a, b), expected in rows.items():
            assert val({"op": op, "args": [node[a], node[b]]}, facts) == expected, (op, a, b)
            assert val({"op": op, "args": [node[b], node[a]]}, facts) == expected
    assert [val({"op": "not", "args": [node[x]]}, facts) for x in (T, F, U)] == [F, T, U]
    assert val({"op": "all", "args": []}, facts) == U and val({"op": "any", "args": []}, facts) == U


def test_uncertain_birth_time_gives_unknown_not_false(fuzzy, facts):
    assert fuzzy["charts"]["D1"]["lagna"] is None and facts["charts"]["D1"]["lagna"] is not None
    house = P("graha_in_house", graha="Guru", houses=[2])
    t = E.evaluate_node(house, fuzzy, None)
    assert t["value"] == U and "birth-time uncertainty of ±180 minutes" in t["reason"]
    # Planet-to-planet tests do not depend on the Lagna and stay decided.
    assert val(P("graha_in_house", graha="Guru", houses=[7], **{"from": "Chandra"}), fuzzy) == T
    assert val(P("graha_in_sign", graha="Surya", signs=["Dhanu"]), fuzzy) == T
    # False is still reachable when the stable part already decides it.
    assert val({"op": "all", "args": [house, P("graha_in_sign", graha="Surya", signs=["Mesha"])]}, fuzzy) == F
    assert val({"op": "any", "args": [house, P("graha_in_sign", graha="Surya", signs=["Dhanu"])]}, fuzzy) == T
    assert val({"op": "not", "args": [house]}, fuzzy) == U


def test_rule_outcomes_with_exceptions(facts, fuzzy):
    cond = P("grahas_conjunct", grahas=["Guru", "Shani"])
    no_ex = E.evaluate_rule(cond, [], facts, None)
    assert no_ex["outcome"] == "present"
    applies = [{"label": "Shani debilitated", "condition": P("graha_dignity", graha="Shani", dignity="debilitated")}]
    r = E.evaluate_rule(cond, applies, facts, None)
    assert r["outcome"] == "cancelled" and r["exceptions_applied"] == ["Shani debilitated"]
    spare = [{"label": "never", "condition": P("lagna_in_sign", signs=["Mesha"])}]
    assert E.evaluate_rule(cond, spare, facts, None)["outcome"] == "present"
    undecided = [{"label": "depends on Lagna", "condition": P("lagna_in_sign", signs=["Meena"])}]
    r = E.evaluate_rule(cond, undecided, fuzzy, None)
    assert r["outcome"] == "indeterminate" and r["exceptions_undecided"] == ["depends on Lagna"]
    absent = E.evaluate_rule(P("lagna_in_sign", signs=["Mesha"]), applies, facts, None)
    assert absent["outcome"] == "absent" and absent["exceptions"] == []          # exceptions not even consulted


# ---- validation: only the whitelisted language ----------------------------

@pytest.mark.parametrize("bad", [
    "os.system('x')", ["all"], {}, {"op": "all"}, {"op": "xor", "args": []}, {"op": "not", "args": []},
    {"op": "all", "pred": "lagna_in_sign", "args": []}, {"pred": "__import__"}, {"pred": "eval", "code": "1"},
    {"pred": "graha_in_sign", "graha": "Pluto", "signs": ["Mesha"]},
    {"pred": "graha_in_sign", "graha": "Surya", "signs": ["Aries"]},
    {"pred": "graha_in_sign", "graha": "Surya", "signs": []},
    {"pred": "graha_in_sign", "graha": "Surya", "signs": ["Mesha"], "extra": 1},
    {"pred": "graha_in_house", "graha": "Surya", "houses": [0]},
    {"pred": "graha_in_house", "graha": "Surya", "houses": [True]},
    {"pred": "graha_in_house", "graha": "Surya", "houses": [1], "from": "Earth"},
    {"pred": "graha_in_sign", "graha": "Surya", "signs": ["Mesha"], "chart": "D5"},
    {"pred": "grahas_conjunct", "grahas": ["Surya"]},
    {"pred": "grahas_conjunct", "grahas": ["Surya", "Surya"]},
    {"pred": "graha_dignity", "graha": "Surya", "dignity": "happy"},
    {"pred": "moon_nakshatra_in", "nakshatras": ["Nowhere"]},
    {"pred": "rule_ref", "rule": ""},
])
def test_invalid_trees_are_rejected(bad):
    with pytest.raises(E.RuleError):
        E.validate(bad)


def test_depth_and_size_limits():
    deep = P("lagna_in_sign", signs=["Mesha"])
    for _ in range(E.MAX_DEPTH):
        deep = {"op": "not", "args": [deep]}
    with pytest.raises(E.RuleError, match="deeper"):
        E.validate(deep)
    wide = {"op": "any", "args": [P("lagna_in_sign", signs=["Mesha"])] * (E.MAX_NODES + 1)}
    with pytest.raises(E.RuleError, match="nodes"):
        E.validate(wide)


# ---- catalogue: creation, review gates ------------------------------------

def test_catalogue_ships_empty_and_vocabulary_is_published(client):
    assert client.get("/api/v1/rules").json() == []
    v = client.get("/api/v1/rules/vocabulary").json()
    assert set(v["predicates"]) == set(E.PREDICATES) and "unknown" in v["values"]
    assert "nothing in a rule is executed" in v["note"]
    r = client.post("/api/v1/rules/evaluate", json={"birth": BIRTH}).json()
    assert r["rules_evaluated"] == 0 and r["results"] == []


def test_candidate_rule_is_not_evaluated_and_cannot_be_reviewed_without_citation(client):
    cond = P("grahas_conjunct", grahas=["Guru", "Shani"])
    r = new_rule(client, "fixture-conjunction", cond)
    assert r.status_code == 201 and r.json()["active_version"] is None
    assert r.json()["versions"][0]["status"] == "candidate" and r.json()["versions"][0]["empirical_status"] == "untested"
    assert client.post("/api/v1/rules/evaluate", json={"birth": BIRTH}).json()["rules_evaluated"] == 0
    rv = client.post("/api/v1/rules/fixture-conjunction/versions/1/review", json={"decision": "reviewed"})
    assert rv.status_code == 409 and rv.json()["error"]["code"] == "not_reviewable"
    msg = rv.json()["error"]["message"]
    assert "No source" in msg and "No locator" in msg and "No interpretation" in msg
    tested = client.post("/api/v1/rules/evaluate", json={"birth": BIRTH, "include_candidates": True}).json()
    assert tested["results"][0]["outcome"] == "present"
    assert tested["results"][0]["category"].startswith("EXPERIMENTAL HYPOTHESIS")
    assert new_rule(client, "fixture-conjunction", cond).status_code == 409
    assert new_rule(client, "Bad Key!", cond).status_code == 422
    bad = new_rule(client, "bad-tree", {"pred": "eval", "code": "1"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_rule"
    assert new_rule(client, "no-source", cond, source_id="missing").status_code == 404
    assert [r["rule_key"] for r in client.get("/api/v1/rules").json()] == ["fixture-conjunction"]


def test_empty_rule_can_never_be_activated(client):
    sid = src(client)
    new_rule(client, "empty-rule", {"op": "all", "args": []}, interpretation="x", source_id=sid, locator="p. 1")
    r = client.post("/api/v1/rules/empty-rule/versions/1/review", json={"decision": "reviewed"})
    assert r.status_code == 409 and "empty rule cannot be activated" in r.json()["error"]["message"]
    t = client.post("/api/v1/rules/evaluate", json={"birth": BIRTH, "include_candidates": True}).json()["results"][0]
    assert t["outcome"] == "indeterminate"


def test_reviewed_rule_evaluates_with_trace_and_citation(client):
    sid = src(client)
    cond = {"op": "all", "args": [P("grahas_conjunct", grahas=["Guru", "Shani"]),
                                  P("graha_in_house", graha="Guru", houses=[2])]}
    exc = [{"label": "Guru retrograde", "condition": P("graha_retrograde", graha="Guru")}]
    new_rule(client, "fixture-pair", cond, exceptions=exc, source_id=sid, locator="invented verse 3",
             interpretation="Invented text: the source calls this pairing 'the fixture combination'.")
    assert client.post("/api/v1/rules/fixture-pair/versions/1/review",
                       json={"decision": "reviewed", "note": "matches the invented text"}).status_code == 200
    out = client.post("/api/v1/rules/evaluate", json={"birth": BIRTH}).json()
    r = out["results"][0]
    assert (r["outcome"], r["category"], r["empirical_status"]) == ("present", "TRADITIONAL INTERPRETATION", "untested")
    assert r["interpretation"].startswith("Invented text") and r["citation"]["locator"] == "invented verse 3"
    assert r["citation"]["source_title"] == "Fictional rule source"
    leaves = r["condition_trace"]["children"]
    assert leaves[0]["used"] == {"Guru": "Mesha", "Shani": "Mesha"} and leaves[1]["used"]["house"] == 2
    assert r["exceptions"][0]["value"] == "false" and "not a prediction" in out["note"]
    # With a wide birth-time uncertainty the house test cannot be decided.
    fuzzy = client.post("/api/v1/rules/evaluate", json={"birth": {**BIRTH, "birth_time_uncertainty_minutes": 180}}).json()
    r = fuzzy["results"][0]
    assert r["outcome"] == "indeterminate" and r["interpretation"] is None
    assert any("birth-time uncertainty" in x for x in r["unknown_because"])
    assert fuzzy["outcome_counts"]["indeterminate"] == 1


def test_versions_are_immutable_and_a_new_reviewed_version_supersedes(client, settings):
    sid = src(client)
    kw = dict(source_id=sid, locator="v. 1", interpretation="invented")
    new_rule(client, "fixture-v", P("lagna_in_sign", signs=["Mesha"]), **kw)
    client.post("/api/v1/rules/fixture-v/versions/1/review", json={"decision": "reviewed"})
    assert client.post("/api/v1/rules/evaluate", json={"birth": BIRTH}).json()["results"][0]["outcome"] == "absent"
    r = client.post("/api/v1/rules/fixture-v/versions", json={"condition": P("lagna_in_sign", signs=["Meena"]), **kw})
    assert r.status_code == 201 and r.json()["active_version"] == 1            # still the reviewed one
    assert client.post("/api/v1/rules/evaluate", json={"birth": BIRTH}).json()["results"][0]["version_no"] == 1
    client.post("/api/v1/rules/fixture-v/versions/2/review", json={"decision": "reviewed"})
    rule = client.get("/api/v1/rules/fixture-v").json()
    assert rule["active_version"] == 2 and [v["status"] for v in rule["versions"]] == ["reviewed", "superseded"]
    assert client.post("/api/v1/rules/evaluate", json={"birth": BIRTH}).json()["results"][0]["outcome"] == "present"
    assert client.post("/api/v1/rules/fixture-v/versions/1/review", json={"decision": "reviewed"}).status_code == 409
    conn = db.connect(settings.db_path)
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE rule_versions SET condition_ast='{}'")
    conn.close()


def test_stale_source_blocks_review(client):
    sid = src(client)
    new_rule(client, "fixture-stale", P("lagna_in_sign", signs=["Meena"]), source_id=sid, locator="v. 1",
             interpretation="invented")
    client.post(f"/api/v1/sources/{sid}/versions", files={"file": ("new.txt", b"A revised invented text.")})
    r = client.post("/api/v1/rules/fixture-stale/versions/1/review", json={"decision": "reviewed"})
    assert r.status_code == 409 and "newer version" in r.json()["error"]["message"]


# ---- references between rules ---------------------------------------------

def test_rule_references_missing_targets_and_cycles(client):
    sid = src(client)
    kw = dict(source_id=sid, locator="v. 1", interpretation="invented")
    new_rule(client, "base", P("lagna_in_sign", signs=["Meena"]), **kw)
    new_rule(client, "derived", {"op": "all", "args": [P("rule_ref", rule="base"),
                                                       P("graha_in_sign", graha="Surya", signs=["Dhanu"])]}, **kw)
    r = client.post("/api/v1/rules/derived/versions/1/review", json={"decision": "reviewed"})
    assert r.status_code == 409 and "no reviewed version: base" in r.json()["error"]["message"]
    client.post("/api/v1/rules/base/versions/1/review", json={"decision": "reviewed"})
    assert client.post("/api/v1/rules/derived/versions/1/review", json={"decision": "reviewed"}).status_code == 200
    out = {x["rule_key"]: x for x in client.post("/api/v1/rules/evaluate", json={"birth": BIRTH}).json()["results"]}
    assert out["derived"]["outcome"] == "present"
    assert out["derived"]["condition_trace"]["children"][0]["used"] == {"rule": "base", "outcome": "present"}
    # A new version of `base` that points back at `derived` would close a loop: refused at review.
    client.post("/api/v1/rules/base/versions", json={"condition": P("rule_ref", rule="derived"), **kw})
    r = client.post("/api/v1/rules/base/versions/2/review", json={"decision": "reviewed"})
    assert r.status_code == 409 and "Circular reference: base -> derived -> base" in r.json()["error"]["message"]
    new_rule(client, "selfish", P("rule_ref", rule="selfish"), **kw)
    assert "Circular reference" in client.post("/api/v1/rules/selfish/versions/1/review",
                                               json={"decision": "reviewed"}).json()["error"]["message"]
    # Even if evaluated as a candidate, a loop ends as indeterminate instead of recursing forever.
    t = client.post("/api/v1/rules/evaluate", json={"birth": BIRTH, "include_candidates": True, "rule_keys": ["selfish"]})
    assert t.json()["results"][0]["outcome"] == "indeterminate"
    assert client.delete("/api/v1/rules/base").json()["error"]["code"] == "rule_in_use"
    assert client.delete("/api/v1/rules/derived").status_code == 200
    r = client.post("/api/v1/rules/evaluate", json={"birth": BIRTH, "rule_keys": ["nope"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "rule_not_evaluable"


def test_same_condition_with_different_readings_is_listed(client):
    a, b = src(client, "Invented text A"), src(client, "Invented text B")
    cond = P("grahas_conjunct", grahas=["Guru", "Shani"])
    for key, sid, reading in (("reading-a", a, "Text A calls it favourable."), ("reading-b", b, "Text B calls it unfavourable.")):
        new_rule(client, key, cond, source_id=sid, locator="v. 1", interpretation=reading)
        client.post(f"/api/v1/rules/{key}/versions/1/review", json={"decision": "reviewed"})
    c = client.get("/api/v1/rules/conflicts").json()
    assert len(c["same_condition_different_interpretation"]) == 1
    pair = c["same_condition_different_interpretation"][0]["rules"]
    assert {p["source_title"] for p in pair} == {"Invented text A", "Invented text B"}
    assert "does not choose" in c["note"]
    both = client.post("/api/v1/rules/evaluate", json={"birth": BIRTH}).json()["results"]
    assert [r["outcome"] for r in both] == ["present", "present"]              # both readings reported


def test_owner_isolation(client, settings):
    new_rule(client, "mine", P("lagna_in_sign", signs=["Meena"]))
    conn = db.connect(settings.db_path)
    conn.execute("INSERT INTO users(id,display_name,role,status,created_at) VALUES('other','x','owner','active',?)",
                 (db.now(),))
    assert rules.list_rules(conn, "other") == []
    for call in (lambda: rules.get(conn, "other", "mine"), lambda: rules.delete(conn, "other", "mine"),
                 lambda: rules.review(conn, "other", "mine", 1, "rejected", None)):
        with pytest.raises(ApiError) as e:
            call()
        assert e.value.status == 404
    conn.close()


# ---- birth-time uncertainty walk ------------------------------------------

def test_uncertainty_walk_finds_changes_and_their_times(client):
    sid = src(client)
    new_rule(client, "lagna-meena", P("lagna_in_sign", signs=["Meena"]), source_id=sid, locator="v. 1", interpretation="invented")
    new_rule(client, "sun-dhanu", P("graha_in_sign", graha="Surya", signs=["Dhanu"]), source_id=sid, locator="v. 2", interpretation="invented")
    for key in ("lagna-meena", "sun-dhanu"):
        client.post(f"/api/v1/rules/{key}/versions/1/review", json={"decision": "reviewed"})
    r = client.post("/api/v1/charts/uncertainty", json={"birth": {**BIRTH, "birth_time_uncertainty_minutes": 90}, "step_minutes": 3})
    assert r.status_code == 200, r.text
    u = r.json()
    assert u["range"]["minutes"] == 180 and u["category"] == "CALCULATED FACT"
    assert "lagna_rashi" in u["unstable_features"] and "sun_rashi" in u["stable_features"]
    segs = u["features"]["lagna_rashi"]["segments"]
    assert "Meena" in [s["value"] for s in segs] and len(segs) >= 2
    assert all(a["to_utc"] == b["from_utc"] for a, b in zip(segs, segs[1:]))    # segments tile the range
    assert segs[0]["from_utc"] == u["range"]["from_utc"] and segs[-1]["to_utc"] == u["range"]["to_utc"]
    # The refined change time is a real boundary: one second either side gives different Lagna signs.
    change = datetime.strptime(segs[0]["to_utc"], "%Y-%m-%d %H:%M:%S UTC")
    from datetime import timedelta
    signs = [build_kundali(change + timedelta(seconds=s), "UTC", 28.6139, 77.2090)["lagna"]["rashi"] for s in (-2, 2)]
    assert signs == [segs[0]["value"], segs[1]["value"]]
    by = {x["rule_key"]: x for x in u["rules"]}
    assert by["sun-dhanu"] == {"rule_key": "sun-dhanu", "outcomes_in_range": ["present"], "stable": True}
    assert by["lagna-meena"]["stable"] is False and set(by["lagna-meena"]["outcomes_in_range"]) == {"absent", "present"}
    assert "recorded time is not changed" in u["note"]


def test_unknown_birth_time_covers_the_day_and_gives_no_single_lagna(client):
    u = client.post("/api/v1/charts/uncertainty", json={"birth": BIRTH, "time_unknown": True, "step_minutes": 10}).json()
    assert u["mode"].startswith("birth time unknown") and u["range"]["minutes"] == 1440
    assert len(u["features"]["lagna_rashi"]["values"]) == 12                  # every sign rises during a day
    assert u["features"]["sun_rashi"]["stable"] is True and u["features"]["sun_rashi"]["values"] == ["Dhanu"]
    assert "lagna_rashi" in u["unstable_features"]


def test_uncertainty_input_rules(client):
    def code(**kw):
        r = client.post("/api/v1/charts/uncertainty", json={"birth": BIRTH, **kw})
        return r.status_code
    assert code() == 422                                                      # no uncertainty and time not unknown
    assert code(time_unknown=True, step_minutes=0.25) == 422                  # too many samples
    assert code(time_unknown=True, step_minutes=100) == 422
    bad_zone = client.post("/api/v1/charts/uncertainty", json={"birth": {**BIRTH, "timezone": "Nope/Zone"}, "time_unknown": True})
    assert bad_zone.status_code == 422 and bad_zone.json()["error"]["code"] == "unknown_timezone"


# ---- Parashari aspects and degree geometry (hand-derived from the placements above) -------------
# Counting signs from the graha with its own sign as 1:
#   Guru in Mesha  -> 5th Simha, 7th Tula (Chandra), 9th Dhanu (Surya, Budha)
#   Shani in Mesha -> 3rd Mithuna, 7th Tula (Chandra), 10th Makara (Ketu)
#   Mangala in Kumbha -> 4th Vrishabha, 7th Simha, 8th Kanya (all empty)
#   Chandra in Tula -> 7th Mesha (Guru, Shani); Surya/Budha in Dhanu -> Mithuna; Shukra -> Vrishabha
# Houses from Lagna Meena: Simha 6, Tula 8, Dhanu 10, Mithuna 4, Makara 11, Vrishabha 3, Kanya 7.

@pytest.mark.parametrize("graha,target,expected", [
    ("Guru", "Chandra", T), ("Guru", "Surya", T), ("Guru", "Budha", T), ("Guru", "Mangala", F),
    ("Guru", "Shani", F),                      # same sign is a conjunction, not an aspect
    ("Shani", "Chandra", T), ("Shani", "Ketu", T), ("Shani", "Surya", F),
    ("Chandra", "Guru", T), ("Chandra", "Shani", T), ("Chandra", "Surya", F),
    ("Mangala", "Surya", F), ("Mangala", "Shukra", F), ("Surya", "Chandra", F), ("Shukra", "Mangala", F),
])
def test_graha_aspects_graha(facts, graha, target, expected):
    assert val(P("graha_aspects_graha", graha=graha, target=target), facts) == expected


@pytest.mark.parametrize("graha,houses,expected", [
    ("Guru", [6], T), ("Guru", [8], T), ("Guru", [10], T), ("Guru", [1, 2, 7, 9], F),
    ("Shani", [4, 8, 11], T), ("Shani", [10], F),
    ("Mangala", [3], T), ("Mangala", [6], T), ("Mangala", [7], T), ("Mangala", [4, 8], F),
    ("Surya", [4], T), ("Shukra", [3], T), ("Chandra", [2], T), ("Chandra", [8], F),
])
def test_graha_aspects_house(facts, graha, houses, expected):
    assert val(P("graha_aspects_house", graha=graha, houses=houses), facts) == expected


def test_node_aspects_are_unknown_never_false(facts):
    for node in (P("graha_aspects_graha", graha="Rahu", target="Surya"),
                 P("graha_aspects_house", graha="Ketu", houses=[1])):
        out = E.evaluate_node(node, facts, lambda key: ("indeterminate", ""))
        assert out["value"] == U and "not assigned" in out["reason"]
    # Rahu and Ketu can still be the target of another graha's aspect.
    assert val(P("graha_aspects_graha", graha="Shani", target="Ketu"), facts) == T


def test_aspect_trace_shows_the_signs_used(facts):
    out = E.evaluate_node(P("graha_aspects_graha", graha="Guru", target="Chandra"), facts,
                          lambda key: ("indeterminate", ""))
    assert out["used"]["Guru"] == "Mesha" and out["used"]["Chandra"] == "Tula"
    assert set(out["used"]["aspects_signs"]) == {"Simha", "Tula", "Dhanu"}
    out = E.evaluate_node(P("graha_aspects_house", graha="Guru", houses=[10]), facts,
                          lambda key: ("indeterminate", ""))
    assert out["used"]["aspects_houses"] == [6, 8, 10] and out["used"]["lagna"] == "Meena"


def test_house_aspect_needs_a_stable_lagna(fuzzy):
    # With a three-hour birth-time uncertainty the Lagna is not one sign, so a house cannot be named.
    assert val(P("graha_aspects_house", graha="Guru", houses=[10]), fuzzy) == U
    # The sign-to-sign aspect of slow grahas does not depend on the Lagna and stays decided.
    assert val(P("graha_aspects_graha", graha="Guru", target="Surya"), fuzzy) == T


def test_degree_predicates_agree_with_the_calculated_longitudes(facts):
    k = build_kundali(datetime(2000, 1, 1, 12, 0), "Asia/Kolkata", 28.6139, 77.2090)
    lon = {g["name"]: g["longitude"] for g in k["grahas"]}
    guru_deg = lon["Guru"] % 30
    assert 1.0 < guru_deg < 2.0                      # 1.39 degrees of Mesha
    assert val(P("graha_degree_between", graha="Guru", from_degree=0, to_degree=10), facts) == T
    assert val(P("graha_degree_between", graha="Guru", from_degree=10, to_degree=20), facts) == F
    # the lower bound is included, the upper bound is not
    assert val(P("graha_degree_between", graha="Guru", from_degree=guru_deg, to_degree=30), facts) == T
    assert val(P("graha_degree_between", graha="Guru", from_degree=0, to_degree=guru_deg), facts) == F

    sep = abs((lon["Surya"] - lon["Budha"] + 180) % 360 - 180)
    assert 8.5 < sep < 8.7
    assert val(P("grahas_within_degrees", grahas=["Surya", "Budha"], orb=9), facts) == T
    assert val(P("grahas_within_degrees", grahas=["Budha", "Surya"], orb=8), facts) == F
    out = E.evaluate_node(P("grahas_within_degrees", grahas=["Surya", "Budha"], orb=9), facts,
                          lambda key: ("indeterminate", ""))
    assert out["used"]["separation_degrees"] == pytest.approx(sep, abs=1e-3)
    # separation is the shorter arc: Rahu and Ketu are exactly opposite
    assert val(P("grahas_within_degrees", grahas=["Rahu", "Ketu"], orb=179.9), facts) == F
    assert val(P("grahas_within_degrees", grahas=["Rahu", "Ketu"], orb=180), facts) == T
    # across 0 Mesha: Guru at 1.39 and a point near 360 would be close; Guru-Shani are 15.16 apart
    assert val(P("grahas_within_degrees", grahas=["Guru", "Shani"], orb=15), facts) == F
    assert val(P("grahas_within_degrees", grahas=["Guru", "Shani"], orb=15.5), facts) == T


def test_degree_tests_are_unknown_when_the_samples_disagree(facts, fuzzy):
    # Chandra is at 16.71 Tula at noon and moves about a degree and a half in three hours.
    narrow = P("graha_degree_between", graha="Chandra", from_degree=16.5, to_degree=17)
    assert val(narrow, facts) == T
    out = E.evaluate_node(narrow, fuzzy, lambda key: ("indeterminate", ""))
    assert out["value"] == U and out["reason"]
    # A wide range that holds at every sampled time stays decided.
    assert val(P("graha_degree_between", graha="Chandra", from_degree=10, to_degree=25), fuzzy) == T
    assert val(P("graha_degree_between", graha="Guru", from_degree=0, to_degree=10), fuzzy) == T
    assert val(P("grahas_within_degrees", grahas=["Surya", "Budha"], orb=9), fuzzy) == T


@pytest.mark.parametrize("bad", [
    {"pred": "graha_aspects_graha", "graha": "Guru", "target": "Guru"},
    {"pred": "graha_aspects_graha", "graha": "Guru"},
    {"pred": "graha_aspects_graha", "graha": "Pluto", "target": "Guru"},
    {"pred": "graha_aspects_house", "graha": "Guru", "houses": [13]},
    {"pred": "graha_aspects_house", "graha": "Guru", "houses": []},
    {"pred": "graha_degree_between", "graha": "Guru", "from_degree": 10, "to_degree": 10},
    {"pred": "graha_degree_between", "graha": "Guru", "from_degree": 20, "to_degree": 5},
    {"pred": "graha_degree_between", "graha": "Guru", "from_degree": -1, "to_degree": 5},
    {"pred": "graha_degree_between", "graha": "Guru", "from_degree": 0, "to_degree": 31},
    {"pred": "graha_degree_between", "graha": "Guru", "from_degree": True, "to_degree": 5},
    {"pred": "graha_degree_between", "graha": "Guru", "from_degree": "1", "to_degree": 5},
    {"pred": "grahas_within_degrees", "grahas": ["Surya", "Surya"], "orb": 5},
    {"pred": "grahas_within_degrees", "grahas": ["Surya"], "orb": 5},
    {"pred": "grahas_within_degrees", "grahas": ["Surya", "Budha", "Guru"], "orb": 5},
    {"pred": "grahas_within_degrees", "grahas": ["Surya", "Budha"], "orb": 0},
    {"pred": "grahas_within_degrees", "grahas": ["Surya", "Budha"], "orb": 181},
    {"pred": "grahas_within_degrees", "grahas": ["Surya", "Budha"]},
    {"pred": "grahas_within_degrees", "grahas": ["Surya", "Budha"], "orb": 5, "extra": 1},
])
def test_invalid_aspect_and_degree_nodes_are_rejected(bad):
    with pytest.raises(E.RuleError):
        E.validate(bad)


def test_vocabulary_lists_the_new_predicates(client):
    v = client.get("/api/v1/rules/vocabulary").json()
    assert {"graha_aspects_graha", "graha_aspects_house", "graha_degree_between",
            "grahas_within_degrees"} <= set(v["predicates"])
    assert len(v["predicates"]) == 13
