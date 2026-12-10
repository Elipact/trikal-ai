""""Meri Report": one combined, plain-language report from whatever the person chooses to give.

Every input is optional. Each part of the report says which inputs it used and what kind of
statement it is:
- CALCULATED: astronomy and arithmetic (positions, dasha dates, numbers). Reproducible.
- TRADITION: what Jyotish, numerology, Vastu or Ratna Shastra associate with a calculated value.
  Reported as the tradition's view, not as a forecast.
- SELF-REPORT: what the person said (Big Five answers, goals, past events).
- EVIDENCE: research-backed advice (habit planning, cognitive biases).

The "future" part lists the periods the tradition uses (Vimshottari dasha and Saturn's transit from
the Moon) with their dates, and what the tradition associates with each period's lord. It does not
say that any event will happen. Nothing here uses AI or costs money. Nothing is stored unless the
person saves a persona separately.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from astrology_engine import matching, numerology
from astronomy_engine import ephemeris, time_conversion
from core.errors import invalid
from services import charts, lal_kitab, psychology, ratna, vastu

SIGNIFIES = {g: v["signifies"] for g, v in lal_kitab.HABITS.items()}
WESTERN = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn",
           "Aquarius", "Pisces"]
GEM_OF = {g["graha"]: g for g in ratna.GEMS}
NUMBER_THEMES = {  # common numerology associations, reported as such
    1: "leadership, independence", 2: "cooperation, sensitivity", 3: "expression, creativity", 4: "order, hard work",
    5: "change, freedom", 6: "care, responsibility", 7: "reflection, study", 8: "ambition, material effort",
    9: "compassion, completion", 11: "intuition (master number)", 22: "large-scale building (master number)",
    33: "service and teaching (master number)"}
BIASES = [
    {"name": "Barnum (Forer) effect", "text": "General statements feel personal. Ask: would this fit most people?"},
    {"name": "Confirmation bias", "text": "We remember the hits and forget the misses. Write a prediction down before the date and check it after."},
    {"name": "Self-fulfilling prophecy", "text": "Expecting a bad period can make us act in ways that bring it about. Plans and habits are in your hands."},
]
WISDOM = ("Many traditions, Buddhist teaching among them, stress that everything changes (anicca) and that the present "
          "intention and action matter most. Use this report as a mirror for reflection, not as a fixed fate.")


def _fact(label: str, value, hint: str = "", kind: str = "CALCULATED") -> dict:
    return {"label": label, "value": value, "hint": hint, "kind": kind}


def _section(sid: str, icon: str, title: str, facts: list[dict], note: str = "", uses: list[str] | None = None) -> dict:
    return {"id": sid, "icon": icon, "title": title, "facts": facts, "note": note, "uses": uses or []}


def _utc_date(s: str) -> str:
    return s[:10]


def _western_sign(d: date, t: time | None, tz: str | None) -> dict:
    """Tropical Sun sign (the newspaper 'horoscope' sign). Without a time, both ends of the day are checked."""
    def sign_at(dt: datetime, zone: str) -> int:
        utc = time_conversion.local_to_utc_lenient(dt, zone)
        lon = ephemeris.tropical_longitude(time_conversion.julian_day_ut(utc), ephemeris.swe.SUN)[0]
        return int(lon // 30) % 12
    zone = tz or "UTC"
    if t is not None:
        s = sign_at(datetime.combine(d, t), zone)
        return {"sign": WESTERN[s], "cusp": False}
    a, b = sign_at(datetime.combine(d, time(0, 0)), zone), sign_at(datetime.combine(d, time(23, 59)), zone)
    return {"sign": WESTERN[a] if a == b else f"{WESTERN[a]} / {WESTERN[b]}", "cusp": a != b}


def build(inp: dict, today: date | None = None) -> dict:
    today = today or date.today()
    sections: list[dict] = []
    given = {
        "name": bool(inp.get("name")), "birth_date": bool(inp.get("birth_date")),
        "birth_time": bool(inp.get("birth_time")) and inp.get("birth_time_accuracy") != "unknown",
        "birth_place": inp.get("latitude") is not None and inp.get("longitude") is not None,
        "personality": bool(inp.get("big_five")), "home": bool(inp.get("home")), "past_events": bool(inp.get("past_events")),
        "goals": bool(inp.get("goals")), "partner": bool(inp.get("partner")),
    }
    natal = None
    bd: date | None = inp.get("birth_date")

    # ---- numbers --------------------------------------------------------------------------------------
    num_facts = []
    if bd:
        bn = numerology.birth_numbers(bd)
        lp, mk = bn["full_date_number"], bn["day_number"]
        num_facts += [_fact("Life Path (Bhagyank)", lp["single_digit"], " → ".join(map(str, lp["reduction_steps"]))),
                      _fact("Moolank", mk["single_digit"], " → ".join(map(str, mk["reduction_steps"]))),
                      _fact("Life Path theme", NUMBER_THEMES.get(lp["master_number_on_the_way"] or lp["single_digit"], ""),
                            "Common numerology association", "TRADITION")]
        ls = numerology.lo_shu(bd)
        num_facts.append(_fact("Lo Shu: missing numbers", ", ".join(map(str, ls["missing"])) or "none",
                               "Numbers absent from the birth-date grid"))
    if inp.get("name"):
        try:
            nn = numerology.name_numbers(inp["name"], inp.get("numerology_system") or "pythagorean")
            num_facts += [_fact("Name number (Destiny)", nn["all_letters"]["single_digit"], nn["system"]),
                          _fact("Soul Urge (vowels)", nn["vowels"]["single_digit"]),
                          _fact("Personality (consonants)", nn["consonants"]["single_digit"])]
        except ValueError:
            num_facts.append(_fact("Name number", "not calculated", "Only Latin letters A-Z are counted; write the name in English letters"))
    if num_facts:
        sections.append(_section("numbers", "🔢", "Numbers (Ank Jyotish)", num_facts,
                                 "Sums by a stated convention. Numerology has no agreed standard; the themes are common associations.",
                                 ["name", "birth_date"]))

    # ---- sun sign -------------------------------------------------------------------------------------------
    if bd:
        ws = _western_sign(bd, inp.get("birth_time") if given["birth_time"] else None, inp.get("timezone"))
        sections.append(_section("sun_sign", "☀️", "Western Sun sign (newspaper horoscope)", [
            _fact("Sun sign (tropical)", ws["sign"], "The Sun changed sign on this day; a birth time decides which" if ws["cusp"] else
                  "Used by Western astrology; Vedic astrology uses the sidereal zodiac, about 24 degrees apart")],
            "Western and Vedic signs differ for most people: both are shown, each by its own system.", ["birth_date"]))

    # ---- Kundali -----------------------------------------------------------------------------------------------
    birth = None
    if bd and given["birth_place"]:
        acc = inp.get("birth_time_accuracy") or ("exact" if inp.get("birth_time") else "unknown")
        birth = {"birth_date": bd, "birth_time": inp.get("birth_time") or time(12, 0), "timezone": inp.get("timezone") or "Asia/Kolkata",
                 "latitude": inp["latitude"], "longitude": inp["longitude"], "fold": None, "ayanamsha": inp.get("ayanamsha") or "lahiri",
                 "node_type": "mean", "birth_time_uncertainty_minutes": 0, "birth_time_accuracy": acc}
        natal = charts.calculate(birth)
        moon = next(g for g in natal["grahas"] if g["name"] == "Chandra")
        tc = natal["birth_time_confidence"]
        lagna_ok = tc["lagna"] == "reliable"
        strong = [f"{g['name']} ({g['dignity'].split(' ')[0]})" for g in natal["grahas"] if g["dignity"] and "debil" not in g["dignity"]]
        weak = [g["name"] for g in natal["grahas"] if g["dignity"] and "debil" in g["dignity"]]
        facts = [_fact("Lagna (rising sign)", natal["lagna"]["rashi"] if lagna_ok else "not certain",
                       "Needs an exact birth time" if not lagna_ok else "Sign rising in the east at birth"),
                 _fact("Moon sign (Rashi)", moon["rashi"] if tc["moon_sign"] == "reliable" else moon["rashi"] + " (may differ)"),
                 _fact("Birth star (Nakshatra)", f"{moon['nakshatra']['name']} pada {moon['nakshatra']['pada']}"
                       if tc["moon_nakshatra"] == "reliable" else moon["nakshatra"]["name"] + " (may differ)")]
        if strong:
            facts.append(_fact("Grahas in exaltation or own sign", ", ".join(strong), "The tradition counts these as strong", "TRADITION"))
        if weak:
            facts.append(_fact("Grahas in debilitation", ", ".join(weak), "The tradition counts these as weak", "TRADITION"))
        if lagna_ok:
            md = natal["mangal_dosha"]["present"]["north"]["lagna"]
            facts.append(_fact("Mangal Dosha (from Lagna)", "present" if md else "not present", "Cancellations not checked", "TRADITION"))
        sections.append(_section("kundali", "🪐", "Kundali (Vedic birth chart)", facts, tc["note"],
                                 ["birth_date", "birth_time", "birth_place"]))

        # ---- now and next ---------------------------------------------------------------------------------
        now = charts.running_dasha({"birth": birth, "at_date": today, "at_time": time(12, 0), "at_timezone": "UTC"})
        lv = {x["level"]: x for x in now["levels"]}
        tr = charts.transits({"birth": birth, "transit_date": today, "transit_time": time(12, 0), "transit_timezone": "UTC",
                              "horizon_years": 10})
        sat = tr["saturn_now"]
        maha, antar = lv["mahadasha"], lv.get("antardasha")
        now_facts = [_fact("Mahadasha (main period)", maha["lord"], f"{_utc_date(maha['start'])} to {_utc_date(maha['end'])}"),
                     _fact("Its themes in the tradition", SIGNIFIES.get(maha["lord"], ""), "", "TRADITION")]
        if antar:
            now_facts += [_fact("Antardasha (sub-period)", antar["lord"], f"{_utc_date(antar['start'])} to {_utc_date(antar['end'])}"),
                          _fact("Sub-period themes", SIGNIFIES.get(antar["lord"], ""), "", "TRADITION")]
        now_facts.append(_fact("Saturn from your Moon", f"house {sat['saturn_house_from_moon']}" +
                               (" — Sade Sati (" + sat["sade_sati_phase"] + ")" if sat["sade_sati"] else
                                " — " + sat["dhaiya_type"] if sat["dhaiya"] else ""),
                               "The tradition calls Sade Sati and Dhaiya periods of effort and patience", "TRADITION"))
        if tc["dasha_dates"] != "reliable":
            now_facts.append(_fact("Accuracy", "dates approximate", "The birth time is not exact"))
        sections.append(_section("now", "⏳", "Your time now (as the tradition counts it)", now_facts,
                                 "Dasha and transit dates are calculated. The themes are what Jyotish associates with each graha; "
                                 "they are not statements that something will happen.", ["birth_date", "birth_time", "birth_place"]))

        # Upcoming changes over ten years.
        end = (today + timedelta(days=3652)).isoformat()
        timeline = []
        for m in natal["vimshottari_dasha"]["mahadashas"]:
            for a in m["antardashas"]:
                if today.isoformat() < a["start"][:10] <= end:
                    timeline.append({"date": a["start"][:10], "what": f"{m['lord']} / {a['lord']} period begins",
                                     "themes": SIGNIFIES.get(a["lord"], ""), "kind": "dasha"})
        for span in tr["sade_sati_spans"]:
            timeline.append({"date": span["from_utc"][:10], "what": "Sade Sati begins (Saturn near your Moon sign)",
                             "themes": "the tradition: patience, discipline, responsibility", "kind": "saturn"})
        for p in tr["saturn_periods"]:
            if p.get("dhaiya") and not p.get("starts_at_window_edge"):
                timeline.append({"date": p["from_utc"][:10], "what": "Saturn Dhaiya begins", "themes": "the tradition: steady effort",
                                 "kind": "saturn"})
        timeline.sort(key=lambda x: x["date"])
        sections.append(_section("future", "🔭", "Coming periods (next 10 years)", [
            _fact(x["date"], x["what"], x["themes"], "TRADITION") for x in timeline[:24]],
            "Dates are calculated; themes come from the tradition. No event is predicted. Your plans and actions shape what "
            "happens.", ["birth_date", "birth_time", "birth_place"]))

        # Ratna and Lal Kitab, briefly.
        lagna_lord = matching.SIGN_LORDS[natal["lagna"]["rashi_index"] - 1] if lagna_ok else None
        moon_lord = matching.SIGN_LORDS[moon["rashi_index"] - 1]
        rows = []
        for who, lord in (("Lagna lord", lagna_lord), ("Moon-sign lord", moon_lord)):
            if lord and lord in GEM_OF:
                g = GEM_OF[lord]
                rows.append(_fact(f"{who}: {lord}", g["gem"], "Free first: " + ratna.ZERO_COST[lord][0], "TRADITION"))
        if rows:
            sections.append(_section("ratna", "💎", "Gems linked to your chart's lords", rows,
                                     "Gem pairings are the tradition's. There is no scientific evidence that gems change fortune; "
                                     "the free practices cost nothing.", ["birth_date", "birth_place"]))
        lk = lal_kitab.chart(natal)
        sections.append(_section("lal_kitab", "📕", "Lal Kitab chart (houses from Mesha)", [
            _fact(f"House {h['house']}", ", ".join(h["grahas"])) for h in lk["houses"] if h["grahas"]],
            "Lal Kitab's own remedies are not reproduced (in copyright); add your copies to the library to see them.",
            ["birth_date", "birth_place"]))

    # ---- past events ---------------------------------------------------------------------------------------------
    if inp.get("past_events"):
        facts = []
        for e in inp["past_events"][:20]:
            text = " ".join(str(e.get("text") or "").split())[:200]
            d = e.get("on")
            if natal and d and bd and d >= bd:
                r = charts.running_dasha({"birth": birth, "at_date": d, "at_time": time(12, 0), "at_timezone": "UTC"})
                lv = {x["level"]: x["lord"] for x in r["levels"]}
                facts.append(_fact(str(d), text, f"Period then: {lv['mahadasha']} / {lv.get('antardasha', '?')}", "SELF-REPORT"))
            else:
                facts.append(_fact(str(d or "date not given"), text, "Add birth details to see the period it fell in", "SELF-REPORT"))
        sections.append(_section("past", "📜", "Your past events and the periods they fell in", facts,
                                 "This lines up your own events with calculated periods. Matching patterns can be coincidence; "
                                 "many events over many years are needed before any pattern means something.", ["past_events"]))

    # ---- personality --------------------------------------------------------------------------------------------
    scores = None
    if inp.get("big_five"):
        scores = psychology.score(inp["big_five"])
        sections.append(_section("personality", "🧠", "Your personality (Big Five, self-report)", [
            _fact(t, f"{v['mean']} / 5", v["describes"], "SELF-REPORT") for t, v in scores.items()],
            psychology.BOUNDARY, ["personality"]))

    # ---- goals ----------------------------------------------------------------------------------------------------
    if inp.get("goals"):
        facts = []
        for g in inp["goals"][:10]:
            text = " ".join(str(g.get("text") or "").split())[:200]
            target = g.get("target_date")
            hint = ""
            if natal and target and target > today:
                r = charts.running_dasha({"birth": birth, "at_date": target, "at_time": time(12, 0), "at_timezone": "UTC"})
                lv = {x["level"]: x["lord"] for x in r["levels"]}
                hint = f"Period at the target date: {lv['mahadasha']} / {lv.get('antardasha', '?')} ({SIGNIFIES.get(lv.get('antardasha', ''), '')})"
            facts.append(_fact(str(target or "no date"), text, hint, "SELF-REPORT"))
        step = "Write one if-then plan for each goal: 'If <a regular moment>, then I will <one small step>.'"
        if scores:
            low = min(scores.items(), key=lambda kv: kv[1]["mean"] if kv[0] != "Neuroticism" else 6 - kv[1]["mean"])
            step += f" Your answers suggest focusing on {low[0].lower()}: {low[1]['habit_idea']}"
        facts.append(_fact("Next step", step, "Implementation intentions roughly double follow-through in research studies",
                           "EVIDENCE"))
        sections.append(_section("goals", "🎯", "Your goals and plan", facts,
                                 "Goals are reached by plans and repeated small actions; the calendar periods above are "
                                 "traditional context, not a guarantee.", ["goals"]))

    # ---- home ---------------------------------------------------------------------------------------------------------
    if inp.get("home"):
        h = inp["home"]
        try:
            v = vastu.evaluate(h.get("layout", "residential"), float(h.get("bearing", 0)), h.get("rooms") or [])
        except ValueError as exc:
            raise invalid(str(exc), "home") from exc
        facts = [_fact("Vastu score", f"{v['score']} / {v['max_score']} ({v['percent']}%)")]
        facts += [_fact(r["room"].replace("_", " "), f"{r['direction']} — {r['verdict']}",
                        (r["no_demolition_remedies"] or [""])[0], "TRADITION") for r in v["rooms"]]
        sections.append(_section("home", "🏡", "Your home (Vastu)", facts, v["boundary"], ["home"]))

    # ---- partner ----------------------------------------------------------------------------------------------------
    if inp.get("partner") and natal:
        pb = {**inp["partner"], "fold": None, "ayanamsha": birth["ayanamsha"], "node_type": "mean",
              "birth_time_uncertainty_minutes": 0}
        pn = charts.calculate(pb)
        mine = next(g for g in natal["grahas"] if g["name"] == "Chandra")["longitude"]
        theirs = next(g for g in pn["grahas"] if g["name"] == "Chandra")["longitude"]
        bride_first = inp.get("my_role", "bride") == "bride"
        m = matching.milan(mine, theirs) if bride_first else matching.milan(theirs, mine)
        sections.append(_section("partner", "💞", "Matching (Guna Milan)", [
            _fact("Total", f"{m['total']} / 36", m["band"], "TRADITION"),
            *[_fact(k["koota"], f"{k['score']} / {k['max']}", k["talk_about"], "TRADITION") for k in m["kootas"]]],
            m["boundary"], ["partner"]))

    # ---- always: how to read this ---------------------------------------------------------------------------------
    sections.append(_section("read_wisely", "🧭", "How to read this report", [
        _fact(b["name"], b["text"], "", "EVIDENCE") for b in BIASES] + [_fact("A thought", WISDOM, "", "TRADITION")],
        "To test any prediction honestly: write it in the Forecast Registry with a date and a probability, then check it.",
        []))

    have = sum(given.values())
    missing = [k for k, v in given.items() if not v]
    return {"category": "COMBINED REPORT", "generated_on": today.isoformat(), "given": given, "parts_given": have,
            "parts_total": len(given), "add_next": missing[:3], "sections": sections, "stored": False,
            "kinds": {"CALCULATED": "astronomy or arithmetic", "TRADITION": "what the tradition associates",
                      "SELF-REPORT": "what you told us", "EVIDENCE": "research-backed advice"}}
