"""Personal backtest: do a person's own dated life events fall in the periods the tradition links with
them more often than chance would?

The rule is fixed in advance (written below, not tuned to the data):
  An event of a domain "fits" when the Vimshottari antardasha lord running on its date is linked to
  the domain's house: it rules the house, sits in it, or casts a full Parashari aspect on it.
  Houses are counted from the Lagna when the birth time is exact, otherwise from the Moon.

Chance level: the share of the person's adult life (from age 16 to today) during which the
antardasha lord is linked to that house, computed exactly from the dasha dates, not by sampling.
Under "no effect", the number of fitting events follows a binomial distribution with that share.
The one-sided p-value is P(X >= hits). Several domains are tested, so a Bonferroni-adjusted value is
also given. With a handful of events no conclusion is possible either way; one person's history
cannot establish or refute the tradition, and coincidences are expected.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone

from astrology_engine.analysis import ASPECTS
from astrology_engine.constants import SIGN_LORDS
from core.errors import invalid
from services import charts

DOMAINS = {  # domain -> houses the tradition associates with it
    "career": (10,), "marriage": (7,), "children": (5,), "education": (4, 5), "money": (2, 11), "property": (4,),
    "health": (6,), "travel": (9, 12), "loss": (8, 12), "siblings": (3,), "parents": (4, 9),
}
DOMAIN_NAMES = {"career": ("Career / job", "Naukri / kaam", "नौकरी / काम"), "marriage": ("Marriage", "Vivaah", "विवाह"),
                "children": ("Children", "Santaan", "संतान"), "education": ("Education", "Shiksha", "शिक्षा"),
                "money": ("Money", "Dhan", "धन"), "property": ("Home / property", "Ghar / sampatti", "घर / संपत्ति"),
                "health": ("Health", "Sehat", "सेहत"), "travel": ("Travel / abroad", "Yatra / videsh", "यात्रा / विदेश"),
                "loss": ("Loss / setback", "Haani / rukawat", "हानि / रुकावट"), "siblings": ("Siblings", "Bhai-behan", "भाई-बहन"),
                "parents": ("Parents", "Mata-pita", "माता-पिता")}
MIN_EVENTS = 5
VERDICTS = {"few": ("too few events to judge", "faisle ke liye ghatnayein kam hain", "फ़ैसले के लिए घटनाएँ कम हैं"),
            "more": ("more fits than chance would give (adjusted p < 0.05)", "sanyog se zyada fit (adjusted p < 0.05)",
                     "संयोग से ज़्यादा फ़िट (समायोजित p < 0.05)"),
            "none": ("no more fits than chance would give", "sanyog se zyada fit nahi", "संयोग से ज़्यादा फ़िट नहीं")}
BOUNDARY = ("One person's history cannot prove or disprove the tradition. A low p-value can still be chance, and the rule here is "
            "one of many possible readings. Use it to look honestly, not to decide.",
            "Ek vyakti ki zindagi se parampara na saabit hoti hai na galat. Kam p-value bhi sanyog ho sakta hai, aur yeh niyam kai "
            "padhaiyon mein se ek hai. Ise imaandaari se dekhne ke liye lijiye, faisle ke liye nahi.",
            "एक व्यक्ति की ज़िंदगी से परंपरा न साबित होती है न ग़लत। कम p-value भी संयोग हो सकता है, और यह नियम कई "
            "पढ़ाइयों में से एक है। इसे ईमानदारी से देखने के लिए लीजिए, फ़ैसले के लिए नहीं।")
FROM = {"Lagna": ("Lagna", "Lagna", "लग्न"), "Moon": ("Moon (birth time not exact)", "Chandra (janm samay pakka nahi)", "चंद्र (जन्म समय पक्का नहीं)")}


def _sign(lon: float) -> int:
    return int(lon % 360 // 30)


def linked_grahas(natal: dict, houses: tuple[int, ...], from_lagna: bool) -> set[str]:
    base = _sign(natal["lagna"]["longitude"]) if from_lagna else _sign(next(g["longitude"] for g in natal["grahas"] if g["name"] == "Chandra"))
    out = set()
    for h in houses:
        s = (base + h - 1) % 12
        out.add(SIGN_LORDS[s])
        for g in natal["grahas"]:
            gs = _sign(g["longitude"])
            if gs == s:
                out.add(g["name"])
            if g["name"] in ASPECTS and any((gs + n - 1) % 12 == s for n in ASPECTS[g["name"]]):
                out.add(g["name"])
    return out


def _dt(s: str) -> datetime:
    return datetime.strptime(s[:16], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)


def _antardashas(natal: dict) -> list[tuple[datetime, datetime, str, str]]:
    return [(_dt(a["start"]), _dt(a["end"]), m["lord"], a["lord"]) for m in natal["vimshottari_dasha"]["mahadashas"] for a in m["antardashas"]]


def binom_tail(k: int, n: int, p: float) -> float:
    """P(X >= k) for X ~ Binomial(n, p)."""
    return min(1.0, sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1)))


def run(birth: dict, events: list[dict], today: date | None = None, lang: str = "en") -> dict:
    today = today or date.today()
    natal = charts.calculate(birth)
    from_lagna = natal["birth_time_confidence"]["lagna"] == "reliable"
    ads = _antardashas(natal)
    born = birth["birth_date"]
    start = datetime(born.year + 16, born.month, min(born.day, 28), tzinfo=timezone.utc)
    end = datetime(today.year, today.month, today.day, tzinfo=timezone.utc)
    if end <= start:
        raise invalid("The person must be at least 16 years old for a backtest", "birth_date")
    li = {"en": 0, "hinglish": 1, "hi": 2}.get(lang, 0)
    by_domain: dict[str, list[dict]] = {}
    for e in events:
        d, dom = e["on"], e["domain"]
        if dom not in DOMAINS:
            raise invalid(f"Unknown domain {dom!r}", "events")
        if not (born < d <= today):
            raise invalid("Every event date must be after the birth date and not in the future", "events")
        by_domain.setdefault(dom, []).append(e)
    results, tests = [], 0
    for dom, evs in by_domain.items():
        linked = linked_grahas(natal, DOMAINS[dom], from_lagna)
        covered = sum(((min(b, end) - max(a, start)).total_seconds() for a, b, _, lord in ads
                       if lord in linked and b > start and a < end), 0.0)
        p0 = covered / (end - start).total_seconds()
        rows, hits = [], 0
        for e in evs:
            t = datetime(e["on"].year, e["on"].month, e["on"].day, 12, tzinfo=timezone.utc)
            cur = next(((m, a) for a0, b0, m, a in ads if a0 <= t < b0), (None, None))
            fit = cur[1] in linked
            hits += fit
            rows.append({"on": e["on"].isoformat(), "text": (e.get("text") or "")[:120], "mahadasha": cur[0], "antardasha": cur[1], "fits": fit})
        n = len(evs)
        counted = [r for r in rows if r["on"] >= start.date().isoformat()]
        n_c, hits_c = len(counted), sum(r["fits"] for r in counted)
        p = binom_tail(hits_c, n_c, p0) if n_c else None
        tests += 1 if n_c else 0
        results.append({"domain": dom, "name": DOMAIN_NAMES[dom][li], "houses": list(DOMAINS[dom]), "linked_grahas": sorted(linked),
                        "events": n, "events_counted": n_c, "fits": hits_c, "chance_share": round(p0, 3),
                        "expected_by_chance": round(n_c * p0, 2), "p_value": None if p is None else round(p, 4), "rows": rows,
                        "enough_events": n_c >= MIN_EVENTS})
    for r in results:
        r["p_value_adjusted"] = None if r["p_value"] is None else round(min(1.0, r["p_value"] * max(tests, 1)), 4)
        key = "few" if not r["enough_events"] else "more" if r["p_value_adjusted"] < 0.05 else "none"
        r["verdict_code"], r["verdict"] = key, VERDICTS[key][li]
    return {"category": "PERSONAL BACKTEST", "houses_counted_from": FROM["Lagna" if from_lagna else "Moon"][li],
            "window": {"from": start.date().isoformat(), "to": end.date().isoformat()}, "results": results,
            "rule": __doc__.split("The rule is fixed in advance (written below, not tuned to the data):")[1].split("Chance level:")[0].strip(),
            "method": "Chance share from exact dasha dates; one-sided binomial p-value; Bonferroni adjustment over the domains tested. "
                      f"Domains with fewer than {MIN_EVENTS} adult events are shown but not judged.",
            "boundary": BOUNDARY[li]}
