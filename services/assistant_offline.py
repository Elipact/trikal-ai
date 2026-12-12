"""Simple mode of the chat assistant, used when no AI service is set up (no key, purpose not allowed, no budget).

Nothing leaves the server. A small rule-based reader picks out what is asked (kundali, dasha, Panchang, numerology)
and the date, time, place and name in the message, runs the same engines the AI tools use, and answers from a
fixed template in the chat's language. Anything else gets a pointer to the right section of the app and a note
that the full assistant needs AI to be set up in Setup.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date

from core.errors import ApiError
from services import commands, places

MONTHS = {
    "jan": 1, "january": 1, "janvari": 1, "janwari": 1, "जनवरी": 1, "feb": 2, "february": 2, "farvari": 2, "farwari": 2,
    "फरवरी": 2, "फ़रवरी": 2, "mar": 3, "march": 3, "march.": 3, "मार्च": 3, "apr": 4, "april": 4, "aprail": 4, "अप्रैल": 4,
    "may": 5, "mai": 5, "मई": 5, "jun": 6, "june": 6, "joon": 6, "जून": 6, "jul": 7, "july": 7, "julai": 7, "जुलाई": 7,
    "aug": 8, "august": 8, "agast": 8, "अगस्त": 8, "sep": 9, "sept": 9, "september": 9, "sitambar": 9, "सितंबर": 9,
    "सितम्बर": 9, "oct": 10, "october": 10, "aktubar": 10, "aktoobar": 10, "अक्टूबर": 10, "nov": 11, "november": 11,
    "navambar": 11, "नवंबर": 11, "नवम्बर": 11, "dec": 12, "december": 12, "disambar": 12, "दिसंबर": 12, "दिसम्बर": 12,
}
PM_WORDS = {"pm", "p.m.", "shaam", "sham", "raat", "dopahar", "dopehar", "शाम", "रात", "दोपहर"}
AM_WORDS = {"am", "a.m.", "subah", "savere", "सुबह", "सवेरे"}
INTENTS = [
    ("numerology", ("ank", "numerology", "mulank", "moolank", "bhagyank", "lucky number", "अंक", "मूलांक", "भाग्यांक")),
    ("panchang", ("panchang", "tithi", "rahu kaal", "rahu kalam", "aaj ka din", "पंचांग", "तिथि", "राहु काल")),
    ("dasha", ("dasha", "mahadasha", "antardasha", "दशा", "महादशा")),
    ("kundali", ("kundali", "kundli", "janam patri", "janampatri", "birth chart", "horoscope", "lagna", "कुंडली",
                 "जन्मपत्री", "लग्न", "rashi", "राशि", "nakshatra", "नक्षत्र")),
]
STOP = {"meri", "mera", "mere", "my", "ki", "ka", "ke", "ko", "hai", "batao", "bataiye", "please", "aur", "and", "the",
        "janam", "janm", "birth", "time", "date", "place", "subah", "shaam", "raat", "baje", "kundali", "kundli",
        "dasha", "panchang", "aaj", "today", "naam", "name", "mein", "me", "se", "in", "at", "on", "of"}

T = {
    "need": {"en": "To calculate, I need: {x}. For example: \"15 May 1990, 10:30 am, Patna\".",
             "hinglish": "Ganana ke liye yeh chahiye: {x}. Jaise: \"15 May 1990, subah 10:30, Patna\".",
             "hi": "गणना के लिए यह चाहिए: {x}। जैसे: \"15 मई 1990, सुबह 10:30, पटना\"।"},
    "date": {"en": "birth date", "hinglish": "janm tithi", "hi": "जन्म तिथि"},
    "time": {"en": "birth time", "hinglish": "janm samay", "hi": "जन्म समय"},
    "place": {"en": "birth place", "hinglish": "janm sthan", "hi": "जन्म स्थान"},
    "kundali": {"en": "Kundali for {who}:\n• Lagna: {lagna} ({lagna_nak})\n• Moon sign (Rashi): {moon} — nakshatra "
                      "{nak}, pada {pada}\n• Sun sign: {sun}\n• Running dasha: {dasha}\n{rel}",
                "hinglish": "{who} ki kundali:\n• Lagna: {lagna} ({lagna_nak})\n• Chandra rashi: {moon} — nakshatra "
                            "{nak}, pada {pada}\n• Surya rashi: {sun}\n• Abhi ki dasha: {dasha}\n{rel}",
                "hi": "{who} की कुंडली:\n• लग्न: {lagna} ({lagna_nak})\n• चंद्र राशि: {moon} — नक्षत्र {nak}, पद "
                      "{pada}\n• सूर्य राशि: {sun}\n• अभी की दशा: {dasha}\n{rel}"},
    "rel_ok": {"en": "Birth time treated as exact.", "hinglish": "Janm samay pakka maana gaya.",
               "hi": "जन्म समय पक्का माना गया।"},
    "rel_weak": {"en": "The birth time is not exact, so the Lagna and dasha dates may not be reliable.",
                 "hinglish": "Janm samay pakka nahi hai, isliye Lagna aur dasha ki tithiyan bharosemand nahi bhi ho sakti.",
                 "hi": "जन्म समय पक्का नहीं है, इसलिए लग्न और दशा की तिथियाँ भरोसेमंद न भी हों।"},
    "more": {"en": "Open the Kundali tab for the full chart, vargas, yogas and dasha table.",
             "hinglish": "Poori kundali, varga, yoga aur dasha table ke liye Kundali tab kholiye.",
             "hi": "पूरी कुंडली, वर्ग, योग और दशा तालिका के लिए कुंडली टैब खोलिए।"},
    "panchang": {"en": "Panchang for {place}, {d}:\n• Tithi: {tithi}\n• Vara: {vara}\n• Nakshatra: {nak}\n• Yoga: "
                       "{yoga}\n• Karana: {karana}\n• Sunrise / sunset: {rise} / {set}",
                 "hinglish": "{place}, {d} ka Panchang:\n• Tithi: {tithi}\n• Vaar: {vara}\n• Nakshatra: {nak}\n• Yoga: "
                             "{yoga}\n• Karana: {karana}\n• Suryoday / Suryast: {rise} / {set}",
                 "hi": "{place}, {d} का पंचांग:\n• तिथि: {tithi}\n• वार: {vara}\n• नक्षत्र: {nak}\n• योग: {yoga}\n"
                       "• करण: {karana}\n• सूर्योदय / सूर्यास्त: {rise} / {set}"},
    "need_place": {"en": "Which city or village? For example: \"Panchang Patna\".",
                   "hinglish": "Kaunsa shehar ya gaon? Jaise: \"Panchang Patna\".",
                   "hi": "कौन सा शहर या गाँव? जैसे: \"पंचांग पटना\"।"},
    "numerology": {"en": "Numbers ({x}).", "hinglish": "Ank ({x}).", "hi": "अंक ({x})।"},
    "need_num": {"en": "Give a name or a birth date, for example: \"ank: Ravi Kumar, 15 May 1990\".",
                 "hinglish": "Naam ya janm tithi dijiye, jaise: \"ank: Ravi Kumar, 15 May 1990\".",
                 "hi": "नाम या जन्म तिथि दीजिए, जैसे: \"अंक: रवि कुमार, 15 मई 1990\"।"},
    "section": {"en": "This is best done in {cmd}: {what}.", "hinglish": "Yeh {cmd} mein sabse achha hoga: {what}.",
                "hi": "यह {cmd} में सबसे अच्छा होगा: {what}।"},
    "unknown": {"en": "In simple mode I can answer kundali, dasha, Panchang and numerology questions.",
                "hinglish": "Saral mode mein main kundali, dasha, Panchang aur ank ke sawaalon ka jawab de sakta hoon.",
                "hi": "सरल मोड में मैं कुंडली, दशा, पंचांग और अंक के सवालों का जवाब दे सकता हूँ।"},
    "mode": {"en": "(Simple mode: AI is not set up, so I answer only direct calculation questions. For any question in "
                   "your own words, set up AI in Setup.)",
             "hinglish": "(Saral mode: AI set nahi hai, isliye sirf seedhe ganana wale sawaalon ka jawab. Apne shabdon "
                         "mein kuch bhi poochhne ke liye Setup mein AI chalu karein.)",
             "hi": "(सरल मोड: AI सेट नहीं है, इसलिए सिर्फ़ सीधे गणना वाले सवालों का जवाब। अपने शब्दों में कुछ भी "
                   "पूछने के लिए सेटअप में AI चालू करें।)"},
}


def _t(key: str, lang: str, **kw) -> str:
    return T[key][lang if lang in ("en", "hi") else "hinglish"].format(**kw)


def _fold(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower()).strip()


def find_date(text: str) -> date | None:
    t = _fold(text)
    for m in re.finditer(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", t):
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            pass
    for m in re.finditer(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b", t):
        try:
            return date(int(m[3]), int(m[2]), int(m[1]))      # day first, as written in India
        except ValueError:
            pass
    for m in re.finditer(r"(\d{1,2})\s*(?:st|nd|rd|th)?\s+([^\s\d,]+)[\s,]+(\d{4})", t):
        mon = MONTHS.get(m[2].strip(".,"))
        if mon:
            try:
                return date(int(m[3]), mon, int(m[1]))
            except ValueError:
                pass
    for m in re.finditer(r"([^\s\d,]+)\s+(\d{1,2})[\s,]+(\d{4})", t):
        mon = MONTHS.get(m[1].strip(".,"))
        if mon:
            try:
                return date(int(m[3]), mon, int(m[2]))
            except ValueError:
                pass
    return None


def find_time(text: str) -> str | None:
    t = _fold(text)
    t_wo_dates = re.sub(r"\b\d{4}-\d{1,2}-\d{1,2}\b|\b\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4}\b", " ", t)
    m = re.search(r"\b(\d{1,2})[:.](\d{2})\s*(am|pm|a\.m\.|p\.m\.)?", t_wo_dates)
    if m:
        h, mi, suffix = int(m[1]), int(m[2]), m[3]
    else:
        m = re.search(r"\b(\d{1,2})\s*(baje|bje|बजे|am|pm|o'clock)\b", t_wo_dates)
        if not m:
            return None
        h, mi, suffix = int(m[1]), 0, m[2] if m[2] in ("am", "pm") else None
    words = set(re.findall(r"[^\s,.:;!?]+", t))
    pm = (suffix or "").startswith("p") or bool(words & PM_WORDS)
    am = (suffix or "").startswith("a") or bool(words & AM_WORDS)
    if pm and h < 12:
        h += 12
    if am and h == 12:
        h = 0
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return f"{h:02d}:{mi:02d}"


def find_place(text: str) -> dict | None:
    words = [w for w in re.findall(r"[^\s,.:;!?()\"']+", text) if not re.fullmatch(r"[\d:/\-]+", w)]
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            chunk = " ".join(words[i:i + n])
            key = places._fold(chunk)
            if len(key) < 3 or (n == 1 and key in STOP) or key in MONTHS:
                continue
            for h in places.search(chunk, 3):
                if places._fold(h["name"]) == key or (h.get("hindi") and h["hindi"] == chunk):
                    return h
    return None


def find_name(text: str) -> str | None:
    m = re.search(r"(?:naam|name|नाम)\s*(?:hai|is|:)?\s*[:\-]?\s*([A-Za-z][A-Za-z .]{1,60}?)(?:[,;]|\s+\d|$)", text,
                  re.IGNORECASE)
    if m:
        return re.sub(r"\s+(hai|h|he|hain)$", "", m[1].strip(), flags=re.IGNORECASE)
    m = re.search(r"(?:ank|numerology|अंक)\s*[:\-]\s*([A-Za-z][A-Za-z .]{1,60}?)(?:[,;]|\s+\d|$)", text, re.IGNORECASE)
    return m[1].strip() if m else None


def intent(text: str) -> str | None:
    t = _fold(text)
    for name, words in INTENTS:
        if any(re.search(r"(^|\W)" + re.escape(w) + r"($|\W)", t) for w in words):
            return name
    return None


def answer(conn: sqlite3.Connection, owner_id: str, chat: dict, text: str, settings=None) -> tuple[str, list[dict]]:
    """(reply, tool log) for one message in simple mode."""
    from services import assistant
    if settings is None:
        from core.config import Settings
        settings = Settings.from_env()
    lang = chat["language"]
    what = intent(text)
    if what is None and find_date(text) and find_time(text) and find_place(text):
        what = "kundali"          # date, time and place given: the usual first wish is the chart
    log: list[dict] = []

    def run(tool: str, inp: dict):
        out, label = assistant.run_tool(conn, owner_id, chat, tool, inp, settings)
        log.append({"tool": tool, "label": label, "ok": True})
        return out

    try:
        if what in ("kundali", "dasha"):
            d, tm, pl = find_date(text), find_time(text), find_place(text)
            missing = [_t(k, lang) for k, v in (("date", d), ("time", tm), ("place", pl)) if not v]
            if missing:
                return _t("need", lang, x=", ".join(missing)) + "\n" + _t("mode", lang), log
            exact = not re.search(r"lagbhag|approx|about|around|लगभग|shayad", _fold(text))
            birth = {"birth_date": d.isoformat(), "birth_time": tm, "latitude": pl["latitude"],
                     "longitude": pl["longitude"], "timezone": pl["timezone"], "place": pl["label"],
                     "birth_time_accuracy": "exact" if exact else "approximate"}
            k = run("birth_chart", {"who": {"birth": birth}})
            by = {g["graha"]: g for g in k["grahas"]}
            dasha = " / ".join(r["lord"] for r in (k["running_vimshottari"] or [])[:3]) or "—"
            if k["running_vimshottari"]:
                dasha += f" (→ {k['running_vimshottari'][0]['end'][:10]})"
            moon = by["Chandra"]
            nak, pada = moon["nakshatra"].split(" pada ")
            rel = _t("rel_ok" if k["reliability"]["lagna"] == "reliable" else "rel_weak", lang)
            reply = _t("kundali", lang, who=f"{d.isoformat()} {tm}, {pl['label']}", lagna=k["lagna"]["rashi"],
                       lagna_nak=k["lagna"]["nakshatra"], moon=moon["rashi"], nak=nak, pada=pada,
                       sun=by["Surya"]["rashi"], dasha=dasha, rel=rel)
            return reply + "\n" + _t("more", lang) + "\n" + _t("mode", lang), log
        if what == "panchang":
            pl = find_place(text)
            if not pl:
                return _t("need_place", lang), log
            on = find_date(text) or date.today()
            p = run("panchang", {"date": on.isoformat(), "latitude": pl["latitude"], "longitude": pl["longitude"],
                                 "timezone": pl["timezone"]})
            name = lambda v: v.get("name") if isinstance(v, dict) else v  # noqa: E731
            tithi = p.get("tithi") or {}
            reply = _t("panchang", lang, place=pl["label"], d=on.isoformat(),
                       tithi=f"{tithi.get('paksha', '')} {tithi.get('name', '')}".strip(),
                       vara=name(p.get("vara")), nak=name(p.get("nakshatra")), yoga=name(p.get("yoga")),
                       karana=name(p.get("karana")), rise=(p.get("sunrise") or {}).get("local", "")[11:16],
                       set=(p.get("sunset") or {}).get("local", "")[11:16])
            return reply + "\n" + _t("mode", lang), log
        if what == "numerology":
            nm, d = find_name(text), find_date(text)
            if not nm and not d:
                return _t("need_num", lang), log
            out = run("numerology", {"name": nm, "birth_date": d.isoformat() if d else None})
            parts = []
            if out.get("birth"):
                parts.append(f"Moolank {out['birth']['day_number']['single_digit']}")
                parts.append(f"Bhagyank {out['birth']['full_date_number']['single_digit']}")
            if out.get("name"):
                parts.append(f"Naamank {out['name']['all_letters']['single_digit']}")
            return _t("numerology", lang, x="; ".join(parts)) + "\n" + _t("mode", lang), log
    except ApiError as exc:
        log.append({"tool": "error", "label": exc.message[:120], "ok": False})
        return exc.message + "\n" + _t("mode", lang), log
    r = commands.resolve(conn, settings, owner_id, text[:200], lang if lang in ("en", "hi", "hinglish") else "en")
    hint = r.get("command") or (r.get("suggestions") or [None])[0]
    if hint:
        row = commands._row(hint, lang)
        return _t("section", lang, cmd=hint, what=row["what"]) + "\n" + _t("mode", lang), log
    return _t("unknown", lang) + "\n" + _t("mode", lang), log
