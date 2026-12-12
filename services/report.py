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
from astrology_engine import analysis, extras
from services import readings, report_i18n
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


CATEGORY = {"houses": "jyotish", "yogas": "jyotish", "palm": "hast", "face": "samudrik", "numbers": "ank", "sun_sign": "jyotish", "kundali": "jyotish", "strength": "jyotish", "now": "jyotish",
            "future": "jyotish", "lal_kitab": "jyotish", "ratna": "ratna", "past": "jeevan", "goals": "jeevan",
            "personality": "mann", "home": "vastu", "partner": "rishta", "read_wisely": "saar"}
CATEGORIES = {"jyotish": ("🪐", "Jyotish"), "ank": ("🔢", "Ank Jyotish"), "vastu": ("🏡", "Vastu"), "mann": ("🧠", "Mann"),
              "rishta": ("💞", "Rishta"), "ratna": ("💎", "Ratna"), "hast": ("✋", "Hast rekha"), "samudrik": ("🙂", "Samudrik"), "jeevan": ("🎯", "Jeevan aur lakshya"), "saar": ("🧭", "Samajh")}
HOUSE_THEMES = {1: "self and body", 2: "money and family", 3: "courage and siblings", 4: "home and mother",
                5: "children and learning", 6: "health, work and debts", 7: "partnership", 8: "sudden change",
                9: "fortune and dharma", 10: "career", 11: "gains and friends", 12: "expenses and rest"}
ELEMENT_OF_SIGN = ["Agni (fire)", "Prithvi (earth)", "Vayu (air)", "Jal (water)"]

# Plain-language templates for the conclusion: (English, Hinglish, Hindi)
TPL = {
    "birth": ("Your Lagna is {lagna}, Moon sign {rashi}, birth star {nak}.",
              "Aapka Lagna {lagna}, Chandra rashi {rashi} aur janm nakshatra {nak} hai.",
              "आपका लग्न {lagna}, चंद्र राशि {rashi} और जन्म नक्षत्र {nak} है।"),
    "birth_nolagna": ("Your Moon sign is {rashi} and birth star {nak}. The Lagna needs an exact birth time.",
                      "Aapki Chandra rashi {rashi} aur janm nakshatra {nak} hai. Lagna ke liye pakka janm samay chahiye.",
                      "आपकी चंद्र राशि {rashi} और जन्म नक्षत्र {nak} है। लग्न के लिए पक्का जन्म समय चाहिए।"),
    "strong": ("By tradition, strong grahas: {strong}. Weak: {weak}.",
               "Parampara ke hisaab se majboot graha: {strong}. Kamzor: {weak}.",
               "परंपरा के हिसाब से मज़बूत ग्रह: {strong}। कमज़ोर: {weak}।"),
    "sav": ("Ashtakavarga gives the most points to house {top} ({top_theme}) and the fewest to house {low} ({low_theme}).",
            "Ashtakavarga mein sabse zyada bindu ghar {top} ({top_theme}) ko, aur sabse kam ghar {low} ({low_theme}) ko mile.",
            "अष्टकवर्ग में सबसे ज़्यादा बिंदु घर {top} ({top_theme}) को, और सबसे कम घर {low} ({low_theme}) को मिले।"),
    "now": ("Now: {maha} Mahadasha until {till}, {antar} sub-period. The tradition links them with {themes}.",
            "Abhi {maha} ki Mahadasha ({till} tak) aur {antar} ki Antardasha chal rahi hai. Parampara inhe {themes} se jodti hai.",
            "अभी {maha} की महादशा ({till} तक) और {antar} की अंतर्दशा चल रही है। परंपरा इन्हें {themes} से जोड़ती है।"),
    "sadesati": ("Saturn is now in Sade Sati from your Moon ({phase}); the tradition advises patience and steady work.",
                 "Shani abhi aapke Chandra se Sade Sati mein hai ({phase}); parampara dhairya aur lagataar mehnat ki salah deti hai.",
                 "शनि अभी आपके चंद्र से साढ़े साती में है ({phase}); परंपरा धैर्य और लगातार मेहनत की सलाह देती है।"),
    "next": ("Next changes: {items}.", "Aage ke badlaav: {items}.", "आगे के बदलाव: {items}।"),
    "numbers": ("Life Path {lp}: {theme}. Missing in Lo Shu: {missing}.",
                "Bhagyank {lp}: {theme}. Lo Shu mein gayab ank: {missing}.",
                "भाग्यांक {lp}: {theme}। लो शू में ग़ायब अंक: {missing}।"),
    "mind": ("Your answers are highest on {high} and lowest on {low}. Idea: {idea}",
             "Aapke jawab {high} mein sabse oonche aur {low} mein sabse neeche hain. Sujhaav: {idea}",
             "आपके जवाब {high} में सबसे ऊँचे और {low} में सबसे नीचे हैं। सुझाव: {idea}"),
    "mind_even": ("Your answers are about equal on all five traits (around {mean} out of 5).",
                  "Aapke jawab paanchon gunon mein lagbhag barabar hain (5 mein se lagbhag {mean}).",
                  "आपके जवाब पाँचों गुणों में लगभग बराबर हैं (5 में से लगभग {mean})।"),
    "houses": ("By the classical rules of thumb, these houses look supported: {good}.",
               "Shastriya niyamon ke hisaab se yeh ghar majboot dikhte hain: {good}.",
               "शास्त्रीय नियमों के हिसाब से ये घर मज़बूत दिखते हैं: {good}।"),
    "yogas": ("Yogas found by their rules: {names}.", "Niyamon se mile yoga: {names}.", "नियमों से मिले योग: {names}।"),
    "palm": ("Palm, by tradition: {items}", "Hatheli, parampara ke hisaab se: {items}", "हथेली, परंपरा के हिसाब से: {items}"),
    "face": ("Face, by Samudrika: {items}", "Chehra, Samudrik ke hisaab se: {items}", "चेहरा, सामुद्रिक के हिसाब से: {items}"),
    "home": ("Your home scores {pct}% by Vastu rules.{extra}", "Aapka ghar Vastu niyamon par {pct}% hai.{extra}",
             "आपका घर वास्तु नियमों पर {pct}% है।{extra}"),
    "home_fix": (" Look first at: {room}.", " Pehle dekhein: {room}.", " पहले देखें: {room}।"),
    "match": ("Guna Milan: {total} / 36 ({band}).", "Guna Milan: {total} / 36 ({band}).", "गुण मिलान: {total} / 36 ({band})।"),
    "goals": ("For your goals: write one if-then plan each and take one small step daily.",
              "Lakshya ke liye: har lakshya par ek 'Agar–To' yojana likhiye aur roz ek chhota kadam uthaiye.",
              "लक्ष्य के लिए: हर लक्ष्य पर एक 'अगर–तो' योजना लिखिए और रोज़ एक छोटा क़दम उठाइए।"),
    "wisdom": ("Use this as a mirror for reflection. Decide with your own judgement and trusted advice.",
               "Ise soch-vichar ke aaine ki tarah lijiye. Faisle apni samajh aur bharosemand salah se lijiye.",
               "इसे सोच-विचार के आईने की तरह लीजिए। फ़ैसले अपनी समझ और भरोसेमंद सलाह से लीजिए।"),
}
TOPICS = {"birth": ("🪐", ("Birth chart", "Janm kundali", "जन्म कुंडली")), "strong": ("💪", ("Strength", "Graha bal", "ग्रह बल")),
          "now": ("⏳", ("Now", "Abhi ka samay", "अभी का समय")), "next": ("🔭", ("Ahead", "Aage", "आगे")),
          "numbers": ("🔢", ("Numbers", "Ank", "अंक")), "mind": ("🧠", ("Nature", "Swabhav", "स्वभाव")),
          "home": ("🏡", ("Home", "Ghar", "घर")), "match": ("💞", ("Match", "Rishta", "रिश्ता")),
          "goals": ("🎯", ("Goals", "Lakshya", "लक्ष्य")), "palm": ("✋", ("Palm and face", "Hatheli aur chehra", "हथेली और चेहरा")), "wisdom": ("🧭", ("Remember", "Yaad rakhein", "याद रखें"))}
LANG_INDEX = {"en": 0, "hinglish": 1, "hi": 2}
SECTION_TITLES = {
    "numbers": ("Numbers (numerology)", "Ank Jyotish", "अंक ज्योतिष"),
    "sun_sign": ("Western Sun sign", "Western Surya rashi (akhbaar wala rashifal)", "पश्चिमी सूर्य राशि (अख़बार वाला राशिफल)"),
    "kundali": ("Vedic birth chart", "Vedic janm kundali", "वैदिक जन्म कुंडली"),
    "strength": ("Strength of the houses (Ashtakavarga)", "Gharon ki taakat (Ashtakavarga)", "घरों की ताक़त (अष्टकवर्ग)"),
    "now": ("Your time now", "Aapka abhi ka samay", "आपका अभी का समय"),
    "future": ("Coming periods (next 10 years)", "Aane wale samay (agle 10 saal)", "आने वाले समय (अगले 10 साल)"),
    "ratna": ("Gems linked to your chart", "Aapke chart se jude ratna", "आपके चार्ट से जुड़े रत्न"),
    "lal_kitab": ("Lal Kitab chart", "Lal Kitab chart", "लाल किताब चार्ट"),
    "past": ("Your past events and their periods", "Beeti ghatnayein aur unka samay", "बीती घटनाएँ और उनका समय"),
    "personality": ("Your personality (Big Five)", "Aapka swabhav (Big Five)", "आपका स्वभाव (बिग फ़ाइव)"),
    "goals": ("Your goals and plan", "Aapke lakshya aur yojana", "आपके लक्ष्य और योजना"),
    "home": ("Your home (Vastu)", "Aapka ghar (Vastu)", "आपका घर (वास्तु)"),
    "partner": ("Matching (Guna Milan)", "Guna Milan", "गुण मिलान"),
    "houses": ("The twelve houses", "12 bhaav ka vishleshan", "12 भावों का विश्लेषण"),
    "yogas": ("Yogas in the chart", "Kundali ke yoga", "कुंडली के योग"),
    "palm": ("Your palm (palmistry)", "Aapki hatheli (hast rekha)", "आपकी हथेली (हस्त रेखा)"),
    "face": ("Your face (Samudrika)", "Aapka chehra (Samudrik)", "आपका चेहरा (सामुद्रिक)"),
    "read_wisely": ("How to read this report", "Is report ko kaise padhein", "इस रिपोर्ट को कैसे पढ़ें"),
}
CATEGORY_TITLES = {"jyotish": ("Astrology", "Jyotish", "ज्योतिष"), "ank": ("Numerology", "Ank Jyotish", "अंक ज्योतिष"),
                   "vastu": ("Vastu", "Vastu", "वास्तु"), "mann": ("Mind", "Mann", "मन"), "rishta": ("Relationship", "Rishta", "रिश्ता"),
                   "ratna": ("Gems", "Ratna", "रत्न"), "hast": ("Palmistry", "Hast rekha", "हस्त रेखा"),
                   "samudrik": ("Face reading", "Samudrik", "सामुद्रिक"), "jeevan": ("Life and goals", "Jeevan aur lakshya", "जीवन और लक्ष्य"),
                   "saar": ("Understanding", "Samajh", "समझ")}


def _say(lang: str, key: str, **kw) -> str:
    return TPL[key][LANG_INDEX.get(lang, 1)].format(**kw)


def _section(sid: str, icon: str, title: str, facts: list[dict], note: str = "", uses: list[str] | None = None,
             visuals: list[dict] | None = None) -> dict:
    return {"id": sid, "icon": icon, "title": title, "facts": facts, "note": note, "uses": uses or [],
            "category": CATEGORY.get(sid, "saar"), "visuals": visuals or []}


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
        "palm": bool(inp.get("palm_answers")), "face": bool(inp.get("face_answers")),
    }
    natal = None
    bd: date | None = inp.get("birth_date")
    lang = inp.get("language") or "hinglish"
    said: list[tuple[str, str, str]] = []  # (topic, text key output, tone)

    def conclude(topic: str, key: str, tone: str = "neutral", kind: str = "TRADITION", **kw) -> None:
        said.append((topic, _say(lang, key, **kw), tone, kind))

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
    nn = None
    if inp.get("name"):
        try:
            nn = numerology.name_numbers(inp["name"], inp.get("numerology_system") or "pythagorean")
            num_facts += [_fact("Name number (Destiny)", nn["all_letters"]["single_digit"], nn["system"]),
                          _fact("Soul Urge (vowels)", nn["vowels"]["single_digit"]),
                          _fact("Personality (consonants)", nn["consonants"]["single_digit"])]
        except ValueError:
            num_facts.append(_fact("Name number", "not calculated", "Only Latin letters A-Z are counted; write the name in English letters"))
    if bd:
        fx = numerology.further_numbers(bd, nn, today)
        num_facts.append(_fact("Personal year (this year)", fx["personal_year"]["single_digit"], fx["rule"], "TRADITION"))
        if "maturity_number" in fx:
            num_facts.append(_fact("Maturity number", fx["maturity_number"]["single_digit"], fx["maturity_number"]["rule"], "TRADITION"))
        if fx["karmic_debt"]:
            num_facts.append(_fact("Karmic debt numbers", ", ".join(f"{d['number']} ({d['in']})" for d in fx["karmic_debt"]),
                                   fx["karmic_debt_rule"], "TRADITION"))
    if num_facts:
        vis = []
        if bd:
            vis.append({"type": "badges", "items": [{"label": "Bhagyank", "value": lp["single_digit"]},
                                                    {"label": "Moolank", "value": mk["single_digit"]}]})
            vis.append({"type": "loshu", "grid": [[c["count"] for c in row] for row in ls["grid"]],
                        "numbers": [[c["number"] for c in row] for row in ls["grid"]]})
            conclude("numbers", "numbers", kind="TRADITION", lp=lp["single_digit"],
                     theme=NUMBER_THEMES.get(lp["master_number_on_the_way"] or lp["single_digit"], ""),
                     missing=", ".join(map(str, ls["missing"])) or "—")
        sections.append(_section("numbers", "🔢", "Numbers (Ank Jyotish)", num_facts,
                                 "Sums by a stated convention. Numerology has no agreed standard; the themes are common associations.",
                                 ["name", "birth_date"], vis))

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
        el_count = [0, 0, 0, 0]
        for g in natal["grahas"]:
            if g["name"] not in ("Rahu", "Ketu"):
                el_count[(g["rashi_index"] - 1) % 4] += 1
        if lagna_ok:
            el_count[(natal["lagna"]["rashi_index"] - 1) % 4] += 1
        vis = [{"type": "donut", "title": "Tattva (elements)", "parts": [{"label": ELEMENT_OF_SIGN[i], "value": el_count[i]} for i in range(4)]},
               {"type": "dignity", "items": [{"label": g["name"], "value": (g["dignity"] or "—").split(" ")[0]} for g in natal["grahas"]
                                             if g["name"] not in ("Rahu", "Ketu")]}]
        sections.append(_section("kundali", "🪐", "Kundali (Vedic birth chart)", facts, tc["note"],
                                 ["birth_date", "birth_time", "birth_place"], vis))
        if lagna_ok:
            conclude("birth", "birth", "neutral", "CALCULATED", lagna=natal["lagna"]["rashi"], rashi=moon["rashi"],
                     nak=moon["nakshatra"]["name"])
        else:
            conclude("birth", "birth_nolagna", "neutral", "CALCULATED", rashi=moon["rashi"], nak=moon["nakshatra"]["name"])
        conclude("strong", "strong", "good" if strong and not weak else "neutral", strong=", ".join(strong) or "—", weak=", ".join(weak) or "—")
        if lagna_ok:
            av = extras.ashtakavarga(natal)["sarvashtakavarga"]["by_house"]
            top, low = av.index(max(av)) + 1, av.index(min(av)) + 1
            sections.append(_section("strength", "📊", "Strength of the houses (Ashtakavarga)", [
                _fact("Most points", f"House {top}: {max(av)}", HOUSE_THEMES[top], "TRADITION"),
                _fact("Fewest points", f"House {low}: {min(av)}", HOUSE_THEMES[low], "TRADITION")],
                "Sarvashtakavarga points per house (total always 337, average about 28). The tradition reads houses above 28 as "
                "supported and below 25 as needing effort. House themes are the tradition's.",
                ["birth_date", "birth_time", "birth_place"],
                [{"type": "columns", "labels": [str(i) for i in range(1, 13)], "values": av, "reference": 28,
                  "title": "Points per house (Sarvashtakavarga)"}]))
            conclude("strong", "sav", top=top, top_theme=HOUSE_THEMES[top], low=low, low_theme=HOUSE_THEMES[low])
            hs = analysis.houses(natal, av)
            sections.append(_section("houses", "🏛️", "The twelve houses", [
                _fact(f"House {h['house']} · {h['rashi']}", h["tone"], f"{h['themes']}. Lord {h['lord']} in house {h['lord_in_house']}"
                      + (f"; in it: {', '.join(h['occupants'])}" if h["occupants"] else ""), "TRADITION") for h in hs],
                analysis.HOUSE_RULE, ["birth_date", "birth_time", "birth_place"],
                [{"type": "houses", "items": [{"house": h["house"], "tone": h["tone"], "rashi": h["rashi"], "lord": h["lord"]} for h in hs]}]))
            good = [str(h["house"]) for h in hs if h["tone"] == "supported"]
            conclude("strong", "houses", "good" if len(good) >= 6 else "neutral", good=", ".join(good) or "—")
        ys = analysis.yogas(natal, lagna_ok)
        sections.append(_section("yogas", "🧿", "Yogas in the chart", [_fact(y["name"], ", ".join(y["grahas"]), y["rule"], "TRADITION") for y in ys]
                                 or [_fact("Yogas", "none of the checked yogas", "Checked: Gajakesari, Budhaditya, Chandra-Mangala, lunar yogas, "
                                                                                 "Pancha Mahapurusha, Raja, Dhana, Viparita Raja, Neecha Bhanga, Parivartana, Amala, Yogakaraka")],
                                 "Each yoga is shown with the exact rule used. Cancellations are not judged; a yoga is a classification, "
                                 "not a promise.", ["birth_date", "birth_time", "birth_place"],
                                 [{"type": "chips", "items": [y["name"] for y in ys]}] if ys else []))
        if ys:
            conclude("strong", "yogas", "good", names=", ".join(sorted({y["name"] for y in ys})))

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
        span = [{"label": m["lord"], "start": m["start"][:10], "end": m["end"][:10]} for m in natal["vimshottari_dasha"]["mahadashas"]
                if m["end"][:10] > bd.isoformat() and m["start"][:10] < (bd + timedelta(days=365 * 100)).isoformat()]
        sections.append(_section("now", "⏳", "Your time now (as the tradition counts it)", now_facts,
                                 "Dasha and transit dates are calculated. The themes are what Jyotish associates with each graha; "
                                 "they are not statements that something will happen.", ["birth_date", "birth_time", "birth_place"],
                                 [{"type": "timeline", "title": "Mahadashas of your life", "items": span, "now": today.isoformat()}]))
        conclude("now", "now", kind="TRADITION", maha=maha["lord"], till=_utc_date(maha["end"]),
                 antar=antar["lord"] if antar else "—", themes=SIGNIFIES.get(maha["lord"], ""))
        if sat["sade_sati"]:
            conclude("now", "sadesati", "care", phase=sat["sade_sati_phase"])

        # Upcoming changes over ten years.
        end = (today + timedelta(days=3652)).isoformat()
        timeline = []
        for m in natal["vimshottari_dasha"]["mahadashas"]:
            for a in m["antardashas"]:
                if today.isoformat() < a["start"][:10] <= end:
                    timeline.append({"date": a["start"][:10], "what": f"{m['lord']} / {a['lord']} period begins",
                                     "themes": SIGNIFIES.get(a["lord"], ""), "kind": "dasha"})
        for span in tr["sade_sati_spans"]:
            if span["from_utc"][:10] <= today.isoformat():
                continue  # already running: it is reported under "now", not as a coming change
            timeline.append({"date": span["from_utc"][:10], "what": "Sade Sati begins (Saturn near your Moon sign)",
                             "themes": "the tradition: patience, discipline, responsibility", "kind": "saturn"})
        for p in tr["saturn_periods"]:
            if p.get("dhaiya") and not p.get("starts_at_window_edge"):
                timeline.append({"date": p["from_utc"][:10], "what": "Saturn Dhaiya begins", "themes": "the tradition: steady effort",
                                 "kind": "saturn"})
        timeline.sort(key=lambda x: x["date"])
        if timeline:
            conclude("next", "next", items="; ".join(f"{x['date']}: {x['what']}" for x in timeline[:3]))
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
            psychology.BOUNDARY, ["personality"],
            [{"type": "bars", "items": [{"label": t, "value": v["percent_of_scale"], "max": 100} for t, v in scores.items()]}]))
        hi_t = max(scores.items(), key=lambda kv: kv[1]["mean"])
        lo_t = min(scores.items(), key=lambda kv: kv[1]["mean"])
        if hi_t[1]["mean"] - lo_t[1]["mean"] < 0.5:
            conclude("mind", "mind_even", kind="SELF-REPORT", mean=round(hi_t[1]["mean"], 1))
        else:
            conclude("mind", "mind", kind="SELF-REPORT", high=hi_t[0], low=lo_t[0], idea=lo_t[1]["habit_idea"])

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
        conclude("goals", "goals", "good", "EVIDENCE")
        sections.append(_section("goals", "🎯", "Your goals and plan", facts,
                                 "Goals are reached by plans and repeated small actions; the calendar periods above are "
                                 "traditional context, not a guarantee.", ["goals"]))

    # ---- home ---------------------------------------------------------------------------------------------------------
    if inp.get("home"):
        h = inp["home"]
        try:
            v = vastu.evaluate(h.get("layout", "residential"), float(h.get("bearing", 0)), h.get("rooms") or [], h.get("site"))
        except ValueError as exc:
            raise invalid(str(exc), "home") from exc
        facts = [_fact("Vastu score", f"{v['score']} / {v['max_score']} ({v['percent']}%)")]
        facts += [_fact(x["check"].replace("_", " "), f"{x['answer']} — {x['verdict']}", x["rule"], "TRADITION") for x in v["site"]]
        facts += [_fact(r["room"].replace("_", " "), f"{r['direction']} — {r['verdict']}",
                        (r["no_demolition_remedies"] or [""])[0], "TRADITION") for r in v["rooms"]]
        sections.append(_section("home", "🏡", "Your home (Vastu)", facts, v["boundary"], ["home"],
                                 [{"type": "gauge", "value": v["percent"], "max": 100, "label": "Vastu %"}]))
        bad = next((r for r in v["rooms"] if r["verdict"] != "preferred"), None)
        conclude("home", "home", "good" if v["percent"] >= 75 else "care" if v["percent"] < 50 else "neutral", pct=v["percent"],
                 extra=_say(lang, "home_fix", room=bad["room"].replace("_", " ") + " (" + bad["direction"] + ")") if bad else "")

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
            m["boundary"], ["partner"],
            [{"type": "gauge", "value": m["total"], "max": 36, "label": "Guna"},
             {"type": "bars", "items": [{"label": k["koota"], "value": k["score"], "max": k["max"]} for k in m["kootas"]]}]))
        conclude("match", "match", "good" if m["total"] >= 24 else "care" if m["total"] < 18 else "neutral", total=m["total"], band=m["band"])

    # ---- palm and face --------------------------------------------------------------------------------------------
    for kind, key, sid in (("palm", "palm_answers", "palm"), ("face", "face_answers", "face")):
        if inp.get(key):
            try:
                rd = readings.reading(kind, inp[key], lang)
            except ValueError as exc:
                raise invalid(str(exc), key) from exc
            sections.append(_section(sid, "✋" if kind == "palm" else "🙂", sid, [
                _fact(f"{x['icon']} {x['you_chose']}", x["reading"], "", "TRADITION") for x in rd["readings"]], rd["boundary"], [sid]))
            conclude("palm", "palm" if kind == "palm" else "face", items=" ".join(x["reading"] for x in rd["readings"][:3]))

    # ---- always: how to read this ---------------------------------------------------------------------------------
    sections.append(_section("read_wisely", "🧭", "How to read this report", [
        _fact(b["name"], b["text"], "", "EVIDENCE") for b in BIASES] + [_fact("A thought", WISDOM, "", "TRADITION")],
        "To test any prediction honestly: write it in the Forecast Registry with a date and a probability, then check it.",
        []))

    conclude("wisdom", "wisdom", "neutral", "EVIDENCE")
    li = LANG_INDEX.get(lang, 1)
    order = list(TOPICS)
    conclusion = [{"topic": t, "icon": TOPICS[t][0], "title": TOPICS[t][1][li], "text": text, "tone": tone, "kind": kind}
                  for t, text, tone, kind in sorted(said, key=lambda x: order.index(x[0]))]
    for sct in sections:
        sct["title"] = SECTION_TITLES.get(sct["id"], (sct["title"],) * 3)[li]
    have = sum(given.values())
    missing = [k for k, v in given.items() if not v]
    return report_i18n.localize({"category": "COMBINED REPORT", "generated_on": today.isoformat(), "given": given, "parts_given": have,
            "parts_total": len(given), "add_next": missing[:3], "sections": sections, "stored": False,
            "conclusion": conclusion, "categories": {k: {"icon": v[0], "title": CATEGORY_TITLES[k][li]} for k, v in CATEGORIES.items()}, "language": lang,
            "kinds": {"CALCULATED": "astronomy or arithmetic", "TRADITION": "what the tradition associates",
                      "SELF-REPORT": "what you told us", "EVIDENCE": "research-backed advice"}}, lang)
