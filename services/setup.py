"""The Setup tab: one place that says what is ready, what is missing, and lets the owner change it.

Every item is worked out from the database and the machine at the moment of asking; nothing here is
a stored "done" flag that could go stale.
"""
from __future__ import annotations

import json
import shutil
import sqlite3

from core import db
from core.config import Settings
from core.errors import conflict, invalid, not_found
from services import ai_gateway, keystore, knowledge, media, ocr, runtime, scheduler

LICENCE_CHOICES = {
    "undecided": "Not decided yet",
    "private_only": "Use only on my own computer; I will not give it to anyone or put it online",
    "buy_licence": "I will buy the Swiss Ephemeris professional licence before sharing or hosting",
    "publish_agpl": "I will publish the complete source code under the AGPL before sharing or hosting",
}
PROVIDER_INFO = {
    "claude": {"label": "Anthropic Claude", "key": "anthropic", "where": "platform.claude.com → Settings → API keys",
               "privacy": "Anthropic (USA). Requests are handled under Anthropic's commercial terms and retention policy.",
               "billing": "Prepaid credit in a Claude Console account (separate from a claude.ai plan)."},
    "deepseek": {"label": "DeepSeek", "key": "deepseek", "where": "platform.deepseek.com → API keys",
                 "privacy": "DeepSeek is a company based in China. Its API documentation does not say where requests "
                            "are processed or stored; read its privacy policy before sending your texts.",
                 "billing": "Prepaid balance in a DeepSeek account (the account may be billed in CNY; this app counts USD)."},
    "openrouter": {"label": "OpenRouter", "key": "openrouter", "where": "openrouter.ai → Keys",
                   "privacy": "OpenRouter forwards each request to another company that runs the chosen model. The "
                              "privacy choice below limits which of them may receive it.",
                   "billing": "Prepaid credits in an OpenRouter account; the cost of each request is reported back."},
}
ACTIVE_KEY = "ai_active_provider"
TEST_TITLE = "TRIKAL setup test (invented text)"
TEST_TEXT = ("Invented test text for TRIKAL AI. This is not a real classical source. In this fictional notebook "
             "the author states that Surya rules Simha and that Chandra rules Karka. The author defines a kendra as "
             "the 1st, 4th, 7th and 10th houses counted from the Lagna. The author associates Guru with teachers.")


def get_setting(conn: sqlite3.Connection, owner_id: str, key: str, default: str | None = None) -> str | None:
    row = db.one(conn, "SELECT value FROM owner_settings WHERE owner_id=? AND key=?", (owner_id, key))
    return row["value"] if row else default


def _set(conn, owner_id, key, value, audit_details: dict) -> None:
    runtime.set_value(conn, owner_id, key, value)
    db.audit(conn, owner_id, "setup." + key, "owner_settings", key, audit_details)


def set_licence(conn: sqlite3.Connection, owner_id: str, choice: str) -> dict:
    if choice not in LICENCE_CHOICES:
        raise invalid(f"choice must be one of {sorted(LICENCE_CHOICES)}", "choice")
    _set(conn, owner_id, "licence_decision", choice, {"choice": choice})
    return {"choice": choice, "meaning": LICENCE_CHOICES[choice],
            "note": "Recorded as your decision. It does not itself buy, publish or permit anything."}


# ---- AI providers -----------------------------------------------------------------------------

def active_provider(conn: sqlite3.Connection, owner_id: str) -> str:
    v = get_setting(conn, owner_id, ACTIVE_KEY, "claude")
    return v if v in PROVIDER_INFO else "claude"


def set_active_provider(conn: sqlite3.Connection, owner_id: str, name: str) -> dict:
    if name not in PROVIDER_INFO or name not in ai_gateway.PROVIDERS:
        raise invalid(f"provider must be one of {sorted(PROVIDER_INFO)}", "provider")
    _set(conn, owner_id, ACTIVE_KEY, name, {"provider": name})
    return providers(conn, owner_id)


def _provider_ready(conn, owner_id, name) -> tuple[bool, str]:
    info = PROVIDER_INFO[name]
    key = keystore.CURRENT.describe(info["key"])
    if not key["set"]:
        return False, "no API key"
    if name == "openrouter" and not ai_gateway.provider_config(conn, owner_id, name).get("model"):
        return False, "no model chosen"
    return True, "ready"


def providers(conn: sqlite3.Connection, owner_id: str) -> dict:
    from services.ai_providers_http import DEEPSEEK_MODELS, OPENROUTER_PRIVACY
    out = []
    for name, info in PROVIDER_INFO.items():
        if name not in ai_gateway.PROVIDERS:
            continue
        cfg = ai_gateway.provider_config(conn, owner_id, name)
        prov = ai_gateway._configured(conn, owner_id, name)
        ready, why = _provider_ready(conn, owner_id, name)
        entry = {"name": name, "label": info["label"], "key": keystore.CURRENT.describe(info["key"]),
                 "where_to_get_key": info["where"], "privacy": info["privacy"], "billing": info["billing"],
                 "model": getattr(prov, "model", None), "config": cfg, "ready": ready, "not_ready_because": why}
        if name == "deepseek":
            entry["model_choices"] = {k: v["label"] for k, v in DEEPSEEK_MODELS.items()}
        if name == "openrouter":
            entry["privacy_choices"] = {k: v["label"] for k, v in OPENROUTER_PRIVACY.items()}
        out.append(entry)
    return {"active": active_provider(conn, owner_id), "providers": out}


def set_provider_config(conn: sqlite3.Connection, owner_id: str, name: str, body: dict) -> dict:
    from services.ai_providers_http import DEEPSEEK_MODELS, OPENROUTER_PRIVACY
    if name not in ai_gateway.PROVIDERS:
        raise not_found("Provider")
    cfg = ai_gateway.provider_config(conn, owner_id, name)
    if name == "deepseek":
        model = body.get("model")
        if model not in DEEPSEEK_MODELS:
            raise invalid(f"model must be one of {sorted(DEEPSEEK_MODELS)}", "model")
        cfg = {"model": model}
    elif name == "openrouter":
        if "privacy" in body:
            if body["privacy"] not in OPENROUTER_PRIVACY:
                raise invalid(f"privacy must be one of {sorted(OPENROUTER_PRIVACY)}", "privacy")
            cfg["privacy"] = body["privacy"]
        if body.get("model"):
            match = next((m for m in openrouter_models(body["model"]) if m["id"] == body["model"]), None)
            if not match:
                raise invalid("That model was not found in OpenRouter's list, or its price is not fixed", "model")
            cfg.update(model=match["id"], prompt_price=match["prompt_price"], completion_price=match["completion_price"],
                       context_length=match["context_length"])
    else:
        raise invalid("This provider has no settings to change", "provider")
    _set(conn, owner_id, "ai_config_" + name, json.dumps(cfg, sort_keys=True),
         {"provider": name, **{k: v for k, v in cfg.items() if k in ("model", "privacy")}})
    return providers(conn, owner_id)


def openrouter_models(query: str = "") -> list[dict]:
    from services.ai_providers import ProviderError
    prov = ai_gateway.PROVIDERS.get("openrouter")
    if prov is None:
        raise not_found("Provider")
    try:
        return prov.list_models(query)
    except ProviderError as exc:
        raise conflict(str(exc), "provider_unavailable") from exc


def check_provider(name: str) -> dict:
    if name == "claude":
        return check_key()
    prov = ai_gateway.PROVIDERS.get(name)
    if prov is None:
        raise not_found("Provider")
    if not prov.has_credentials():
        return {"ok": False, "message": "No key is set."}
    return prov.check()


def check_key() -> dict:
    """Claude: list models. Proves the key is accepted, sends no text and costs nothing."""
    key = keystore.CURRENT.get("anthropic")
    if not key:
        return {"ok": False, "message": "No key is set."}
    try:
        import anthropic
    except ImportError:
        return {"ok": False, "message": "The anthropic package is not installed."}
    try:
        anthropic.Anthropic(api_key=key, max_retries=0, timeout=20.0).models.list()
        return {"ok": True, "message": "The key was accepted by Anthropic."}
    except anthropic.AuthenticationError:
        return {"ok": False, "message": "Anthropic rejected this key (authentication failed)."}
    except anthropic.PermissionDeniedError:
        return {"ok": False, "message": "The key is valid but lacks permission."}
    except anthropic.APIConnectionError:
        return {"ok": False, "message": "Could not reach Anthropic (no internet, or blocked)."}
    except anthropic.APIStatusError as exc:
        return {"ok": False, "message": f"Anthropic answered with HTTP {exc.status_code}."}


def run_test(conn: sqlite3.Connection, owner_id: str, settings: Settings) -> dict:
    """Send the invented test passage to the active provider through the normal gateway."""
    name = active_provider(conn, owner_id)
    if name not in ai_gateway.PROVIDERS:
        raise invalid(f"The {name} provider is not available", "provider")
    src = knowledge.ingest(conn, owner_id, "trikal-setup-test.txt", TEST_TEXT.encode("utf-8"), TEST_TITLE,
                           "user note", settings.max_upload_bytes)
    chunk = ai_gateway.passages(conn, owner_id, src["id"])[0]["chunk_id"]
    req = ai_gateway.prepare(conn, owner_id, "claim_extraction", src["id"], chunk, name)
    return ai_gateway.send(conn, owner_id, req["id"])


# ---- switches ----------------------------------------------------------------------------------

def set_switches(conn: sqlite3.Connection, owner_id: str, body: dict) -> dict:
    for field, key in runtime.SWITCHES.items():
        if field in body:
            if not isinstance(body[field], bool):
                raise invalid(f"{field} must be true or false", field)
            _set(conn, owner_id, key, "1" if body[field] else "0", {field: body[field]})
    if "max_upload_mb" in body:
        mb = body["max_upload_mb"]
        lo, hi = runtime.UPLOAD_MB_RANGE
        if isinstance(mb, bool) or not isinstance(mb, int) or not lo <= mb <= hi:
            raise invalid(f"max_upload_mb must be a whole number from {lo} to {hi}", "max_upload_mb")
        _set(conn, owner_id, runtime.UPLOAD_KEY, str(mb), {"max_upload_mb": mb})
    for kind in ("backup", "outcome_reminders"):
        if kind in body:
            if not isinstance(body[kind], bool):
                raise invalid(f"{kind} must be true or false", kind)
            current = next(t for t in scheduler.list_tasks(conn, owner_id) if t["kind"] == kind)
            scheduler.set_task(conn, owner_id, kind, current["interval_hours"] or 24, body[kind])
    return {"saved": True}


# ---- the checklist -----------------------------------------------------------------------------

def _count(conn, sql: str, args: tuple) -> int:
    return conn.execute(sql, args).fetchone()[0]


def status(conn: sqlite3.Connection, owner_id: str, settings: Settings) -> dict:
    eff = runtime.effective(conn, settings, owner_id)
    prov = providers(conn, owner_id)
    active = next((p for p in prov["providers"] if p["name"] == prov["active"]), None)
    policy = ai_gateway._policy_row(conn, owner_id)
    answered = _count(conn, "SELECT COUNT(*) FROM ai_requests WHERE owner_id=? AND provider<>'manual' AND status='answered'",
                      (owner_id,))
    sources = _count(conn, "SELECT COUNT(*) FROM sources WHERE owner_id=? AND title<>?", (owner_id, TEST_TITLE))
    reviewed_rules = _count(conn, """SELECT COUNT(*) FROM rule_versions v JOIN rules r ON r.id=v.rule_id
                                     WHERE r.owner_id=? AND v.status='reviewed'""", (owner_id,))
    licence = get_setting(conn, owner_id, "licence_decision", "undecided")
    tasks = {t["kind"]: t for t in scheduler.list_tasks(conn, owner_id)}
    outcomes = _count(conn, "SELECT COUNT(*) FROM outcomes o JOIN forecasts f ON f.id=o.forecast_id WHERE f.owner_id=?",
                      (owner_id,))
    spent = ai_gateway.month_spend(conn, owner_id)

    def item(key_, title, done, detail, who="you", optional=False):
        return {"key": key_, "title": title, "state": "done" if done else "todo", "detail": detail,
                "who": who, "optional": optional}

    if active and active["ready"]:
        ai_detail = f"{active['label']}: ready (key …{active['key']['ends_with']}, model {active['model']})."
    else:
        ai_detail = f"{active['label'] if active else prov['active']}: " + (active["not_ready_because"] if active else "unavailable") + "."
    items = [
        item("ai_key", "AI provider and its API key", bool(active and active["ready"]), ai_detail),
        item("ai_policy", "AI policy and monthly budget",
             policy["allow_automated"] and policy["monthly_budget"] > 0 and bool(policy["allowed_purposes"]),
             f"Automatic sending {'on' if policy['allow_automated'] else 'off'}, budget {policy['monthly_budget']:g} "
             f"{policy['currency']}, spent this month {spent:g}."),
        item("ai_test", "First AI test", answered > 0,
             f"{answered} answered AI request(s)." if answered else
             "Not run yet. The test sends one invented passage (no personal data) to the active provider."),
        item("source_text", "Your books and notes", sources > 0,
             f"{sources} source(s) in Knowledge Studio." if sources else
             "Add books and notes in Knowledge Studio (several files at once are fine)."),
        item("rules", "Reviewed rules", reviewed_rules > 0,
             f"{reviewed_rules} reviewed rule version(s)." if reviewed_rules else
             "None yet. Process a book with AI in Knowledge Studio to get candidate rules, then review them "
             "against the source in the Rules tab.", who="you + AI"),
        item("licence", "Licence decision (Swiss Ephemeris is AGPL)", licence != "undecided", LICENCE_CHOICES[licence] + "."),
        item("backups", "Automatic backups", tasks["backup"]["enabled"],
             "On (daily)." if tasks["backup"]["enabled"] else "Off."),
        item("reminders", "Reminders for forecasts past their deadline", tasks["outcome_reminders"]["enabled"],
             "On." if tasks["outcome_reminders"]["enabled"] else "Off.", optional=True),
        item("media", "Audio/video files", eff.enable_media and media.available(),
             ("On." if eff.enable_media else "Off.") + (" ffmpeg found." if media.available() else " ffmpeg not found."),
             optional=True),
        item("url", "Add sources from web pages", eff.enable_url_ingestion,
             "On." if eff.enable_url_ingestion else "Off.", optional=True),
        item("ocr", "Scanned PDFs (OCR)", ocr.available(),
             ("Ready, languages: " + ", ".join(ocr.languages()) + ".") if ocr.available() else
             "Not installed. Needs your approval to download an OCR engine; ask Claude Code.",
             who="you approve, Claude Code installs", optional=True),
        item("outcomes", "Real outcomes (over time)", outcomes > 0,
             f"{outcomes} outcome(s) recorded." if outcomes else
             "None yet. Record what actually happened in the Forecast Registry as dates pass.", optional=True),
    ]
    return {"items": items, "remaining": sum(i["state"] == "todo" and not i["optional"] for i in items),
            "licence_choices": LICENCE_CHOICES, "licence": licence, "ai_key": keystore.CURRENT.describe("anthropic"),
            "providers": prov, "policy": policy, "spent_this_month": spent,
            "google_books_key": keystore.CURRENT.describe("google_books"),
            "switches": {"enable_media": eff.enable_media, "enable_url_ingestion": eff.enable_url_ingestion,
                         "book_hunter_enabled": eff.book_hunter_enabled,
                         "book_hunter_allow_noncommercial": eff.book_hunter_allow_noncommercial,
                         "book_hunter_allow_no_derivatives": eff.book_hunter_allow_no_derivatives,
                         "max_upload_mb": eff.max_upload_bytes // 1_000_000, "backup": tasks["backup"]["enabled"],
                         "outcome_reminders": tasks["outcome_reminders"]["enabled"], "ffmpeg": media.available()},
            "supported_upload_formats": knowledge.SUPPORTED}
