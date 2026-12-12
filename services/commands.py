"""Spec §34 command routes (`/kundali`, `/panchang`, `/predict`, ...) and their plain-language equivalents.

A command never runs anything by itself. It is resolved to the page section that does the work, together with
an honest state: ``available``, ``partial`` (what is and is not there) or ``unavailable`` (which prerequisite is
missing). Commands do not imply that a capability exists. Destructive commands only point to the page, where the
usual confirmation applies.
"""
from __future__ import annotations

import re
import sqlite3

from core.config import Settings
from services import runtime
from services.commands_i18n import say

A, P, U = "available", "partial", "unavailable"

# name: (tab, state, what it does, note on limits or prerequisites, aliases, destructive)
COMMANDS: dict[str, tuple[str, str, str, str, tuple[str, ...], bool]] = {
    "/start": ("home", A, "Home page with the day's Panchang and shortcuts", "", ("shuru", "home", "start"), False),
    "/help": ("home", A, "What each section does; this command list", "", ("help", "madad", "sahayata"), False),
    "/system-status": ("system", A, "Server, database, index and worker health", "", ("system", "status"), False),
    "/release-status": ("system", A, "App version, schema version and last test run", "", ("version", "release"), False),
    "/research": ("knowledge", A, "Search the uploaded books with citations", "", ("khoj", "search", "research"), False),
    "/add-knowledge": ("knowledge", A, "Upload a book or note you have the right to use", "", ("kitaab", "book", "upload"), False),
    "/analyze-file": ("knowledge", A, "Read a file into the library (PDF, DOCX, EPUB, TXT and more)", "", ("file",), False),
    "/analyze-url": ("knowledge", A, "Add a source from a web page", "", ("url", "link", "website"), False),
    "/learn-book": ("knowledge", P, "Index a book and, with an AI provider, extract candidate claims for review",
                    "Indexing works without AI; claim extraction needs an AI provider and your spend approval in Setup.",
                    ("book padho", "learn book"), False),
    "/learn-playlist": ("knowledge", U, "Learn from a YouTube playlist",
                        "Not built: playlist and video ingestion need speech-to-text, which needs a model download "
                        "you have not approved.", ("playlist", "youtube", "video"), False),
    "/knowledge-status": ("knowledge", A, "Books, passages and index coverage", "", ("library status",), False),
    "/knowledge-graph": ("graph", A, "Entities and links taken from reviewed claims", "", ("graph",), False),
    "/knowledge-conflicts": ("graph", A, "Claims that contradict each other, recorded or found within one school",
                             "Nothing is resolved automatically; different schools are listed as alternatives.",
                             ("conflict", "virodh"), False),
    "/review-rule": ("rules", A, "Review, accept or reject rules taken from sources", "", ("rule", "niyam"), False),
    "/create-persona": ("personas", A, "Add a person with consent", "", ("persona", "vyakti", "profile"), False),
    "/update-persona": ("personas", A, "Add a new version of a person's details", "", ("update persona",), False),
    "/persona-history": ("personas", A, "Versions, life events and timeline of a person", "", ("history", "itihas"), False),
    "/export-persona": ("personas", A, "Download everything stored about a person", "", ("export persona",), False),
    "/delete-persona": ("personas", A, "Delete a person and all linked records",
                        "Opens the persona page; deletion asks for confirmation there.", ("delete persona",), True),
    "/kundali": ("kundali", A, "Birth chart: grahas, bhavas, vargas, dashas, drishti", "",
                 ("kundali", "kundli", "janam kundali", "janampatri", "patri", "birth chart", "horoscope"), False),
    "/varga": ("kundali", A, "Divisional charts D1 to D60", "", ("varga", "navamsa", "d9"), False),
    "/dasha": ("kundali", A, "Vimshottari, Yogini and Ashtottari dasha periods", "", ("dasha", "mahadasha"), False),
    "/transit": ("kundali", A, "Gochar (transits) over the birth chart and Sade Sati", "", ("gochar", "transit", "sade sati"), False),
    "/panchang": ("home", A, "Tithi, vaar, nakshatra, yoga, karana, Rahu Kalam, Choghadiya", "",
                  ("panchang", "aaj ka din", "tithi", "muhurat", "muhurta"), False),
    "/rectify-birth-time": ("kundali", P, "Narrow down an uncertain birth time",
                            "Shows how the chart changes across the stated uncertainty. Fitting the time to dated life "
                            "events is not built: it needs timing rules from a source text.", ("rectify", "janm samay"), False),
    "/palmistry": ("samudrika", A, "Palm reading by picture questions", "No photo is processed.", ("palm", "hast rekha", "haath"), False),
    "/samudrika": ("samudrika", A, "Samudrika and face reading by picture questions", "No photo is processed.",
                   ("samudrika", "face", "chehra", "mukh"), False),
    "/vastu": ("vastu", A, "Vastu check of rooms, entrance and plot", "", ("vastu", "ghar", "makaan"), False),
    "/numerology": ("ank", A, "Name and birth numbers, cycles, Lo Shu grid", "", ("ank", "numerology", "mulank", "bhagyank"), False),
    "/blind-analysis": ("research", U, "Analysis without seeing the person's identity, judged later",
                        "Not built: needs the agent registry and AI providers (spec C-01).", ("blind",), False),
    "/expert-council": ("research", U, "Several AI agents compare readings",
                        "Not built: needs several AI providers and your spend approval (spec C-01).", ("council",), False),
    "/predict": ("forecasts", P, "Register a forecast with a deadline and a probability, then score it",
                 "The app records and scores forecasts; it does not make predictions by itself.",
                 ("predict", "bhavishya", "forecast"), False),
    "/simulate": ("whatif", P, "Arithmetic what-if (savings grown under numbers you state)",
                  "Probabilistic simulation is not built: no data justifies any distribution (spec S-02).",
                  ("simulate",), False),
    "/what-if": ("whatif", P, "Savings arithmetic under numbers you state",
                 "Arithmetic only: no probability and no chart is used.", ("what if", "agar", "bachat"), False),
    "/verify-prediction": ("forecasts", A, "Record what happened for a registered forecast", "", ("verify", "nateeja"), False),
    "/learn-from-outcome": ("learning", P, "Feedback and outcome records",
                            "Stored and counted; nothing is retrained automatically.", ("feedback", "seekho"), False),
    "/accuracy-report": ("research", A, "Brier scores, personal and group backtests", "", ("accuracy", "backtest", "sahi"), False),
    "/research-lab": ("research", A, "Studies, preregistration, group backtest", "", ("lab", "study"), False),
    "/full-analysis": ("report", A, "One report combining every discipline", "", ("full report", "poori report", "meri report"), False),
    "/generate-report": ("reports", P, "Saved reports in Hinglish, English or Hindi, with CSV export",
                         "No PDF file is made yet; use the browser's print-to-PDF.", ("report",), False),
    "/export-knowledge": ("graph", A, "Download the knowledge graph (entities, claims, links)", "",
                          ("export knowledge",), False),
    "/build-project": ("system", U, "Developer workflow",
                       "Runs in the code repository with a developer, not from this page.", (), False),
    "/continue-development": ("system", U, "Developer workflow",
                              "Runs in the code repository with a developer, not from this page.", (), False),
    # Sections of the app that the spec's list does not name
    "/milan": ("milan", A, "Kundali matching (Ashtakoota) for two people", "",
               ("milan", "gun milan", "matching", "shaadi", "vivah"), False),
    "/lal-kitab": ("lalkitab", A, "Lal Kitab houses and stated remedies", "", ("lal kitab",), False),
    "/ratna": ("ratna", A, "Gemstones named in the texts for each graha", "", ("ratna", "gem", "stone"), False),
    "/psychology": ("mann", A, "Big Five questionnaire (10 or 50 items)", "", ("mann", "psychology", "aadat", "swabhav"), False),
    "/chat": ("chat", A, "Ask anything in your own language; the assistant runs the app's calculations",
              "Needs a Claude key, the 'assistant_chat' purpose and a monthly budget in Setup.",
              ("chat", "poochho", "puchho", "ask", "sawaal"), False),
    "/setup": ("setup", A, "Keys, AI policy, switches and backups", "", ("setup", "settings"), False),
}


QUESTION_WORDS = {"kab", "kya", "kyaa", "kaise", "kaisa", "kaisi", "kyun", "kyon", "kaun", "kaunsa", "kaunsi", "kitna",
                  "kitne", "hoga", "hogi", "honge", "when", "what", "how", "why", "which", "will", "should",
                  "कब", "क्या", "कैसे", "कैसा", "कैसी", "क्यों", "कौन", "कितना", "होगा", "होगी"}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


LANGS = ("hinglish", "en", "hi")


def _row(name: str, lang: str = "en", state: str | None = None, note: str | None = None) -> dict:
    tab, st, what, lim, aliases, destructive = COMMANDS[name]
    return {"command": name, "tab": tab, "state": state or st, "what": say(what, lang),
            "note": say(note if note is not None else lim, lang), "aliases": list(aliases), "destructive": destructive}


def _dynamic(conn: sqlite3.Connection, settings: Settings, owner_id: str, name: str, lang: str = "en") -> dict:
    if name == "/analyze-url" and not runtime.effective(conn, settings, owner_id).enable_url_ingestion:
        return _row(name, lang, U, "Switched off. Turn on 'Add sources from web pages' in Setup.")
    return _row(name, lang)


def listing(conn: sqlite3.Connection, settings: Settings, owner_id: str, lang: str = "en") -> dict:
    rows = [_dynamic(conn, settings, owner_id, n, lang) for n in COMMANDS]
    return {"commands": rows, "counts": {s: sum(r["state"] == s for r in rows) for s in (A, P, U)},
            "note": "A command opens the section that does the work. It never runs or deletes anything by itself."}


def resolve(conn: sqlite3.Connection, settings: Settings, owner_id: str, text: str, lang: str = "en") -> dict:
    """Exact command, then a command without its slash, then the longest alias found in the text."""
    t = _norm(text)
    if not t:
        return {"found": False, "query": text, "suggestions": []}
    first = t.split(" ")[0]
    for cand in (first, "/" + first.lstrip("/")):
        if cand in COMMANDS:
            return {"found": True, "query": text, **_dynamic(conn, settings, owner_id, cand, lang)}
    question = "?" in t or bool(QUESTION_WORDS & set(re.findall(r"\w+", t)))
    best, best_len = None, 0
    for name, (_, _, _, _, aliases, _) in COMMANDS.items():
        for a in aliases:
            if re.search(r"(^|\W)" + re.escape(a) + r"($|\W)", t) and len(a) > best_len:
                best, best_len = name, len(a)
    if question:
        # a question ("meri shaadi kab hogi?") is for the chat assistant; the matching section is only a hint
        return {"found": False, "query": text, "ask_chat": True, "suggestions": [best] if best else []}
    if best:
        return {"found": True, "query": text, **_dynamic(conn, settings, owner_id, best, lang)}
    if first.startswith("/"):
        # a partly typed command: everything that starts with it ("/" alone lists the first few)
        sugg = [n for n in COMMANDS if n.startswith(first)][:8]
        return {"found": False, "query": text, "suggestions": sugg}
    words = set(re.findall(r"\w+", t))
    sugg = [n for n in COMMANDS if words & set(re.findall(r"\w+", n))][:5]
    return {"found": False, "query": text, "suggestions": sugg}
