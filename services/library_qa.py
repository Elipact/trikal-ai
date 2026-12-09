"""Ask the library: a question answered only from passages of the owner's own sources, with citations.

1. The chosen AI turns the question into a few search queries (English and romanised Sanskrit/Hindi
   terms), because the search itself matches words and spelling, not meaning, and a Hindi question
   would otherwise miss an English book.
2. The library is searched with every query; the best passages (at most eight) are numbered.
3. The AI answers from those passages only, putting [n] after each statement.
4. The app checks the answer: every [n] must be one of the passages given, and every quoted phrase
   must occur word for word in one of them. Whatever fails is shown, not hidden.

Both AI calls are ordinary gateway requests: policy, purpose (`library_qa`), budget and ledger apply.
"""
from __future__ import annotations

import json
import re
import sqlite3

from core import db
from core.errors import invalid
from services import ai_gateway, retrieval

PURPOSE = "library_qa"
MAX_PASSAGES = 8
PER_QUERY = 6
MAX_CONTEXT_CHARS = 14000
LANGS = ai_gateway.CHART_LANGUAGES


def _expansion_prompt(question: str) -> str:
    return "\n".join([
        "Turn the QUESTION into search queries for a keyword search over books on Jyotish and related subjects.",
        "Give 3 to 6 short queries: the main terms in English, and the same ideas as romanised Sanskrit/Hindi "
        "technical terms (for example: Lagna, bhava, graha, yoga, dasha, nakshatra, rashi, drishti).",
        'Answer with JSON only: {"queries": ["...", "..."]}',
        "QUESTION:", "<<<", question, ">>>",
    ])


def _answer_prompt(question: str, numbered: str, language: str) -> str:
    return "\n".join([
        "You answer questions about the owner's own books. Use ONLY the numbered PASSAGES below.",
        f"Write in {LANGS[language]}.",
        "Rules:",
        "1. Every statement must end with the passage number(s) it comes from, like [2] or [1][3].",
        "2. When you report what a book says, quote its words exactly inside double quotes, followed by the [n].",
        "3. If the passages do not answer the question, say so plainly and stop. Do not fill gaps from your own knowledge.",
        "4. If passages disagree, show both, each with its [n]. Do not decide which tradition is right.",
        "5. Do not make predictions about any person.",
        "QUESTION:", question,
        "PASSAGES:", numbered,
    ])


def _queries(reply: str, question: str) -> list[str]:
    out = [question]
    try:
        text = reply[reply.find("{"): reply.rfind("}") + 1]
        for q in json.loads(text).get("queries", [])[:6]:
            if isinstance(q, str) and 2 <= len(q.strip()) <= 120 and q.strip() not in out:
                out.append(q.strip())
    except (ValueError, AttributeError):
        pass
    return out


# Words that carry no topic in a question (English, Hinglish, Hindi). Removing them gives a second,
# keyword-style search, so "What does the book say about X?" finds passages about X without any AI call.
_FILLER = frozenset("""a an the of in on at to for from by with about into is are was were be been do does did what which who whom
whose when where why how say says said tell tells told give gives mean means meaning explain describe according book books text
passage author write writes written wrote there this that these those it its and or as can could should would will please me my
kya kaun kab kahan kyon kyun kaise kaisa kaisi kitna kitne ka ki ke ko se mein me par hai hain tha thi the ho hota hoti hote
aur ya bhi yeh ye woh wo is us in un kitaab kitab likha likhi kehta kehti kehte batao bataiye bare baare anusaar
क्या कौन कब कहाँ कहां क्यों कैसे कैसा कैसी कितना कितने का की के को से में पर है हैं था थी थे हो होता होती होते और या भी यह वह इस उस
किताब लिखा लिखी कहता कहती कहते बताओ बताइए बारे अनुसार""".split())


def content_query(question: str) -> str:
    """The question's topic words, in order, without filler words. Empty if nothing is left."""
    from services import embedding
    kept = [w for w in embedding.words(question) if w not in _FILLER and len(w) > 1]
    return " ".join(dict.fromkeys(kept))[:200]


def _passages(conn, owner_id: str, queries: list[str], source_ids: set[str] | None) -> list[dict]:
    best: dict[int, dict] = {}
    for q in queries:
        # With a source filter, look deeper: the chosen book's passages may rank below other books'.
        hits = retrieval.search(conn, owner_id, q, "hybrid", 50 if source_ids else PER_QUERY)
        if source_ids:
            hits = [h for h in hits if h["source_id"] in source_ids][:PER_QUERY]
        for rank, hit in enumerate(hits):
            score = hit.get("score", 0) + (1.0 / (60 + rank) if q == queries[0] else 0)
            if hit["chunk_id"] not in best or best[hit["chunk_id"]]["_score"] < score:
                best[hit["chunk_id"]] = {**hit, "_score": score}
    ranked = sorted(best.values(), key=lambda h: -h["_score"])
    chosen, total = [], 0
    for h in ranked:
        if len(chosen) >= MAX_PASSAGES or total + len(h["body"]) > MAX_CONTEXT_CHARS:
            break
        chosen.append(h)
        total += len(h["body"])
    return chosen


def _flat(t: str) -> str:
    return " ".join(str(t).split()).lower()


def _letters(t: str) -> str:
    """Only letters, combining marks and digits, case-folded (so Devanagari vowel signs are kept)."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKC", str(t)).casefold() if unicodedata.category(c)[0] in "LMN")


def check_answer(answer: str, passages: list[dict]) -> dict:
    n = len(passages)
    cited = sorted({int(x) for x in re.findall(r"\[(\d{1,2})\]", answer)})
    bodies = [_flat(p["body"]) for p in passages]
    # Scanned books break words at line ends ("influ-\nences") and vary in punctuation. A quotation
    # counts as found when it matches exactly, or when its letters and digits match in the same
    # order (nothing but punctuation, spacing and line breaks may differ). Wording is never ignored.
    letters = [_letters(p["body"]) for p in passages]
    quotes = [q for q in re.findall(r"[\"“]([^\"”]{12,400})[\"”]", answer)]
    verified, missing = [], []
    for q in quotes:
        found = any(_flat(q) in b for b in bodies) or (len(_letters(q)) >= 12 and any(_letters(q) in b for b in letters))
        (verified if found else missing).append(q)
    return {"cited": [c for c in cited if 1 <= c <= n], "invalid_citations": [c for c in cited if not 1 <= c <= n],
            "quotes_verified": verified, "quotes_not_found": missing,
            "has_citations": bool(cited)}


def ask(conn: sqlite3.Connection, owner_id: str, question: str, language: str, provider: str,
        source_ids: list[str] | None = None, expand: bool = True) -> dict:
    question = (question or "").strip()
    if not 3 <= len(question) <= 1000:
        raise invalid("The question must be 3 to 1000 characters", "question")
    if language not in LANGS:
        raise invalid(f"language must be one of {sorted(LANGS)}", "language")
    if provider not in ai_gateway.PROVIDERS:
        raise invalid("Choose an automated provider in the Setup tab", "provider")
    cost, request_ids = 0.0, []
    queries = [question]
    if expand:
        r = ai_gateway.prepare_text(conn, owner_id, PURPOSE, provider, "search terms: " + question[:170],
                                    question, _expansion_prompt(question))
        out = ai_gateway.send(conn, owner_id, r["id"])
        request_ids.append(r["id"])
        cost += out["cost"]
        if out["status"] == "answered":
            queries = _queries(out["response"] or "", question)
    topic = content_query(question)
    if topic and topic.casefold() not in {q.casefold() for q in queries}:
        queries.insert(1, topic)
    passages = _passages(conn, owner_id, queries, set(source_ids) if source_ids else None)
    base = {"question": question, "search_queries": queries, "request_ids": request_ids}
    if not passages:
        return {**base, "answer": None, "passages": [], "cost": round(cost, 6),
                "message": "No passage in your library matched this question, so nothing was sent for an answer. "
                           "Try other words, or add a book that covers it."}
    numbered = "\n\n".join(f"[{i}] {p['title']} — {p['locator']}\n{ai_gateway.redact(p['body'])[0]}"
                           for i, p in enumerate(passages, 1))
    r = ai_gateway.prepare_text(conn, owner_id, PURPOSE, provider, "question: " + question[:180], numbered,
                                _answer_prompt(question, numbered, language))
    out = ai_gateway.send(conn, owner_id, r["id"])
    request_ids.append(r["id"])
    cost += out["cost"]
    listed = [{"n": i, "title": p["title"], "locator": p["locator"], "source_id": p["source_id"],
               "chunk_id": p["chunk_id"], "preview": p["body"][:400]} for i, p in enumerate(passages, 1)]
    if out["status"] != "answered":
        return {**base, "answer": None, "passages": listed, "cost": round(cost, 6),
                "message": "The AI did not answer: " + (out.get("failure") or out["status"])}
    answer = out["response"] or ""
    return {**base, "answer": answer, "passages": listed, "checks": check_answer(answer, passages),
            "cost": round(cost, 6), "provider": provider,
            "label": "AI answer built only from the passages listed. Check each [n] against its passage."}


def history(conn: sqlite3.Connection, owner_id: str, limit: int = 30) -> list[dict]:
    rows = db.rows(conn, """SELECT id, locator, provider, status, cost, created_at, response FROM ai_requests
                            WHERE owner_id=? AND purpose=? AND locator LIKE 'question: %'
                            ORDER BY created_at DESC LIMIT ?""", (owner_id, PURPOSE, limit))
    return [{"id": r["id"], "question": r["locator"][len("question: "):], "provider": r["provider"],
             "status": r["status"], "cost": r["cost"], "created_at": r["created_at"],
             "answer_preview": (r["response"] or "")[:300]} for r in rows]
