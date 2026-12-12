"""The single gate for anything that would be shown to an AI model (Phase 11 groundwork).

What exists:
- A request is *prepared*: one passage of one of the owner's sources, with e-mail addresses and
  long digit runs masked, wrapped in a fixed instruction. The exact text is stored and hashed
  before anything else happens, and can be read in full.
- Provider "manual": the software sends nothing. The owner copies the prepared text into any
  assistant they choose and pastes the reply back. That act is the owner's own.
- Automated providers go through `send()`, which checks the owner's policy (automated sending
  allowed, purpose allowed) and the monthly budget before calling the provider, and records the
  cost. The owner chose Claude (services/ai_providers.py). The policy starts with automated
  sending off, no purpose allowed and a budget of 0, so nothing is sent until the owner sets them.
- Second purpose, allowed by the owner: a plain-language explanation of a chart's calculated
  facts. Only signs, houses, nakshatras, dignity, retrograde flags and full aspects are sent; no
  name, birth date, time, place, degrees or dasha dates. Those positions still narrow down the
  birth date and time, which the status text says.
- A reply is never trusted. Each proposed claim must use a relation, entity types and a claim
  type from the ontology, and must quote the passage word for word; otherwise it cannot be
  accepted. An accepted proposal becomes an ordinary *candidate* claim, which still needs the
  owner's review like any other.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from typing import Protocol

from core import db
from core.errors import ApiError, conflict, invalid, not_found
from services import graph, ontology

PURPOSES = {
    "claim_extraction": "Propose candidate claims that one passage of a source states, each with a verbatim quote",
    "book_extraction": "Process one passage of a book: propose candidate claims and candidate rules (in the "
                       "app's rule language), each with a verbatim quote",
    "library_qa": "Answer a question from numbered passages of the owner's library, citing each passage",
    "chart_explanation": "Explain in plain language what a chart's calculated facts mean as terms (no predictions, "
                         "no traditional meanings); no name, birth date, time or place is included",
    "assistant_chat": "Chat assistant: your messages and the results of the app's calculations it asks for (birth "
                      "details you type, and a persona's details only if that persona allows external_providers)",
}
CHART_LANGUAGES = {"hinglish": "Hinglish (Hindi in Latin letters)", "en": "English", "hi": "Hindi in Devanagari script"}
MAX_PASSAGE_CHARS = 6000
MAX_PROPOSALS = 50
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_DIGITS = re.compile(r"(?<!\d)(?:\d[\s-]?){9,}\d(?!\d)")


class Provider(Protocol):
    name: str

    def estimate_cost(self, prompt: str) -> float: ...

    def send(self, prompt: str) -> tuple[str, float]:
        """Returns (reply text, actual cost in the policy's currency)."""


def _default_providers() -> dict[str, Provider]:
    out: dict[str, Provider] = {}
    try:
        from services.ai_providers import ClaudeProvider
        out["claude"] = ClaudeProvider()
    except ImportError:              # the Anthropic SDK is optional
        pass
    from services.ai_providers_http import DeepSeekProvider, OpenRouterProvider
    out["deepseek"] = DeepSeekProvider()
    out["openrouter"] = OpenRouterProvider()
    return out


def provider_config(conn: sqlite3.Connection, owner_id: str, name: str) -> dict:
    row = db.one(conn, "SELECT value FROM owner_settings WHERE owner_id=? AND key=?", (owner_id, "ai_config_" + name))
    try:
        return json.loads(row["value"]) if row else {}
    except ValueError:
        return {}


def _configured(conn: sqlite3.Connection, owner_id: str, name: str):
    provider = PROVIDERS[name]
    if hasattr(provider, "configure"):
        provider.configure(provider_config(conn, owner_id, name))
    return provider


PROVIDERS: dict[str, Provider] = _default_providers()


def redact(text: str) -> tuple[str, int]:
    """Mask e-mail addresses and runs of ten or more digits (phone, account and ID numbers)."""
    n = 0

    def mask(_m) -> str:
        nonlocal n
        n += 1
        return "[REDACTED]"
    return _DIGITS.sub(mask, _EMAIL.sub(mask, text)), n


def _prompt(passage: str, title: str, locator: str) -> str:
    return "\n".join([
        "You are helping to index a text. Read the PASSAGE and list the claims it states.",
        "Rules:",
        "1. Report only what the passage itself says. Do not add knowledge from anywhere else.",
        "2. Every claim needs a QUOTE copied word for word from the passage that supports it.",
        "3. If the passage states nothing that fits, return an empty list.",
        "4. Answer with a JSON array only, no other text. Each item:",
        '   {"subject": {"type": T, "name": N}, "predicate": R, "predicate_label": L or null,',
        '    "object": {"type": T, "name": N}, "claim_type": C, "quote": Q}',
        "T is one of: " + ", ".join(ontology.KNOWLEDGE_ENTITY_TYPES),
        "R is one of: " + ", ".join(ontology.RELATIONS) + " (ASSOCIATED_WITH needs predicate_label: the passage's own wording)",
        "C is one of: " + ", ".join(ontology.CLAIM_TYPES),
        f"SOURCE: {title} — {locator}",
        "PASSAGE:",
        "<<<", passage, ">>>",
    ])


def _rule_language() -> list[str]:
    from astrology_engine import rule_engine as E
    lines = ["RULE LANGUAGE (the only form a condition may take):",
             'A condition is a JSON tree. Inner nodes: {"op": "all"|"any"|"not", "args": [ ... ]} ("not" has exactly one arg).',
             'Leaves: {"pred": NAME, ...arguments}. Allowed predicates:']
    for name, spec in E.PREDICATES.items():
        if name == "rule_ref":
            continue
        args = ", ".join(f"{a}: {k}" for a, k in spec["args"].items())
        lines.append(f"- {name}({args}) — {spec['doc']}")
    lines += [f"Argument values: graha = one of {', '.join(E.GRAHAS)}; signs = list of {', '.join(E.RASHIS)}; "
              f"houses = list of numbers 1-12; house = one number 1-12; nakshatras = list of {', '.join(E.NAKSHATRAS)}; "
              f"dignity = one of {', '.join(E.DIGNITIES)}; chart = one of {', '.join(E.CHARTS)} (default D1); "
              "ref = 'lagna' or a graha; degree = number 0-30; orb = number above 0 up to 180; pair = two different grahas; "
              "an argument ending in ? may be left out.",
              'Example: {"op": "all", "args": [{"pred": "graha_in_house", "graha": "Guru", "houses": [1, 4, 7, 10], '
              '"from": "Chandra"}, {"op": "not", "args": [{"pred": "graha_dignity", "graha": "Guru", "dignity": "debilitated"}]}]}']
    return lines


SUBJECTS = {
    "jyotish": ("Vedic astrology (Jyotish)", True, "Typical entities: Graha, Rashi, Bhava, Nakshatra, Yoga, Dosha, Dasha, Karaka."),
    "lal_kitab": ("Lal Kitab", True, "Lal Kitab counts houses from a fixed Mesha first house; say so in a claim when the "
                                     "passage depends on it. Remedies (upay) are claims with ASSOCIATED_WITH, never rules."),
    "panchang": ("Panchang, astronomy and muhurta", False, "Typical entities: Formula, Value, Concept (tithi, karana, "
                                                           "yoga, nakshatra), Text. Calculation definitions use claim type "
                                                           "calculation-definition."),
    "numerology": ("Numerology", False, "Typical entities: Value (a number), Concept (a letter, a name number), Text."),
    "palmistry": ("Palmistry and Samudrika", False, "Typical entities: Concept (a line, mount or mark), Value, Text."),
    "face_reading": ("Face reading", False, "Typical entities: Concept (a facial feature), Text."),
    "vastu": ("Vastu", False, "Typical entities: Concept (a direction, room, element), Value (a measure), Text."),
    "psychology": ("Psychology", False, "Typical entities: Concept (a construct, trait or theory), Study, Evidence. "
                                        "Use empirical-finding only for results the passage reports from research."),
    "scripture": ("Vedas, Upanishads, Itihasa and Purana", False, "Typical entities: Concept, Text, Passage."),
    "ayurveda": ("Ayurveda", False, "Typical entities: Concept (a dosha, dhatu, substance), Text."),
    "gemology": ("Gemology", False, "Typical entities: Concept (a gem or property), Value (a measured property), Study."),
    "yoga": ("Yoga", False, "Typical entities: Concept (a practice or state), Text."),
    "other": ("Other", False, ""),
}


def _book_prompt(passage: str, title: str, locator: str, school: str | None, subject: str = "jyotish") -> str:
    label, rules_ok, hint = SUBJECTS.get(subject, SUBJECTS["jyotish"])
    if not rules_ok:
        return "\n".join([
            f"You are helping to index a book on {label}. Read the PASSAGE. Report only what the passage itself states.",
            "Answer with ONE JSON object and nothing else: {\"claims\": [...], \"rules\": []}. The rules list must be empty "
            "for this kind of book.",
            "CLAIMS: relations the passage states between two things. Each item:",
            '  {"subject": {"type": T, "name": N}, "predicate": R, "predicate_label": L or null,',
            '   "object": {"type": T, "name": N}, "claim_type": C, "quote": Q}',
            "  T is one of: " + ", ".join(ontology.KNOWLEDGE_ENTITY_TYPES),
            "  R is one of: " + ", ".join(ontology.RELATIONS) + " (ASSOCIATED_WITH needs predicate_label: the passage's own wording)",
            "  C is one of: " + ", ".join(ontology.CLAIM_TYPES),
            "  " + hint,
            "Q must be copied word for word from the passage. Do not add knowledge from anywhere else. Do not predict.",
            f"SOURCE: {title} — {locator}" + (f" — tradition: {school}" if school else ""),
            "PASSAGE:", "<<<", passage, ">>>",
        ])
    return "\n".join([
        "You are helping to index a text on Jyotish. Read the PASSAGE. Report only what the passage itself states.",
        "Answer with ONE JSON object and nothing else: {\"claims\": [...], \"rules\": [...]}. Either list may be empty.",
        "",
        "CLAIMS: relations the passage states between two things. Each item:",
        '  {"subject": {"type": T, "name": N}, "predicate": R, "predicate_label": L or null,',
        '   "object": {"type": T, "name": N}, "claim_type": C, "quote": Q}',
        "  T is one of: " + ", ".join(ontology.KNOWLEDGE_ENTITY_TYPES),
        "  R is one of: " + ", ".join(ontology.RELATIONS) + " (ASSOCIATED_WITH needs predicate_label: the passage's own wording)",
        "  C is one of: " + ", ".join(ontology.CLAIM_TYPES),
        "",
        "RULES: conditions in a birth chart that the passage says produce a named yoga, dosha, strength or result. Each item:",
        '  {"title": short name, "kind": "yoga"|"dosha"|"strength"|"general", "condition": CONDITION, "quote": Q}',
        "  Only write a rule when the passage states the condition clearly enough to express in the language below. "
        "If a condition cannot be expressed exactly, leave that rule out — never approximate.",
        *("  " + x for x in _rule_language()),
        "",
        "For every claim and every rule, Q must be copied word for word from the passage.",
        "Do not add knowledge from anywhere else. Do not interpret or predict.",
        "  " + hint,
        f"SOURCE: {title} — {locator}" + (f" — tradition stated by the owner: {school}" if school else ""),
        "PASSAGE:",
        "<<<", passage, ">>>",
    ])


def _policy_row(conn: sqlite3.Connection, owner_id: str) -> dict:
    row = db.one(conn, "SELECT * FROM ai_policy WHERE owner_id=?", (owner_id,))
    if not row:
        return {"allow_automated": False, "allowed_purposes": [], "monthly_budget": 0.0, "currency": "USD",
                "updated_at": None}
    return {"allow_automated": bool(row["allow_automated"]), "allowed_purposes": json.loads(row["allowed_purposes"]),
            "monthly_budget": row["monthly_budget"], "currency": row["currency"], "updated_at": row["updated_at"]}


def month_spend(conn: sqlite3.Connection, owner_id: str, month: str | None = None) -> float:
    month = month or db.now()[:7]
    row = db.one(conn, "SELECT COALESCE(SUM(cost),0) AS s FROM ai_spend WHERE owner_id=? AND substr(at,1,7)=?",
                 (owner_id, month))
    return float(row["s"])


def _record_spend(conn: sqlite3.Connection, owner_id: str, request_id: str, provider: str, cost: float,
                  currency: str) -> None:
    """Append-only: survives deletion of the request and of its source (schema v15)."""
    if cost > 0:
        conn.execute("INSERT INTO ai_spend(id,owner_id,request_id,provider,cost,currency,at) VALUES(?,?,?,?,?,?,?)",
                     (db.new_id(), owner_id, request_id, provider, cost, currency, db.now()))


def status(conn: sqlite3.Connection, owner_id: str) -> dict:
    policy = _policy_row(conn, owner_id)
    ready = policy["allow_automated"] and policy["monthly_budget"] > 0 and policy["allowed_purposes"]
    return {
        "automated_providers": sorted(PROVIDERS),
        "provider_details": {k: {"model": getattr(_configured(conn, owner_id, k), "model", None),
                                 "currency": getattr(v, "currency", None)} for k, v in PROVIDERS.items()},
        "automated_providers_note": ("None configured: the software cannot send anything to an AI service."
                                     if not PROVIDERS else
                                     ("Configured and allowed by the AI policy. Each send still needs your click and must "
                                      "fit in what is left of the monthly budget." if ready else
                                      "Configured, but nothing is sent until the policy allows it: automated sending is "
                                      "off, no purpose is allowed, or the budget is 0.")),
        "credentials": "Read by the provider's SDK from ANTHROPIC_API_KEY or an `ant auth login` profile; never "
                       "stored or shown here. Checked only when something is actually sent.",
        "chart_privacy_note": "A chart explanation carries no name, birth date, time or place, but the positions "
                              "of the grahas and the Lagna still narrow the birth down to about a day and a couple "
                              "of hours. Treat it as personal data.",
        "manual_provider": "Always available. You copy the prepared text to an assistant of your choice and paste "
                           "the reply back; the software itself sends nothing.",
        "purposes": PURPOSES, "policy": policy,
        "spent_this_month": round(month_spend(conn, owner_id), 6),
        "what_is_sent": "Claim extraction: one passage of one source, with e-mail addresses and long digit runs "
                        "masked. Chart explanation: signs, houses, nakshatras, dignity and aspects only. Never "
                        "persona records, names or birth details.",
    }


def set_policy(conn: sqlite3.Connection, owner_id: str, allow_automated: bool, allowed_purposes: list[str],
               monthly_budget: float, currency: str) -> dict:
    unknown = sorted(set(allowed_purposes) - set(PURPOSES))
    if unknown:
        raise invalid(f"unknown purposes: {unknown}", "allowed_purposes")
    if not currency.isalpha() or not 3 <= len(currency) <= 8:
        raise invalid("currency must be a short code such as USD or INR", "currency")
    conn.execute("""INSERT INTO ai_policy(owner_id,allow_automated,allowed_purposes,monthly_budget,currency,updated_at)
                    VALUES(?,?,?,?,?,?) ON CONFLICT(owner_id) DO UPDATE SET allow_automated=excluded.allow_automated,
                    allowed_purposes=excluded.allowed_purposes, monthly_budget=excluded.monthly_budget,
                    currency=excluded.currency, updated_at=excluded.updated_at""",
                 (owner_id, int(allow_automated), json.dumps(sorted(set(allowed_purposes))), float(monthly_budget),
                  currency.upper(), db.now()))
    db.audit(conn, owner_id, "ai.policy.set", "ai_policy", owner_id,
             {"allow_automated": allow_automated, "purposes": sorted(set(allowed_purposes)), "monthly_budget": monthly_budget})
    return _policy_row(conn, owner_id)


def passages(conn: sqlite3.Connection, owner_id: str, source_id: str) -> list[dict]:
    version = graph._source_version(conn, owner_id, source_id)
    return [{"chunk_id": r["id"], "locator": r["locator"], "chars": len(r["body"]), "preview": r["body"][:120]}
            for r in db.rows(conn, "SELECT id, locator, body FROM chunks WHERE source_version_id=? ORDER BY id", (version,))]


def prepare(conn: sqlite3.Connection, owner_id: str, purpose: str, source_id: str, chunk_id: int,
            provider: str = "manual", batch_id: str | None = None) -> dict:
    if purpose not in ("claim_extraction", "book_extraction"):
        raise invalid("Only passage purposes can be prepared from a source passage", "purpose")
    if purpose not in PURPOSES:
        raise invalid(f"purpose must be one of {sorted(PURPOSES)}", "purpose")
    if provider != "manual" and provider not in PROVIDERS:
        raise conflict("No automated AI provider is configured; use provider 'manual'", "no_provider_configured")
    version = graph._source_version(conn, owner_id, source_id)
    chunk = db.one(conn, "SELECT id, locator, body FROM chunks WHERE id=? AND source_version_id=?", (chunk_id, version))
    if not chunk:
        raise not_found("Passage (in the latest version of this source)")
    if len(chunk["body"]) > MAX_PASSAGE_CHARS:
        raise invalid(f"The passage is longer than {MAX_PASSAGE_CHARS} characters", "chunk_id", "passage_too_long")
    src = db.one(conn, "SELECT title, metadata FROM sources WHERE id=?", (source_id,))
    passage, n = redact(chunk["body"])
    if purpose == "book_extraction":
        meta = json.loads(src["metadata"] or "{}")
        school = (meta.get("tradition") or "").strip() or None
        prompt = _book_prompt(passage, src["title"], chunk["locator"], school, meta.get("subject") or "jyotish")
    else:
        prompt = _prompt(passage, src["title"], chunk["locator"])
    rid = db.new_id()
    conn.execute("""INSERT INTO ai_requests(id,owner_id,purpose,provider,status,source_id,chunk_id,locator,passage_sent,
                    prompt,prompt_sha256,redactions,created_at,batch_id) VALUES(?,?,?,?,'prepared',?,?,?,?,?,?,?,?,?)""",
                 (rid, owner_id, purpose, provider, source_id, chunk_id, chunk["locator"], passage, prompt,
                  hashlib.sha256(prompt.encode()).hexdigest(), n, db.now(), batch_id))
    db.audit(conn, owner_id, "ai.request.prepare", "ai_request", rid,
             {"purpose": purpose, "provider": provider, "redactions": n, "chars": len(prompt)})
    return get(conn, owner_id, rid)


def chart_facts_text(kundali: dict) -> str:
    """The only chart data an AI request may carry: no input block, no degrees, no dates."""
    lines = [f"Lagna (ascendant sign): {kundali['lagna']['rashi']}",
             "House system: whole sign (the Lagna's sign is house 1)"]
    for g in kundali["grahas"]:
        bits = [f"{g['name']}: sign {g['rashi']}, house {g['house']}",
                f"nakshatra {g['nakshatra']['name']} pada {g['nakshatra']['pada']}"]
        if g.get("retrograde"):
            bits.append("retrograde")
        if g.get("dignity"):
            bits.append(f"sign-level dignity {g['dignity']}")
        lines.append(", ".join(bits))
    for row in kundali["graha_drishti"]["table"]:
        targets = "; ".join(f"house {a['house']} ({a['rashi']})" + (f" with {', '.join(a['grahas'])}" if a["grahas"] else "")
                            for a in row["aspects"])
        lines.append(f"Full aspect of {row['graha']}: {targets}")
    return "\n".join(lines)


def _chart_prompt(facts: str, language: str) -> str:
    return "\n".join([
        "You are helping a learner read a Vedic (sidereal) birth chart that software has already calculated.",
        f"Write in {CHART_LANGUAGES[language]}.",
        "Explain, in plain words, what each kind of fact below means as a term: what a sign, a house counted from "
        "the Lagna, a nakshatra and pada, retrograde, sign-level dignity and a full aspect are, using these facts as "
        "examples.",
        "Rules:",
        "1. Do not predict anything and do not give traditional meanings, results or effects of any placement.",
        "2. Do not add, change or recalculate any fact. If something seems inconsistent, say so instead of fixing it.",
        "3. Say clearly at the end that this is an explanation of terms, not a reading.",
        "CALCULATED FACTS:",
        "<<<", facts, ">>>",
    ])


def prepare_text(conn: sqlite3.Connection, owner_id: str, purpose: str, provider: str, locator: str,
                 sent: str, prompt: str) -> dict:
    """A request whose text is built by a service (library questions). Same storage and rules as the rest."""
    if purpose not in PURPOSES or purpose in ("claim_extraction", "book_extraction"):
        raise invalid("Unknown purpose for a text request", "purpose")
    if provider != "manual" and provider not in PROVIDERS:
        raise conflict("That AI provider is not configured; use provider 'manual'", "no_provider_configured")
    rid = db.new_id()
    conn.execute("""INSERT INTO ai_requests(id,owner_id,purpose,provider,status,source_id,chunk_id,locator,passage_sent,
                    prompt,prompt_sha256,redactions,created_at) VALUES(?,?,?,?,'prepared',NULL,NULL,?,?,?,?,0,?)""",
                 (rid, owner_id, purpose, provider, locator[:200], sent, prompt,
                  hashlib.sha256(prompt.encode()).hexdigest(), db.now()))
    db.audit(conn, owner_id, "ai.request.prepare", "ai_request", rid, {"purpose": purpose, "provider": provider,
                                                                       "chars": len(prompt)})
    return get(conn, owner_id, rid)


def prepare_chart(conn: sqlite3.Connection, owner_id: str, kundali: dict, language: str = "hinglish",
                  provider: str = "manual") -> dict:
    if language not in CHART_LANGUAGES:
        raise invalid(f"language must be one of {sorted(CHART_LANGUAGES)}", "language")
    if provider != "manual" and provider not in PROVIDERS:
        raise conflict("That AI provider is not configured; use provider 'manual'", "no_provider_configured")
    facts = chart_facts_text(kundali)
    prompt = _chart_prompt(facts, language)
    rid = db.new_id()
    conn.execute("""INSERT INTO ai_requests(id,owner_id,purpose,provider,status,source_id,chunk_id,locator,passage_sent,
                    prompt,prompt_sha256,redactions,created_at) VALUES(?,?,'chart_explanation',?,'prepared',NULL,NULL,
                    'calculated chart facts',?,?,?,0,?)""",
                 (rid, owner_id, provider, facts, prompt, hashlib.sha256(prompt.encode()).hexdigest(), db.now()))
    db.audit(conn, owner_id, "ai.request.prepare", "ai_request", rid,
             {"purpose": "chart_explanation", "provider": provider, "chars": len(prompt)})
    return get(conn, owner_id, rid)


def _row(conn: sqlite3.Connection, owner_id: str, request_id: str) -> dict:
    r = db.one(conn, "SELECT * FROM ai_requests WHERE id=? AND owner_id=?", (request_id, owner_id))
    if not r:
        raise not_found("AI request")
    return r


def _flat(text: str) -> str:
    return " ".join(str(text).split())


def _json_array(reply: str):
    text = reply.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", text)
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end <= start:
        raise ValueError("no JSON array found in the reply")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, list):
        raise ValueError("the reply is not a JSON array")
    return data


def _json_object(reply: str) -> dict:
    text = reply.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object found in the reply")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("the reply is not a JSON object")
    return data


def _quote_problem(quote, passage: str) -> str | None:
    if not isinstance(quote, str) or len(_flat(quote)) < 8:
        return "no quote of at least 8 characters"
    if "[REDACTED]" in quote:
        return "the quote includes masked text"
    if _flat(quote) not in passage:
        return "the quote is not found word for word in the passage"
    return None


def _has_rule_ref(node) -> bool:
    if isinstance(node, dict):
        if node.get("pred") == "rule_ref":
            return True
        return any(_has_rule_ref(a) for a in node.get("args", []) if isinstance(node.get("args"), list))
    return False


def _check_rule(i: int, raw, passage: str, accepted: dict) -> dict:
    from astrology_engine import rule_engine as E
    from services import rules as R
    if not isinstance(raw, dict):
        return {"index": i, "kind": "rule", "raw": str(raw)[:200], "problems": ["not an object"], "acceptable": False,
                "accepted_id": None}
    problems = []
    title = raw.get("title")
    if not isinstance(title, str) or not title.strip():
        problems.append("no title")
    if raw.get("kind") not in R.KINDS:
        problems.append(f"kind {raw.get('kind')!r} is not one of {R.KINDS}")
    cond = raw.get("condition")
    try:
        E.validate(cond)
        if E.is_empty(cond):
            problems.append("the condition has no predicate")
        if _has_rule_ref(cond):
            problems.append("refers to another rule; write rules that stand alone")
    except E.RuleError as exc:
        problems.append("condition: " + str(exc))
    q = _quote_problem(raw.get("quote"), passage)
    if q:
        problems.append(q)
    return {"index": i, "kind": "rule", "title": title.strip()[:200] if isinstance(title, str) else None,
            "rule_kind": raw.get("kind"), "condition": cond, "quote": raw.get("quote") if isinstance(raw.get("quote"), str) else None,
            "problems": problems, "acceptable": not problems, "accepted_id": accepted.get(str(i))}


def proposals(row: dict) -> dict:
    """Parse and check a stored reply. Nothing is written."""
    if row["purpose"] not in ("claim_extraction", "book_extraction"):
        return {"parse_error": None, "items": [], "not_applicable": "this purpose produces text, not claims"}
    if row["response"] is None:
        return {"parse_error": None, "items": []}
    passage, accepted = _flat(row["passage_sent"]), json.loads(row["accepted"])
    if row["purpose"] == "book_extraction":
        try:
            obj = _json_object(row["response"])
        except ValueError as exc:
            return {"parse_error": str(exc), "items": []}
        claims = obj.get("claims") if isinstance(obj.get("claims"), list) else []
        rules_ = obj.get("rules") if isinstance(obj.get("rules"), list) else []
        items = [_check_claim(i, raw, passage, accepted) for i, raw in enumerate(claims[:MAX_PROPOSALS])]
        items += [_check_rule(len(items) + j, raw, passage, accepted) for j, raw in enumerate(rules_[:MAX_PROPOSALS])]
        dropped = max(len(claims) - MAX_PROPOSALS, 0) + max(len(rules_) - MAX_PROPOSALS, 0)
        return {"parse_error": None, "items": items, "dropped_beyond_limit": dropped}
    try:
        data = _json_array(row["response"])
    except ValueError as exc:
        return {"parse_error": str(exc), "items": []}
    items = [_check_claim(i, raw, passage, accepted) for i, raw in enumerate(data[:MAX_PROPOSALS])]
    return {"parse_error": None, "items": items, "dropped_beyond_limit": max(len(data) - MAX_PROPOSALS, 0)}


def _check_claim(i: int, raw, passage: str, accepted: dict) -> dict:
    if True:
        problems = []
        if not isinstance(raw, dict):
            return {"index": i, "kind": "claim", "raw": str(raw)[:200], "problems": ["not an object"], "acceptable": False,
                    "accepted_claim_id": None, "accepted_id": None}
        ends = {}
        for side in ("subject", "object"):
            e = raw.get(side)
            ok = isinstance(e, dict) and isinstance(e.get("type"), str) and isinstance(e.get("name"), str) and e["name"].strip()
            if not ok:
                problems.append(f"{side} needs a type and a name")
            elif e["type"] not in ontology.KNOWLEDGE_ENTITY_TYPES:
                problems.append(f"{side} type {e['type']!r} is not in the ontology")
            ends[side] = {"type": e.get("type"), "name": str(e.get("name", ""))[:200]} if isinstance(e, dict) else None
        predicate, label = raw.get("predicate"), raw.get("predicate_label")
        if predicate not in ontology.RELATIONS:
            problems.append(f"relation {predicate!r} is not in the ontology")
        elif predicate == "ASSOCIATED_WITH" and not (isinstance(label, str) and label.strip()):
            problems.append("ASSOCIATED_WITH needs predicate_label")
        if raw.get("claim_type") not in ontology.CLAIM_TYPES:
            problems.append(f"claim type {raw.get('claim_type')!r} is not in the ontology")
        quote = raw.get("quote")
        q = _quote_problem(quote, passage)
        if q:
            problems.append(q)
        return {"index": i, "kind": "claim", "subject": ends.get("subject"), "predicate": predicate,
                "predicate_label": label if isinstance(label, str) else None, "object": ends.get("object"),
                "claim_type": raw.get("claim_type"), "quote": quote if isinstance(quote, str) else None,
                "problems": problems, "acceptable": not problems,
                "accepted_claim_id": accepted.get(str(i)), "accepted_id": accepted.get(str(i))}


def _public(row: dict) -> dict:
    out = {k: row[k] for k in ("id", "purpose", "provider", "status", "source_id", "chunk_id", "locator", "prompt",
                               "prompt_sha256", "redactions", "response", "failure", "cost", "created_at", "answered_at")}
    out["prompt_intact"] = hashlib.sha256(row["prompt"].encode()).hexdigest() == row["prompt_sha256"]
    out["proposals"] = proposals(row)
    out["label"] = "AI OUTPUT — unreviewed; nothing here is a fact until a proposal is accepted and then reviewed"
    return out


def get(conn: sqlite3.Connection, owner_id: str, request_id: str) -> dict:
    return _public(_row(conn, owner_id, request_id))


def list_requests(conn: sqlite3.Connection, owner_id: str) -> list[dict]:
    return [{k: r[k] for k in ("id", "purpose", "provider", "status", "source_id", "locator", "redactions", "cost",
                               "created_at", "answered_at")}
            for r in db.rows(conn, "SELECT * FROM ai_requests WHERE owner_id=? ORDER BY created_at DESC", (owner_id,))]


def answer(conn: sqlite3.Connection, owner_id: str, request_id: str, text: str) -> dict:
    """Record the reply the owner pasted for a manual request."""
    r = _row(conn, owner_id, request_id)
    if r["provider"] != "manual":
        raise conflict("Only a manual request takes a pasted reply", "not_manual")
    if r["status"] != "prepared":
        raise conflict(f"This request is already {r['status']}", "request_closed")
    conn.execute("UPDATE ai_requests SET response=?, status='answered', answered_at=? WHERE id=?",
                 (text, db.now(), request_id))
    db.audit(conn, owner_id, "ai.request.answer", "ai_request", request_id, {"chars": len(text)})
    return get(conn, owner_id, request_id)


def send(conn: sqlite3.Connection, owner_id: str, request_id: str) -> dict:
    """Send a prepared request through an automated provider, after the policy and budget checks."""
    r = _row(conn, owner_id, request_id)
    if r["provider"] == "manual":
        raise conflict("A manual request is carried out by you; paste the reply instead", "manual_request")
    if r["status"] != "prepared":
        raise conflict(f"This request is already {r['status']}", "request_closed")
    if r["provider"] not in PROVIDERS:
        raise conflict("That AI provider is not configured", "no_provider_configured")
    provider = _configured(conn, owner_id, r["provider"])
    if hasattr(provider, "has_credentials") and not provider.has_credentials():
        raise conflict(f"No API key is set for {r['provider']}; add it in the Setup tab", "no_api_key")
    policy = _policy_row(conn, owner_id)
    if not policy["allow_automated"]:
        raise ApiError(403, "egress_not_allowed", "Automated sending to AI services is switched off in the AI policy")
    if r["purpose"] not in policy["allowed_purposes"]:
        raise ApiError(403, "purpose_not_allowed", f"The AI policy does not allow the purpose {r['purpose']!r}")
    estimate = float(provider.estimate_cost(r["prompt"]))
    if estimate == float("inf"):
        raise conflict(f"{r['provider']} is not ready: choose its model in the Setup tab", "provider_not_ready")
    if getattr(provider, "currency", policy["currency"]) != policy["currency"]:
        raise conflict(f"The provider charges in {provider.currency} but the budget is in {policy['currency']}; "
                       f"set the budget in {provider.currency}", "currency_mismatch")
    spent = month_spend(conn, owner_id)
    if spent + estimate > policy["monthly_budget"]:
        raise conflict(f"Monthly AI budget would be exceeded: spent {spent:g}, this request about {estimate:g}, "
                       f"limit {policy['monthly_budget']:g} {policy['currency']}", "budget_exceeded")
    try:
        text, cost = provider.send(r["prompt"])
    except Exception as exc:        # recorded; a provider failure must not look like an answer
        spent_anyway = max(float(getattr(exc, "cost", 0) or 0), 0.0)   # a refused or cut-off reply can still be billed
        conn.execute("UPDATE ai_requests SET status='failed', failure=?, cost=?, answered_at=? WHERE id=?",
                     (type(exc).__name__ + ": " + str(exc)[:300], spent_anyway, db.now(), request_id))
        _record_spend(conn, owner_id, request_id, r["provider"], spent_anyway, policy["currency"])
        db.audit(conn, owner_id, "ai.request.failed", "ai_request", request_id,
                 {"provider": r["provider"], "cost": spent_anyway})
        return get(conn, owner_id, request_id)
    conn.execute("UPDATE ai_requests SET response=?, status='answered', cost=?, answered_at=? WHERE id=?",
                 (str(text), max(float(cost), 0.0), db.now(), request_id))
    _record_spend(conn, owner_id, request_id, r["provider"], max(float(cost), 0.0), policy["currency"])
    db.audit(conn, owner_id, "ai.request.send", "ai_request", request_id,
             {"provider": r["provider"], "cost": max(float(cost), 0.0), "chars": len(r["prompt"])})
    return get(conn, owner_id, request_id)


def cancel(conn: sqlite3.Connection, owner_id: str, request_id: str) -> dict:
    r = _row(conn, owner_id, request_id)
    if r["status"] != "prepared":
        raise conflict(f"This request is already {r['status']}", "request_closed")
    conn.execute("UPDATE ai_requests SET status='cancelled' WHERE id=?", (request_id,))
    return get(conn, owner_id, request_id)


def accept(conn: sqlite3.Connection, owner_id: str, request_id: str, index: int) -> dict:
    """Turn one checked proposal into a candidate claim. It still needs review like any other claim."""
    r = _row(conn, owner_id, request_id)
    item = next((x for x in proposals(r)["items"] if x["index"] == index), None)
    if item is None:
        raise not_found("Proposal")
    if item.get("accepted_id"):
        raise conflict("This proposal was already accepted", "already_accepted")
    if not item["acceptable"]:
        raise invalid("This proposal failed its checks: " + "; ".join(item["problems"]), "index", "proposal_not_acceptable")
    if item["kind"] == "rule":
        from services import ai_batches, rules
        quote = _flat(item["quote"])
        rule = rules.create(conn, owner_id, rule_key=ai_batches.rule_key_for(conn, owner_id, item["title"]),
                            title=item["title"], school=ai_batches.source_school(conn, r["source_id"]),
                            kind=item["rule_kind"], condition=item["condition"],
                            interpretation=("The source says: \u201c" + quote + "\u201d")[:2000],
                            source_id=r["source_id"], locator=r["locator"])
        accepted = json.loads(r["accepted"])
        accepted[str(index)] = rule["rule_key"]
        conn.execute("UPDATE ai_requests SET accepted=? WHERE id=?", (json.dumps(accepted), request_id))
        db.audit(conn, owner_id, "ai.proposal.accept", "rule", rule["rule_key"], {"ai_request": request_id, "index": index})
        return {"rule": rule, "note": "Created as a candidate rule drafted by AI, citing the passage. Check the condition "
                                      "against the source in the Rules tab before marking it reviewed."}
    claim = graph.add_claim(conn, owner_id, subject=item["subject"], predicate=item["predicate"], object=item["object"],
                            claim_type=item["claim_type"], source_id=r["source_id"], locator=r["locator"],
                            predicate_label=item["predicate_label"], statement=_flat(item["quote"])[:1000])
    accepted = json.loads(r["accepted"])
    accepted[str(index)] = claim["id"]
    conn.execute("UPDATE ai_requests SET accepted=? WHERE id=?", (json.dumps(accepted), request_id))
    db.audit(conn, owner_id, "ai.proposal.accept", "claim", claim["id"], {"ai_request": request_id, "index": index})
    return {"claim": claim, "note": "Created as a candidate claim proposed by an AI reply. Review it against the source."}


def delete(conn: sqlite3.Connection, owner_id: str, request_id: str) -> dict:
    _row(conn, owner_id, request_id)
    conn.execute("DELETE FROM ai_requests WHERE id=?", (request_id,))
    db.audit(conn, owner_id, "ai.request.delete", "ai_request", request_id)
    return {"deleted": request_id, "note": "Claims already accepted from it are kept, and so is the record of what it cost."}
