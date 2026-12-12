"""Chat assistant: plain-language questions in any language, answered from the app's own calculations.

How it works
- The owner's message goes to Claude together with a fixed list of tools. Every tool runs here, in this server,
  on the app's own engines (Swiss Ephemeris charts, dashas, transits, Panchang, Guna Milan, numerology, the
  library index, persona records). Claude chooses which tools to call, reads their results and writes the answer.
- Numbers, positions and dates in an answer must come from a tool result; the system prompt says so and every
  tool call is shown to the owner next to the answer, so it can be checked.
- Nothing is sent unless the AI policy allows the purpose `assistant_chat`, a key is set and the monthly budget
  covers the next step. Spending is written to the same ledger as every other AI request.
- A persona's stored details go to the provider only when that persona has an active `external_providers`
  consent. Birth details the owner types into the chat are sent because the owner sent them.
- The assistant never changes stored data by itself. It can only propose a change (new persona, life event,
  fact, goal or birth details); the change runs when the owner presses Confirm.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, time, timezone

from pydantic import ValidationError

from core import db
from core.errors import ApiError, conflict, invalid, not_found
from astrology_engine import matching, numerology
from services import ai_gateway, charts, commands, persona, places, readings, twin

PURPOSE = "assistant_chat"
PROVIDER = "claude"
MAX_TOKENS = 8000          # per model call; also the output ceiling used for the budget estimate
MAX_STEPS = 10             # model calls per owner message (each tool round is one call)
MAX_TEXT = 4000            # characters in one owner message
MAX_HISTORY_MESSAGES = 60  # stored API messages replayed into the next call
LANGS = ("hinglish", "en", "hi")
CHANGE_KINDS = ("create_persona", "add_event", "add_fact", "add_goal", "new_birth_details")

SYSTEM = """You are the chat assistant of TRIKAL AI, a Vedic astrology and self-knowledge app. People ask in
Hindi, English, Hinglish or any other language. Answer in the language and script of the person's latest message
unless they ask for another. Use short sentences and plain words a child or an elderly person can follow.

Rules you must keep:
1. Every number, sign, house, nakshatra, degree, date, dasha period, transit, Panchang element, guna score or
   numerology number you state must come from a tool result in this conversation. Never compute or recall them
   yourself. If a tool cannot give it, say that it is not available.
2. Before calculating a chart you need birth date, birth time and birth place. Ask for whatever is missing. If the
   time is uncertain, say so and pass birth_time_accuracy "approximate" or "unknown"; then warn that the Lagna,
   houses and dasha dates may not be reliable (the tool reports which parts stay reliable).
3. Keep three kinds of statement apart and label them: CALCULATED FACT (from a tool), TRADITIONAL MEANING (what
   the tradition says, from the traditional_meaning tool, a chart_analysis rule or a library passage, naming the
   source), and your SUMMARY. Never present a traditional meaning as proven or a future event as certain.
   For "what will happen / when" questions, give the running and coming periods and transits from the tools and
   what the tradition associates with them, with the word "tradition" in your answer.
4. Never predict death, lifespan, serious illness or accidents; never give medical, legal or investment advice;
   suggest a qualified professional instead. Do not frighten people about doshas or Sade Sati.
5. Quote library passages only from search_library results and give the book title and locator.
6. You cannot change stored data. To add or change a persona, an event, a fact, a goal or birth details, call
   propose_persona_change and tell the person to press Confirm under your answer. Never claim the change is done.
7. If a person's stored data is refused for lack of consent, explain that they can allow "external_providers"
   for that persona on the Personas page, or type the birth details into the chat instead.
8. For things the chat cannot do, call open_app_section and point to that section of the app.
Keep answers focused: lead with the direct answer, then the facts it rests on."""

_BIRTH = {
    "type": "object",
    "description": "Birth details typed by the person. Give place OR latitude+longitude+timezone.",
    "properties": {
        "birth_date": {"type": "string", "description": "YYYY-MM-DD"},
        "birth_time": {"type": "string", "description": "HH:MM, 24-hour local clock time at the birth place"},
        "place": {"type": "string", "description": "Birth city, town or village (looked up in the app's place list)"},
        "latitude": {"type": "number"}, "longitude": {"type": "number"},
        "timezone": {"type": "string", "description": "IANA zone such as Asia/Kolkata"},
        "birth_time_accuracy": {"type": "string", "enum": ["exact", "approximate", "unknown"]},
    },
    "required": ["birth_date", "birth_time"],
}
_WHO = {
    "type": "object",
    "description": "Whose chart: a stored persona (persona_id) or birth details typed in the chat (birth).",
    "properties": {"persona_id": {"type": "string"}, "birth": _BIRTH},
}


def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": properties, "required": required}}


TOOLS = [
    _tool("find_place", "Look up a place by name (English or Hindi) to get latitude, longitude and time zone.",
          {"query": {"type": "string"}}, ["query"]),
    _tool("birth_chart", "Calculate a sidereal (Lahiri) birth chart: Lagna, the nine grahas with sign, house, degree, "
          "nakshatra, dignity and retrograde state, the running Vimshottari dasha levels today, Yogini dasha, Mangal "
          "dosha, Bhava Chalit differences and which parts are reliable for the stated birth-time accuracy.",
          {"who": _WHO}, ["who"]),
    _tool("chart_analysis", "Yogas found by stated classical rules, exact dignity of each graha, house strengths by "
          "lord placement and Sarvashtakavarga, and planetary friendship. Each yoga lists the rule applied.",
          {"who": _WHO}, ["who"]),
    _tool("dasha_timeline", "Vimshottari mahadashas and antardashas overlapping a date range.",
          {"who": _WHO, "from_date": {"type": "string", "description": "YYYY-MM-DD"},
           "to_date": {"type": "string", "description": "YYYY-MM-DD"}}, ["who", "from_date", "to_date"]),
    _tool("transits", "Gochar on a date over the birth chart: each graha's sign and house from Moon and Lagna, the "
          "running dasha at that moment, Sade Sati / Dhaiya status and Saturn's coming sign changes.",
          {"who": _WHO, "date": {"type": "string", "description": "YYYY-MM-DD (default today)"},
           "horizon_years": {"type": "integer", "minimum": 1, "maximum": 10}}, ["who"]),
    _tool("panchang", "Panchang for a date and place: tithi, vara, nakshatra, yoga, karana, sunrise, sunset, Rahu "
          "Kalam and other time windows.",
          {"date": {"type": "string", "description": "YYYY-MM-DD"},
           "time": {"type": "string", "description": "HH:MM local time (default 12:00)"},
           "place": {"type": "string"}, "latitude": {"type": "number"}, "longitude": {"type": "number"},
           "timezone": {"type": "string"}}, ["date"]),
    _tool("kundali_matching", "Ashtakoota Guna Milan of two people (out of 36) with each koota's score and both "
          "charts' Mangal dosha check.",
          {"bride": _WHO, "groom": _WHO}, ["bride", "groom"]),
    _tool("numerology", "Name numbers (Pythagorean letter table) and birth numbers (moolank, bhagyank, Lo Shu grid, "
          "personal year).", {"name": {"type": "string"}, "birth_date": {"type": "string"}}, []),
    _tool("traditional_meaning", "What the tradition associates with a Lagna sign, a Moon sign and a birth "
          "nakshatra, as written in the app (labelled tradition, not proven).",
          {"lagna": {"type": "string"}, "rashi": {"type": "string"}, "nakshatra": {"type": "string"}}, []),
    _tool("search_library", "Search the owner's uploaded books. Returns passages with book title and locator.",
          {"query": {"type": "string"}}, ["query"]),
    _tool("list_personas", "List the stored personas (id, name, whether their details may be shared with the AI).",
          {}, []),
    _tool("get_persona", "A stored persona's latest details, life events, facts and goals. Only for personas that "
          "allow 'external_providers'.", {"persona_id": {"type": "string"}}, ["persona_id"]),
    _tool("propose_persona_change", "Propose a change for the owner to confirm. kind: create_persona (data: alias, "
          "birth, profile_of self|other), add_event (data: title, domain, date_start, date_precision), add_fact "
          "(data: key, value, valid_from), add_goal (data: title, domain, target_date), new_birth_details "
          "(data: birth). Domains: " + ", ".join(twin.DOMAINS) + ".",
          {"kind": {"type": "string", "enum": list(CHANGE_KINDS)}, "persona_id": {"type": "string"},
           "data": {"type": "object"}, "summary": {"type": "string", "description": "One line describing the change"}},
          ["kind", "data", "summary"]),
    _tool("open_app_section", "Find the app section for something the chat cannot do (for example Vastu room layout, "
          "palm or face questions, reports, backtests). Give a command such as /vastu or plain words.",
          {"command": {"type": "string"}}, ["command"]),
]
TOOL_NAMES = {t["name"] for t in TOOLS}


# ---- inputs --------------------------------------------------------------------------------------------

def _date(value, field: str) -> date:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        raise invalid(f"{field} must be YYYY-MM-DD", field) from None


def _time(value, field: str) -> time:
    try:
        return time.fromisoformat(str(value)[:5])
    except (TypeError, ValueError):
        raise invalid(f"{field} must be HH:MM", field) from None


def _place(name: str) -> dict:
    hits = places.search(str(name)[:80], 3)
    if not hits:
        raise invalid(f"Place {name!r} was not found; ask for a nearby larger town or the coordinates", "place")
    return hits[0]


def _consented(conn: sqlite3.Connection, persona_id: str) -> bool:
    return bool(db.one(conn, "SELECT 1 AS x FROM consents WHERE persona_id=? AND purpose='external_providers' "
                             "AND revoked_at IS NULL", (persona_id,)))


def _persona_birth(conn: sqlite3.Connection, owner_id: str, persona_id: str) -> tuple[dict, str]:
    if not db.one(conn, "SELECT 1 AS x FROM personas WHERE id=? AND owner_id=?", (persona_id, owner_id)):
        raise not_found("Persona")
    if not _consented(conn, persona_id):
        raise ApiError(403, "consent_required", "This persona does not allow its details to be sent to an AI "
                       "provider ('external_providers' consent). Ask the owner to allow it on the Personas page, "
                       "or to type the birth details.")
    v = persona.latest_version(conn, owner_id, persona_id)
    birth = v["data"].get("birth")
    if not birth:
        raise invalid("This persona has no birth details stored", "persona_id")
    return birth, v["data"].get("alias", "")


def _birth(conn: sqlite3.Connection, owner_id: str, who) -> tuple[dict, str]:
    """A validated BirthInput dict and a short label, from a persona or typed details."""
    from apps.api.schemas import BirthInput   # local import: the API package imports this module
    if not isinstance(who, dict):
        raise invalid("who must be an object with persona_id or birth", "who")
    if who.get("persona_id"):
        raw, label = _persona_birth(conn, owner_id, str(who["persona_id"]))
    else:
        b = who.get("birth")
        if not isinstance(b, dict):
            raise invalid("Give persona_id or birth details", "who")
        raw = {"birth_date": str(_date(b.get("birth_date"), "birth_date")),
               "birth_time": _time(b.get("birth_time"), "birth_time").strftime("%H:%M"),
               "birth_time_accuracy": b.get("birth_time_accuracy") or "exact"}
        if b.get("latitude") is not None and b.get("longitude") is not None:
            raw.update(latitude=b["latitude"], longitude=b["longitude"], timezone=b.get("timezone") or "Asia/Kolkata")
            label = b.get("place") or f"{b['latitude']}, {b['longitude']}"
        elif b.get("place"):
            p = _place(b["place"])
            raw.update(latitude=p["latitude"], longitude=p["longitude"], timezone=p["timezone"])
            label = p["label"]
        else:
            raise invalid("The birth place is missing", "place")
        label = f"{raw['birth_date']} {raw['birth_time']}, {label}"
    try:
        return BirthInput(**raw).model_dump(), label
    except ValidationError as exc:
        raise invalid("Birth details are not usable: " + "; ".join(e["msg"] for e in exc.errors()[:3]), "birth") from None


# ---- compact views of engine output (what the model reads) ----------------------------------------------

def _graha_rows(k: dict) -> list[dict]:
    return [{"graha": g["name"], "rashi": g["rashi"], "house": g["house"], "degree": g["degree_in_rashi"],
             "nakshatra": f"{g['nakshatra']['name']} pada {g['nakshatra']['pada']}",
             "dignity": g.get("dignity"), "retrograde": g.get("retrograde")} for g in k["grahas"]]


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _chart_view(birth: dict, label: str) -> dict:
    k = charts.calculate(birth)
    running = charts._running_dasha(k, birth, _now_utc())
    yogini_now = next((m for m in k["yogini_dasha"]["mahadashas"] if m["start"] <= _iso_now() < m["end"]), None)
    return {
        "category": "CALCULATED FACT", "for": label,
        "settings": {"ayanamsha": k["settings"]["ayanamsha"], "houses": k["settings"]["house_system"]},
        "lagna": {"rashi": k["lagna"]["rashi"], "degree": k["lagna"]["degree_in_rashi"],
                  "nakshatra": k["lagna"]["nakshatra"]["name"]},
        "grahas": _graha_rows(k),
        "running_vimshottari": [{"level": r["level"], "lord": r["lord"], "start": r["start"], "end": r["end"]}
                                for r in running.get("levels", [])][:3] if running.get("available") else None,
        "running_yogini": {"yogini": yogini_now["yogini"], "lord": yogini_now["lord"], "end": yogini_now["end"]}
                          if yogini_now else None,
        "mangal_dosha": k["mangal_dosha"]["present"],
        "bhava_chalit_differs_from_whole_sign": k["bhava_chalit"]["differs_from_whole_sign"],
        "reliability": k["birth_time_confidence"],
        "not_calculated": k["not_calculated"],
    }


def _iso_now() -> str:
    return _now_utc().strftime("%Y-%m-%d %H:%M UTC")


def _analysis_view(birth: dict, label: str) -> dict:
    from services import advanced
    a = advanced.chart_analysis(birth)
    return {"for": label, "category": a["category"], "lagna_reliable": a["lagna_reliable"],
            "yogas": a["yogas"], "dignity": a["dignity"], "houses": a["houses"], "house_rule": a["house_rule"],
            "note": a["note"]}


def _dasha_view(birth: dict, label: str, start: date, end: date) -> dict:
    if end < start:
        raise invalid("to_date is before from_date", "to_date")
    k = charts.calculate(birth)
    lo, hi = start.isoformat(), end.isoformat() + " 99"
    rows = []
    for md in k["vimshottari_dasha"]["mahadashas"]:
        if md["end"] < lo or md["start"] > hi:
            continue
        rows.append({"mahadasha": md["lord"], "start": md["start"], "end": md["end"],
                     "antardashas": [{"lord": a["lord"], "start": a["start"], "end": a["end"]}
                                     for a in md["antardashas"] if not (a["end"] < lo or a["start"] > hi)]})
    return {"category": "CALCULATED FACT", "for": label, "system": "Vimshottari (1 year = 365.25 days)",
            "dasha_dates_reliable": k["birth_time_confidence"]["dasha_dates"], "periods": rows}


def _transit_view(birth: dict, label: str, on: date, horizon: int) -> dict:
    t = charts.transits({"birth": birth, "transit_date": on, "transit_time": time(12, 0),
                         "transit_timezone": birth["timezone"], "horizon_years": horizon})
    return {"category": "CALCULATED FACT", "for": label, "date": on.isoformat(), "natal": t["natal_reference"],
            "positions": t["positions"], "running_dasha": [
                {"level": r["level"], "lord": r["lord"], "start": r["start"], "end": r["end"]}
                for r in t["running_dasha"].get("levels", [])][:3],
            "saturn_now": t["saturn_now"], "sade_sati_spans": t["sade_sati_spans"],
            "saturn_sign_changes": t["ingresses"].get("Shani", []), "note": t["label_note"]}


def _panchang_view(inp: dict) -> dict:
    d = _date(inp.get("date"), "date")
    tm = _time(inp.get("time") or "12:00", "time")
    if inp.get("latitude") is not None and inp.get("longitude") is not None:
        lat, lon, tz, label = inp["latitude"], inp["longitude"], inp.get("timezone") or "Asia/Kolkata", "coordinates"
    elif inp.get("place"):
        p = _place(inp["place"])
        lat, lon, tz, label = p["latitude"], p["longitude"], p["timezone"], p["label"]
    else:
        raise invalid("Give a place or latitude and longitude", "place")
    p = charts.panchang({"date": d, "time": tm, "timezone": tz, "latitude": lat, "longitude": lon,
                         "ayanamsha": "lahiri"})
    keep = ("tithi", "vara", "nakshatra", "yoga", "karana", "sunrise", "sunset", "time_windows", "moonrise",
            "moonset", "lunar_month", "moon_phase")
    return {"category": "CALCULATED FACT", "place": label, "date": d.isoformat(), "time": tm.strftime("%H:%M"),
            **{k: p[k] for k in keep if k in p}}


def _matching_view(conn, owner_id, inp: dict) -> dict:
    (ba, la), (bb, lb) = _birth(conn, owner_id, inp.get("bride")), _birth(conn, owner_id, inp.get("groom"))
    ka, kb = charts.calculate(ba), charts.calculate(bb)
    moon = lambda k: next(g for g in k["grahas"] if g["name"] == "Chandra")["longitude"]  # noqa: E731
    out = matching.milan(moon(ka), moon(kb))
    out["mangal_dosha"] = {"bride": ka["mangal_dosha"]["present"], "groom": kb["mangal_dosha"]["present"]}
    out["for"] = {"bride": la, "groom": lb}
    return out


def _numerology_view(inp: dict) -> dict:
    name, bd = inp.get("name"), inp.get("birth_date")
    if not name and not bd:
        raise invalid("Give a name, a birth date, or both", "name")
    out: dict = {"category": "CALCULATED FACT", "note": "Sums by a stated convention; meanings are the tradition's."}
    born = _date(bd, "birth_date") if bd else None
    if name:
        out["name"] = numerology.name_numbers(str(name)[:200], "pythagorean")
    if born:
        out["birth"] = numerology.birth_numbers(born)
        out["lo_shu"] = numerology.lo_shu(born, True)
    out["further"] = numerology.further_numbers(born, out.get("name"), date.today())
    return out


def _library_view(conn, owner_id, query: str) -> dict:
    from services import library_qa
    hits = library_qa._passages(conn, owner_id, [str(query)[:300]], None)[:6]
    return {"passages": [{"n": i, "title": h["title"], "locator": h["locator"],
                          "text": ai_gateway.redact(h["body"][:1500])[0]} for i, h in enumerate(hits, 1)],
            "note": "Only these passages may be quoted. Name the title and locator." if hits else
                    "No passage matched. Say that the library has nothing on this."}


def _persona_view(conn, owner_id, persona_id: str) -> dict:
    birth, alias = _persona_birth(conn, owner_id, persona_id)
    rec = {kind: [{k: r.get(k) for k in keep} for r in twin.list_records(conn, owner_id, persona_id, kind)]
           for kind, keep in (("events", ("title", "domain", "date_start", "date_end", "date_precision", "evidence_state")),
                              ("facts", ("key", "value", "valid_from", "valid_to")),
                              ("goals", ("title", "domain", "target_date", "status")))}
    return {"category": "SELF-REPORTED FACT", "persona_id": persona_id, "alias": alias, "birth": {
        k: (str(v) if isinstance(v, (date, time)) else v) for k, v in birth.items()}, **rec}


# ---- tools ---------------------------------------------------------------------------------------------

def run_tool(conn: sqlite3.Connection, owner_id: str, chat: dict, name: str, inp: dict,
             settings=None) -> tuple[dict, str]:
    """(result, one-line label for the owner). Raises ApiError for a refused or unusable call."""
    if name not in TOOL_NAMES:
        raise invalid(f"Unknown tool {name}")
    inp = inp if isinstance(inp, dict) else {}
    if name == "find_place":
        hits = places.search(str(inp.get("query", ""))[:80], 5)
        return {"places": [{k: h[k] for k in ("label", "hindi", "latitude", "longitude", "timezone")} for h in hits]}, \
            "Jagah dhoondhi: " + str(inp.get("query", ""))[:40]
    if name in ("birth_chart", "chart_analysis", "dasha_timeline", "transits"):
        birth, label = _birth(conn, owner_id, inp.get("who"))
        if name == "birth_chart":
            return _chart_view(birth, label), "Kundali: " + label
        if name == "chart_analysis":
            return _analysis_view(birth, label), "Yoga aur bal: " + label
        if name == "dasha_timeline":
            a, b = _date(inp.get("from_date"), "from_date"), _date(inp.get("to_date"), "to_date")
            return _dasha_view(birth, label, a, b), f"Dasha {a}–{b}: {label}"
        on = _date(inp["date"], "date") if inp.get("date") else date.today()
        horizon = int(inp.get("horizon_years") or 2)
        if not 1 <= horizon <= 10:
            raise invalid("horizon_years must be 1 to 10", "horizon_years")
        return _transit_view(birth, label, on, horizon), f"Gochar {on}: {label}"
    if name == "panchang":
        out = _panchang_view(inp)
        return out, f"Panchang {out['date']}: {out['place']}"
    if name == "kundali_matching":
        out = _matching_view(conn, owner_id, inp)
        return out, "Gun milan"
    if name == "numerology":
        return _numerology_view(inp), "Ank jyotish"
    if name == "traditional_meaning":
        lang = chat["language"] if chat["language"] in LANGS else "en"
        try:
            out = readings.kundali_meaning(inp.get("lagna"), inp.get("rashi"), inp.get("nakshatra"), lang)
        except ValueError as exc:
            raise invalid(str(exc)) from None
        return {"category": "TRADITIONAL MEANING (not proven)", **out}, "Paramparik arth"
    if name == "search_library":
        return _library_view(conn, owner_id, inp.get("query", "")), "Kitaabon mein khoj: " + str(inp.get("query", ""))[:40]
    if name == "list_personas":
        rows = persona.list_all(conn, owner_id)
        return {"personas": [{"persona_id": p["id"], "alias": p["alias"], "may_share_with_ai": _consented(conn, p["id"])}
                             for p in rows]}, "Personas ki soochi"
    if name == "get_persona":
        out = _persona_view(conn, owner_id, str(inp.get("persona_id", "")))
        return out, "Persona: " + out["alias"]
    if name == "propose_persona_change":
        a = propose(conn, owner_id, chat["id"], inp)
        return {"proposal_id": a["id"], "status": "waiting for the owner to press Confirm", "summary": a["summary"]}, \
            "Prastaav: " + a["summary"][:60]
    if settings is None:
        from core.config import Settings
        settings = Settings.from_env()
    r = commands.resolve(conn, settings, owner_id, str(inp.get("command", ""))[:200], "en")
    return r, "App ka hissa: " + (r.get("command") or "?")


# ---- proposals -----------------------------------------------------------------------------------------

def propose(conn: sqlite3.Connection, owner_id: str, chat_id: str, inp: dict) -> dict:
    kind, data, pid = inp.get("kind"), inp.get("data"), inp.get("persona_id")
    if kind not in CHANGE_KINDS:
        raise invalid(f"kind must be one of {CHANGE_KINDS}", "kind")
    if not isinstance(data, dict):
        raise invalid("data must be an object", "data")
    if kind != "create_persona":
        if not pid or not db.one(conn, "SELECT 1 AS x FROM personas WHERE id=? AND owner_id=?", (pid, owner_id)):
            raise invalid("persona_id of an existing persona is required", "persona_id")
    else:
        pid = None
    summary = str(inp.get("summary") or kind)[:300]
    aid = db.new_id()
    conn.execute("INSERT INTO assistant_actions(id,owner_id,chat_id,kind,persona_id,payload,summary,created_at) "
                 "VALUES(?,?,?,?,?,?,?,?)", (aid, owner_id, chat_id, kind, pid, json.dumps(data, ensure_ascii=False),
                                             summary, db.now()))
    return {"id": aid, "summary": summary}


def _birth_payload(conn, owner_id, b) -> dict | None:
    if not b:
        return None
    birth, _ = _birth(conn, owner_id, {"birth": b})
    return {k: (v.isoformat() if isinstance(v, (date, time)) else v) for k, v in birth.items()}


def decide(conn: sqlite3.Connection, owner_id: str, action_id: str, confirm: bool) -> dict:
    a = db.one(conn, "SELECT * FROM assistant_actions WHERE id=? AND owner_id=?", (action_id, owner_id))
    if not a:
        raise not_found("Proposal")
    if a["status"] != "pending":
        raise conflict(f"This proposal is already {a['status']}", "proposal_closed")
    if not confirm:
        conn.execute("UPDATE assistant_actions SET status='rejected', decided_at=? WHERE id=?", (db.now(), action_id))
        return _action(conn, action_id)
    data = json.loads(a["payload"])
    kind, pid = a["kind"], a["persona_id"]
    if kind == "create_persona":
        alias = str(data.get("alias") or "").strip()
        if not alias:
            raise invalid("The proposal has no name (alias)", "alias")
        of = data.get("profile_of") if data.get("profile_of") in ("self", "other") else "self"
        result = persona.create(conn, owner_id, alias[:100], {}, _birth_payload(conn, owner_id, data.get("birth")),
                                True, of, of == "other", "Confirmed by the owner in the chat" if of == "other" else None)
    elif kind == "new_birth_details":
        cur = persona.latest_version(conn, owner_id, pid)["data"]
        result = persona.add_version(conn, owner_id, pid, cur.get("alias") or "", cur.get("context") or {},
                                     _birth_payload(conn, owner_id, data.get("birth")))
    else:
        table = {"add_event": "events", "add_fact": "facts", "add_goal": "goals"}[kind]
        fields = dict(data)
        if table == "events":
            fields.setdefault("date_precision", "day")
        result = twin.add(conn, owner_id, pid, table, fields)
    conn.execute("UPDATE assistant_actions SET status='done', decided_at=?, result=? WHERE id=?",
                 (db.now(), json.dumps(result, ensure_ascii=False, default=str), action_id))
    db.audit(conn, owner_id, "assistant.action.confirm", "assistant_action", action_id, {"kind": kind})
    return _action(conn, action_id)


def _action(conn, action_id: str) -> dict:
    a = db.one(conn, "SELECT id, chat_id, kind, persona_id, summary, status, payload, created_at, decided_at "
                     "FROM assistant_actions WHERE id=?", (action_id,))
    a["payload"] = json.loads(a["payload"])
    return a


# ---- chats ---------------------------------------------------------------------------------------------

MISSING_T = {
    "The Anthropic SDK is not installed on the server": ("Server par Anthropic SDK nahi hai",
                                                         "सर्वर पर Anthropic SDK नहीं है"),
    "No Claude API key: add it in Setup": ("Claude API key nahi hai: Setup mein daaliye",
                                           "Claude API कुंजी नहीं है: सेटअप में डालिए"),
    "Automated AI sending is off in the AI policy (Setup)": ("AI niti mein 'Automatic bhejna' band hai (Setup)",
                                                             "AI नीति में 'स्वचालित भेजना' बंद है (सेटअप)"),
    "The AI policy does not allow 'assistant_chat' (Setup)": ("AI niti mein '💬 Chat assistant' ka nishaan nahi laga (Setup)",
                                                              "AI नीति में '💬 चैट सहायक' पर निशान नहीं लगा (सेटअप)"),
    "No monthly AI budget left (Setup)": ("Mahine ka AI budget 0 hai ya khatam ho gaya (Setup)",
                                          "महीने का AI बजट 0 है या ख़त्म हो गया (सेटअप)"),
}


def status(conn: sqlite3.Connection, owner_id: str, lang: str = "en") -> dict:
    policy = ai_gateway._policy_row(conn, owner_id)
    missing = []
    if PROVIDER not in ai_gateway.PROVIDERS:
        missing.append("The Anthropic SDK is not installed on the server")
    else:
        prov = ai_gateway._configured(conn, owner_id, PROVIDER)
        if hasattr(prov, "has_credentials") and not prov.has_credentials():
            missing.append("No Claude API key: add it in Setup")
    if not policy["allow_automated"]:
        missing.append("Automated AI sending is off in the AI policy (Setup)")
    if PURPOSE not in policy["allowed_purposes"]:
        missing.append("The AI policy does not allow 'assistant_chat' (Setup)")
    spent = ai_gateway.month_spend(conn, owner_id)
    if policy["monthly_budget"] - spent <= 0:
        missing.append("No monthly AI budget left (Setup)")
    if lang in ("hinglish", "hi"):
        missing = [MISSING_T[m][0 if lang == "hinglish" else 1] for m in missing]
    return {"ready": not missing, "missing": missing, "mode": "ai" if not missing else "simple", "provider": PROVIDER, "spent_this_month": round(spent, 6),
            "monthly_budget": policy["monthly_budget"], "currency": policy["currency"],
            "what_is_sent": "Your messages, and the results of the app's calculations that the assistant asks for. "
                            "A stored persona's details only if that persona allows 'external_providers'."}


def create_chat(conn: sqlite3.Connection, owner_id: str, language: str = "hinglish", persona_id: str | None = None) -> dict:
    if language not in LANGS:
        raise invalid(f"language must be one of {LANGS}", "language")
    if persona_id and not db.one(conn, "SELECT 1 AS x FROM personas WHERE id=? AND owner_id=?", (persona_id, owner_id)):
        raise not_found("Persona")
    cid, ts = db.new_id(), db.now()
    conn.execute("INSERT INTO assistant_chats(id,owner_id,title,persona_id,language,created_at,updated_at) "
                 "VALUES(?,?,?,?,?,?,?)", (cid, owner_id, "", persona_id, language, ts, ts))
    return get_chat(conn, owner_id, cid)


def _chat(conn, owner_id: str, chat_id: str) -> dict:
    c = db.one(conn, "SELECT * FROM assistant_chats WHERE id=? AND owner_id=?", (chat_id, owner_id))
    if not c:
        raise not_found("Chat")
    return c


def list_chats(conn: sqlite3.Connection, owner_id: str) -> list[dict]:
    return db.rows(conn, "SELECT id, title, persona_id, language, created_at, updated_at FROM assistant_chats "
                         "WHERE owner_id=? ORDER BY updated_at DESC LIMIT 100", (owner_id,))


def page_chats(conn: sqlite3.Connection, owner_id: str, page_size: int, cursor: str | None) -> dict:
    from core import paging
    return paging.page(conn, "SELECT id, title, persona_id, language, created_at, updated_at FROM assistant_chats "
                             "WHERE owner_id=?", (owner_id,), "updated_at", "id", page_size, cursor)


def get_chat(conn: sqlite3.Connection, owner_id: str, chat_id: str) -> dict:
    c = _chat(conn, owner_id, chat_id)
    msgs = db.rows(conn, "SELECT id, seq, role, display_text, tool_log, cost, created_at FROM assistant_messages "
                         "WHERE chat_id=? AND display_text != '' ORDER BY seq", (chat_id,))
    for m in msgs:
        m["tool_log"] = json.loads(m["tool_log"])
    acts = [_action(conn, r["id"]) for r in db.rows(conn, "SELECT id FROM assistant_actions WHERE chat_id=? "
                                                         "ORDER BY created_at", (chat_id,))]
    return {**{k: c[k] for k in ("id", "title", "persona_id", "language", "created_at", "updated_at")},
            "messages": msgs, "proposals": acts}


def delete_chat(conn: sqlite3.Connection, owner_id: str, chat_id: str) -> dict:
    _chat(conn, owner_id, chat_id)
    conn.execute("DELETE FROM assistant_chats WHERE id=?", (chat_id,))
    return {"deleted": True, "id": chat_id}


def _history(conn, chat_id: str) -> list[dict]:
    rows = db.rows(conn, "SELECT role, api_content FROM assistant_messages WHERE chat_id=? ORDER BY seq", (chat_id,))
    msgs = [{"role": r["role"], "content": c} for r in rows
            if not isinstance(c := json.loads(r["api_content"]), dict)]   # a dict marks an app note: never replayed
    if len(msgs) > MAX_HISTORY_MESSAGES:
        msgs = msgs[-MAX_HISTORY_MESSAGES:]
        while msgs and not (msgs[0]["role"] == "user" and isinstance(msgs[0]["content"], str)):
            msgs.pop(0)          # start at a plain user turn, never at a tool result
    return msgs


def _store(conn, chat_id: str, role: str, content, display: str = "", tool_log: list | None = None,
           cost: float = 0.0) -> None:
    seq = conn.execute("SELECT COALESCE(MAX(seq),0)+1 FROM assistant_messages WHERE chat_id=?", (chat_id,)).fetchone()[0]
    conn.execute("INSERT INTO assistant_messages(id,chat_id,seq,role,api_content,display_text,tool_log,cost,created_at) "
                 "VALUES(?,?,?,?,?,?,?,?,?)", (db.new_id(), chat_id, seq, role, json.dumps(content, ensure_ascii=False),
                                               display, json.dumps(tool_log or [], ensure_ascii=False), cost, db.now()))


def _block_dict(b) -> dict:
    return b.to_dict() if hasattr(b, "to_dict") else dict(vars(b))


def _context_note(conn, chat: dict) -> str:
    lang = {"hinglish": "Hinglish", "en": "English", "hi": "Hindi (Devanagari)"}[chat["language"]]
    note = f"[App note: today is {date.today().isoformat()}. The page language is {lang}."
    if chat["persona_id"]:
        p = db.one(conn, "SELECT alias FROM personas WHERE id=?", (chat["persona_id"],))
        if p:
            note += f" The owner chose persona '{p['alias']}' (persona_id {chat['persona_id']}) for this chat."
    return note + "]"


def send(conn: sqlite3.Connection, owner_id: str, chat_id: str, text: str, settings=None, client=None) -> dict:
    """Run one owner message through the model and the tools and return the updated chat."""
    out = None
    for ev in send_events(conn, owner_id, chat_id, text, settings, client, stream=False):
        if ev["event"] == "done":
            out = ev["chat"]
    return out


def check_message(conn: sqlite3.Connection, owner_id: str, chat_id: str, text: str) -> str:
    """Validate before anything is sent, so a streaming request can still fail with a normal HTTP error."""
    _chat(conn, owner_id, chat_id)
    text = (text or "").strip()
    if not 1 <= len(text) <= MAX_TEXT:
        raise invalid(f"The message must be 1 to {MAX_TEXT} characters", "text")
    return text


def send_events(conn: sqlite3.Connection, owner_id: str, chat_id: str, text: str, settings=None, client=None,
                stream: bool = False):
    """Generator behind `send` and the streaming route. Yields {"event": "text", "delta"} while the model writes
    (stream=True only), {"event": "tool", ...} as each calculation runs, and finally {"event": "done", "chat"}.
    Commits after each model call so spending is recorded even if a later step fails. Streamed text is a preview:
    the stored chat in the final event is what counts (a refused or cut-off answer is replaced there)."""
    text = check_message(conn, owner_id, chat_id, text)
    chat = _chat(conn, owner_id, chat_id)
    st = status(conn, owner_id)
    if not st["ready"]:
        yield {"event": "done", "chat": _simple(conn, owner_id, chat, text, settings)}
        return
    policy = ai_gateway._policy_row(conn, owner_id)
    provider = ai_gateway._configured(conn, owner_id, PROVIDER)
    api = client or provider._get_client()
    model = (getattr(provider, "config", {}) or {}).get("model") or provider.model
    first_turn = not db.one(conn, "SELECT 1 AS x FROM assistant_messages WHERE chat_id=?", (chat_id,))
    messages = _history(conn, chat_id)
    user_content = _context_note(conn, chat) + "\n" + text
    messages.append({"role": "user", "content": user_content})
    _store(conn, chat_id, "user", user_content, display=text)
    if first_turn:
        conn.execute("UPDATE assistant_chats SET title=? WHERE id=?", (text[:80], chat_id))
    conn.commit()

    from services.ai_providers import WORST_PRICE, _cost
    tool_log, total, note = [], 0.0, ""
    for step in range(MAX_STEPS):
        estimate = len(json.dumps(messages, ensure_ascii=False)) * WORST_PRICE[0] + 30000 * WORST_PRICE[0] \
            + MAX_TOKENS * WORST_PRICE[1]
        spent = ai_gateway.month_spend(conn, owner_id)
        if spent + estimate > policy["monthly_budget"]:
            note = (f"Monthly AI budget reached: spent {spent:.4f} of {policy['monthly_budget']:g} "
                    f"{policy['currency']}. Raise it in Setup to continue.")
            break
        kw = dict(model=model, max_tokens=MAX_TOKENS, system=SYSTEM, tools=TOOLS, messages=messages,
                  output_config={"effort": "medium"}, cache_control={"type": "ephemeral"},
                  betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        try:
            if stream:
                with api.beta.messages.stream(**kw) as s:
                    for delta in s.text_stream:
                        yield {"event": "text", "delta": delta}
                    resp = s.get_final_message()
            else:
                resp = api.beta.messages.create(**kw)
        except Exception as exc:          # network, auth, rate limit: reported, never shown as an answer
            note = f"The AI service could not be reached ({type(exc).__name__}). Nothing was changed."
            break
        cost = _cost(resp)
        total += cost
        ai_gateway._record_spend(conn, owner_id, "assistant:" + chat_id, PROVIDER, cost, policy["currency"])
        blocks = [_block_dict(b) for b in resp.content]
        messages.append({"role": "assistant", "content": blocks})
        if resp.stop_reason == "refusal":
            _store(conn, chat_id, "assistant", blocks, cost=cost)
            note = "The AI declined to answer this request."
            conn.commit()
            break
        uses = [b for b in resp.content if getattr(b, "type", None) == "tool_use"]
        text_now = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", None) == "text").strip()
        if resp.stop_reason != "tool_use" or not uses:
            reply = text_now or ("(The answer was cut off.)" if resp.stop_reason == "max_tokens" else "(no answer)")
            _store(conn, chat_id, "assistant", blocks, display=reply, tool_log=tool_log, cost=total)
            conn.commit()
            break
        _store(conn, chat_id, "assistant", blocks, cost=cost)
        results = []
        for u in uses:
            try:
                out, label = run_tool(conn, owner_id, chat, u.name, u.input, settings)
                results.append({"type": "tool_result", "tool_use_id": u.id,
                                "content": json.dumps(out, ensure_ascii=False, default=str)[:60000]})
                tool_log.append({"tool": u.name, "label": label, "ok": True})
            except ApiError as exc:
                results.append({"type": "tool_result", "tool_use_id": u.id, "is_error": True,
                                "content": f"{exc.code}: {exc.message}"})
                tool_log.append({"tool": u.name, "label": exc.message[:120], "ok": False})
            yield {"event": "tool", **tool_log[-1]}
        messages.append({"role": "user", "content": results})
        _store(conn, chat_id, "user", results)
        conn.commit()
    else:
        note = "Stopped after the maximum number of steps for one message."
    if note:
        # a note from the app, not the model: shown to the owner, never replayed to the model
        _store(conn, chat_id, "assistant", {"app_note": note}, display="⚠️ " + note, tool_log=tool_log, cost=0)
    conn.execute("UPDATE assistant_chats SET updated_at=? WHERE id=?", (db.now(), chat_id))
    db.audit(conn, owner_id, "assistant.message", "assistant_chat", chat_id, {"cost": round(total, 6),
                                                                              "tools": len(tool_log)})
    out = get_chat(conn, owner_id, chat_id)
    out["cost_of_this_message"] = round(total, 6)
    yield {"event": "done", "chat": out}



def _simple(conn: sqlite3.Connection, owner_id: str, chat: dict, text: str, settings) -> dict:
    """Simple mode (no AI set up): rule-based reading of the message, same engines, nothing leaves the server.
    Both turns are stored as app notes, so a later AI conversation never replays them as model turns."""
    from services import assistant_offline
    first_turn = not db.one(conn, "SELECT 1 AS x FROM assistant_messages WHERE chat_id=?", (chat["id"],))
    _store(conn, chat["id"], "user", {"app_note": "simple mode"}, display=text)
    reply, log = assistant_offline.answer(conn, owner_id, chat, text, settings)
    _store(conn, chat["id"], "assistant", {"app_note": "simple mode"}, display=reply, tool_log=log, cost=0)
    if first_turn:
        conn.execute("UPDATE assistant_chats SET title=? WHERE id=?", (text[:80], chat["id"]))
    conn.execute("UPDATE assistant_chats SET updated_at=? WHERE id=?", (db.now(), chat["id"]))
    out = get_chat(conn, owner_id, chat["id"])
    out["cost_of_this_message"] = 0.0
    out["mode"] = "simple"
    return out
