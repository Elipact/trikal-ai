"""Versioned HTTP API: /api/v1. Every route here does real work against the database."""
from __future__ import annotations

import json
from datetime import date
from typing import Callable, Literal

from fastapi import APIRouter, File, Form, Header, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse

from fastapi import Response  # noqa: E402

from astrology_engine import numerology
from core import db
from core.errors import invalid  # noqa: E402
from core.errors import ApiError
from core.errors import not_found  # noqa: E402
from services import (chart_svg, charts, evaluation, forecasting, graph, ingestion, knowledge, learning,
                      ontology, persona, reporting, research, retrieval, rules, simulation, twin)
from services import ai_gateway
from services import media
from services import ai_batches, keystore, library_qa, runtime, setup
from services import book_list
from services import commands
from services import accounts, assistant
from services import advanced, i18n_tabs, lal_kitab, places, psychology, ratna, readings, report, samudrika, vastu
from astrology_engine import matching
from services.book_hunter import catalogue as book_catalogue
from services.book_hunter import jobs as book_jobs
from services.book_hunter import providers as book_providers
from services.book_hunter import rights as book_rights
from services import scheduler

from . import schemas as S

router = APIRouter(prefix="/api/v1")

CAPABILITIES = {
    "implemented": [
        "All 16 Parashari Vargas D1-D60 (Lahiri/Raman/KP, mean/true node, whole-sign houses)",
        "Display language switch (Hinglish / English / Hindi), local scheduler with outcome reminders and backups, general request rate limit",
        "Nakshatra/pada, sign-level dignity, Parashari full aspects, Vimshottari Mahadasha + Antardasha + "
        "Pratyantardasha (table) and all five levels to Prana at a chosen moment, transit-to-natal aspects",
        "Birth-time sensitivity check; nonexistent/ambiguous local time detection",
        "Birth-time uncertainty walk: which features and rule outcomes change across a time range, "
        "or across the whole day when the time is unknown",
        "Rule engine: whitelisted condition language, true/false/unknown logic, exceptions, reviewed "
        "versions with citations, explainable traces (the rule catalogue itself is empty)",
        "Saved chart runs with calculation hash",
        "Chart drawings in North Indian, South Indian, East Indian and circular layouts",
        "Panchang: tithi, vara, nakshatra, yoga, karana with end times; sunrise and sunset",
        "Transits (Gochar): positions from natal Moon/Lagna, sign ingresses, Sade Sati and Dhaiya periods",
        "Consent-based personas with immutable versions, export and deletion",
        "Digital twin: dated life events, temporal facts and goals with evidence state, corrections that "
        "keep history, as-of snapshots, timeline, missing-data report",
        "Knowledge upload (TXT/MD/CSV/TSV/JSON/XML/YAML/SRT/VTT/HTML/text PDF/DOCX) with keyword search",
        "Ingestion jobs with stages, retry/cancel, idempotency keys; PDF/DOCX parsed in an isolated process",
        "Source versions (search uses the latest); optional retention of the original file",
        "URL ingestion with SSRF protection (only when ENABLE_URL_INGESTION=true)",
        "Retrieval: keyword, character n-gram vector and hybrid search, measured on an evaluation set",
        "Knowledge graph: versioned ontology, typed entities with aliases, source-linked claims with "
        "review status and two time axes, conflict listing, bounded traversal, export",
        "What-if calculators (savings toward a goal, work milestone): arithmetic on stated assumptions with "
        "scenario comparison and sensitivity; no probabilities, no chart input",
        "Controlled learning records: typed feedback, proposals for change that need a recorded evaluation "
        "before approval, rejected proposals kept, rule rollback; nothing is applied automatically",
        "Research lab foundation: experiments preregistered with a locked protocol, arms compared on the same "
        "cases, computed paired analysis, findings register that keeps negative results",
        "Reports: 30-section compilation of calculated and recorded material as JSON and printable HTML, "
        "stored immutably; sections with no module behind them are named, not filled",
        "Manual forecast registry with immutable revisions, outcomes, closure as invalid/unverifiable/"
        "cancelled, outcome reviews, Brier and log loss, calibration table, skill vs baseline, CSV export",
    ],
    "not_implemented": [
        "Interpretations or readings of any kind", "Any built-in classical rule, yoga or dosha", "Birth-time rectification against life events", "Validated empirical forecasting models",
        "External AI providers / expert council", "Neural (semantic, cross-lingual) embeddings, reranker model, GraphRAG",
        "OCR, audio/video, playlist ingestion, EPUB/PPTX/XLSX", "Automatic rule or graph extraction from text",
        "Shadbala, Vimshopaka, Ashtakavarga, Yogas, Muhurta, partial aspects, Tajika year lord and Sahams, Dasha systems other than Vimshottari and Yogini",
        "Palm, Samudrika, Vastu, numerology modules", "Multi-user accounts, encryption at rest",
        "Scheduler / background jobs", "PDF file export (use the browser's print-to-PDF on the HTML report)",
    ],
}
COUNTED = ("personas", "persona_versions", "life_events", "goals", "persona_facts", "chart_runs", "sources",
           "source_versions", "chunks", "ingestion_jobs", "entities", "claims", "rules", "rule_versions", "forecasts", "outcomes",
           "forecast_voids", "outcome_reviews", "reports", "simulation_runs", "feedback",
           "learning_candidates", "experiments")


def tx(request: Request, fn: Callable):
    """Run `fn(conn, owner_id)` in one transaction; commit on success, roll back on any error."""
    conn = db.connect(request.app.state.settings.db_path)
    try:
        out = fn(conn, db.local_owner_id(conn))
        conn.commit()
        return out
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/ready")
def ready(request: Request) -> JSONResponse:
    """Is the server able to do its job right now? Booleans only; nothing private."""
    s = request.app.state.settings
    checks = {"database_reachable": False, "schema_current": False, "keyword_index_ok": False,
              "search_index_consistent": False, "graph_consistent": False}
    try:
        conn = db.connect(s.db_path)
        try:
            checks["database_reachable"] = conn.execute("SELECT 1").fetchone()[0] == 1
            latest = max(v for v, _ in db._available())
            checks["schema_current"] = db.schema_version(conn) == latest
            conn.execute("INSERT INTO chunk_fts(chunk_fts) VALUES('integrity-check')")
            conn.rollback()
            checks["keyword_index_ok"] = True
            checks["search_index_consistent"] = retrieval.index_status(conn)["consistent"]
            checks["graph_consistent"] = graph.consistency(conn, db.local_owner_id(conn))["consistent"]
        finally:
            conn.close()
    except Exception:  # any failure simply leaves the remaining checks false
        pass
    ok = all(checks.values())
    return JSONResponse({"ready": ok, "checks": checks,
                         "background_worker": "running" if getattr(request.app.state, "worker", None) else "off"},
                        status_code=200 if ok else 503)


@router.get("/system/status")
def system_status(request: Request) -> dict:
    s = _eff(request)

    def read(conn, owner):
        return {
            "system": "TRIKAL AI", "version": request.app.version,
            "licence": "AGPL-3.0", "source_code": "https://github.com/Elipact/trikal-ai", "environment": s.app_env,
            "mode": "single-owner local deployment", "auth": s.auth_mode,
            "schema_version": db.schema_version(conn),
            "database": "SQLite (local file)",
            "external_providers": ("Claude (" + ", ".join(ai_gateway.PROVIDERS) + ") available; nothing is sent unless "
                                   "the AI policy allows it and the budget covers it" if ai_gateway.PROVIDERS else
                                   "none configured; no data leaves this machine") +
                                  ". Text can also be prepared for an assistant you choose and its reply pasted back",
            "url_ingestion": "enabled" if s.enable_url_ingestion else "disabled (ENABLE_URL_INGESTION)",
            "background_worker": "running" if getattr(request.app.state, "worker", None) else "off",
            "supported_upload_formats": knowledge.SUPPORTED,
            "media_ingestion": ("off (ENABLE_MEDIA is not set)" if not s.enable_media else
                                "on: container description, tags and embedded text subtitles; speech is not transcribed"
                                if media.available() else "on, but ffmpeg/ffprobe were not found on PATH"),
            "search_index": retrieval.index_status(conn),
            "counts": {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in COUNTED},
            **CAPABILITIES,
        }
    return tx(request, read)


# ---- charts ---------------------------------------------------------------

@router.post("/charts/calculate")
def calculate_chart(req: S.ChartRequest, request: Request) -> dict:
    result = charts.calculate(req.model_dump(exclude={"save", "persona_id"}))
    if req.persona_id and not req.save:
        raise ApiError(422, "invalid_input", "persona_id is only used together with save=true",
                       field="persona_id")
    if req.save:
        result["saved"] = tx(request, lambda c, o: charts.save(c, o, result, req.persona_id))
    return result


@router.get("/charts/styles")
def chart_styles() -> dict:
    return {"styles": chart_svg.STYLES, "default": "north",
            "note": "North: houses fixed, numbers are signs. South and East: signs fixed, Lagna marked. "
                    "Circular: twelve fixed sign sectors."}


@router.post("/charts/render")
def render_chart(body: S.ChartRenderIn) -> dict:
    """Draw twelve houses as an SVG in one of the four layouts. Nothing is calculated here."""
    houses = [{"rashi_index": h.get("rashi_index"), "grahas": h.get("grahas")} if isinstance(h, dict) else h
              for h in body.houses]
    try:
        return {"style": body.style, "svg": chart_svg.render(houses, body.title, body.style)}
    except chart_svg.ChartError as exc:
        raise ApiError(422, "invalid_chart", str(exc), field="houses") from exc


@router.get("/charts")
def list_charts(request: Request, persona_id: str | None = None) -> list[dict]:
    return tx(request, lambda c, o: charts.list_runs(c, o, persona_id))


@router.get("/charts/{run_id}")
def get_chart(run_id: str, request: Request) -> dict:
    return tx(request, lambda c, o: charts.get(c, o, run_id))


@router.post("/panchang")
def panchang(req: S.PanchangRequest) -> dict:
    return charts.panchang(req.model_dump())


# ---- sign-in -----------------------------------------------------------------

def _set_session_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(accounts.COOKIE, token, max_age=accounts.SESSION_HOURS * 3600, httponly=True,
                        samesite="strict", path="/", secure=request.app.state.settings.app_env == "production")


@router.post("/auth/login")
def auth_login(body: S.LoginIn, request: Request, response: Response) -> dict:
    """E-mail and password sign-in. Sets an HttpOnly session cookie; returns the CSRF token the page must send on
    every request that changes data, and whether the password must be changed first."""
    limiter, host = request.app.state.auth_limiter, request.client.host if request.client else ""
    if limiter.blocked(host):
        raise ApiError(429, "too_many_attempts", "Too many wrong sign-ins from this address; wait a minute",
                       retryable=True)
    try:
        out = tx(request, lambda c, o: accounts.login(c, body.email, body.password))
    except ApiError as exc:
        if exc.code == "wrong_login":
            limiter.record_failure(host)
        raise
    _set_session_cookie(response, request, out["token"])
    return {"csrf_token": out["csrf_token"]} | out["account"]


@router.get("/auth/me")
def auth_me(request: Request) -> dict:
    row = getattr(request.state, "account", None)
    if row:
        return {"signed_in_with": "password"} | accounts.me(row)
    return {"signed_in_with": "token" if request.app.state.settings.api_token else "local"}


@router.post("/auth/change-password")
def auth_change_password(body: S.ChangePasswordIn, request: Request, response: Response) -> dict:
    row = getattr(request.state, "account", None)
    if not row:
        raise ApiError(400, "no_password_account", "Sign in with e-mail and password to change the password")
    out = tx(request, lambda c, o: accounts.change_password(c, row, body.current_password, body.new_password))
    _set_session_cookie(response, request, out["token"])
    return {"csrf_token": out["csrf_token"]} | out["account"]


@router.post("/auth/logout")
def auth_logout(request: Request, response: Response) -> dict:
    tx(request, lambda c, o: accounts.logout(c, request.cookies.get(accounts.COOKIE)))
    response.delete_cookie(accounts.COOKIE, path="/")
    return {"signed_out": True}


# ---- chat assistant --------------------------------------------------------

@router.get("/assistant/status")
def assistant_status(request: Request, lang: Literal["en", "hi", "hinglish"] = "en") -> dict:
    return tx(request, lambda c, o: assistant.status(c, o, lang))


@router.get("/assistant/chats")
def assistant_chats(request: Request, cursor: str | None = None, page_size: int | None = None):
    """Most recently used first. With `page_size` or `cursor`: {"items", "next_cursor"}; without: up to 100."""
    if cursor or page_size is not None:
        return tx(request, lambda c, o: assistant.page_chats(c, o, 50 if page_size is None else page_size, cursor))
    return tx(request, assistant.list_chats)


@router.post("/assistant/chats", status_code=201)
def assistant_new_chat(body: S.AssistantChatIn, request: Request) -> dict:
    return tx(request, lambda c, o: assistant.create_chat(c, o, body.language, body.persona_id))


@router.get("/assistant/chats/{cid}")
def assistant_chat(cid: str, request: Request) -> dict:
    return tx(request, lambda c, o: assistant.get_chat(c, o, cid))


@router.delete("/assistant/chats/{cid}")
def assistant_delete_chat(cid: str, request: Request) -> dict:
    return tx(request, lambda c, o: assistant.delete_chat(c, o, cid))


@router.post("/assistant/chats/{cid}/messages")
def assistant_message(cid: str, body: S.AssistantMessageIn, request: Request) -> dict:
    """One message through the assistant: the model chooses tools, the app runs them, the model answers."""
    return tx(request, lambda c, o: assistant.send(c, o, cid, body.text, request.app.state.settings,
                                                   getattr(request.app.state, "assistant_client", None)))


@router.post("/assistant/chats/{cid}/messages/stream")
def assistant_message_stream(cid: str, body: S.AssistantMessageIn, request: Request) -> StreamingResponse:
    """Same as the message route, sent as server-sent events: `text` (the answer as it is written), `tool`
    (each calculation as it runs) and `done` (the stored chat, which replaces the streamed preview)."""
    tx(request, lambda c, o: assistant.check_message(c, o, cid, body.text))   # 404/422 before the stream starts
    settings = request.app.state.settings
    client = getattr(request.app.state, "assistant_client", None)

    def events():
        conn = db.connect(settings.db_path)
        try:
            for ev in assistant.send_events(conn, db.local_owner_id(conn), cid, body.text, settings, client,
                                            stream=True):
                yield f"event: {ev['event']}\ndata: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
            conn.commit()
        except ApiError as exc:
            conn.rollback()
            yield f"event: error\ndata: {json.dumps({'code': exc.code, 'message': exc.message})}\n\n"
        except Exception as exc:          # never leak internals into the stream
            conn.rollback()
            yield f"event: error\ndata: {json.dumps({'code': 'internal', 'message': type(exc).__name__})}\n\n"
        finally:
            conn.close()

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/assistant/proposals/{aid}/confirm")
def assistant_confirm(aid: str, request: Request) -> dict:
    return tx(request, lambda c, o: assistant.decide(c, o, aid, True))


@router.post("/assistant/proposals/{aid}/reject")
def assistant_reject(aid: str, request: Request) -> dict:
    return tx(request, lambda c, o: assistant.decide(c, o, aid, False))


@router.get("/commands")
def command_list(request: Request, lang: str = "en") -> dict:
    """Spec §34 command routes with their honest state (available / partial / unavailable)."""
    if lang not in commands.LANGS:
        raise invalid(f"lang must be one of {commands.LANGS}", "lang")
    return tx(request, lambda c, o: commands.listing(c, request.app.state.settings, o, lang))


@router.get("/commands/resolve")
def command_resolve(request: Request, q: str = "", lang: str = "en") -> dict:
    """A typed command or plain words (Hinglish, English) -> the section that does the work. Never runs anything."""
    if len(q) > 200:
        raise invalid("q is longer than 200 characters", "q")
    if lang not in commands.LANGS:
        raise invalid(f"lang must be one of {commands.LANGS}", "lang")
    return tx(request, lambda c, o: commands.resolve(c, request.app.state.settings, o, q, lang))


@router.get("/setup/status")
def setup_status(request: Request) -> dict:
    return tx(request, lambda c, o: setup.status(c, o, request.app.state.settings))


@router.put("/setup/ai-key/{provider}")
def setup_set_key(provider: str, body: S.AiKeyIn, request: Request) -> dict:
    try:
        out = keystore.CURRENT.set(provider, body.key, body.remember)
    except keystore.KeyError_ as exc:
        raise invalid(str(exc), "key") from exc
    except OSError as exc:
        raise invalid(str(exc), "remember") from exc
    tx(request, lambda c, o: db.audit(c, o, "setup.ai_key.set", "ai_key", provider, {"remember": body.remember}))
    return out


@router.delete("/setup/ai-key/{provider}")
def setup_clear_key(provider: str, request: Request) -> dict:
    if provider not in keystore.PROVIDERS:
        raise not_found("Provider")
    out = keystore.CURRENT.clear(provider)
    tx(request, lambda c, o: db.audit(c, o, "setup.ai_key.clear", "ai_key", provider, {}))
    return out


@router.post("/setup/ai-key/{provider}/check")
def setup_check_key(provider: str) -> dict:
    """Free check that sends no text: lists models (Claude), reads the balance (DeepSeek) or the key (OpenRouter)."""
    names = {"anthropic": "claude", "deepseek": "deepseek", "openrouter": "openrouter"}
    if provider not in names:
        raise not_found("Provider")
    return setup.check_provider(names[provider])


@router.get("/setup/providers")
def setup_providers(request: Request) -> dict:
    return tx(request, setup.providers)


@router.put("/setup/active-provider")
def setup_active_provider(body: S.ActiveProviderIn, request: Request) -> dict:
    return tx(request, lambda c, o: setup.set_active_provider(c, o, body.provider))


@router.put("/setup/providers/{name}/config")
def setup_provider_config(name: str, body: S.ProviderConfigIn, request: Request) -> dict:
    return tx(request, lambda c, o: setup.set_provider_config(c, o, name, body.model_dump(exclude_none=True)))


@router.get("/setup/openrouter/models")
def setup_openrouter_models(q: str = "") -> list[dict]:
    return setup.openrouter_models(q[:100])


@router.put("/setup/switches")
def setup_switches(body: S.SwitchesIn, request: Request) -> dict:
    tx(request, lambda c, o: setup.set_switches(c, o, body.model_dump(exclude_none=True)))
    return tx(request, lambda c, o: setup.status(c, o, request.app.state.settings))


@router.post("/setup/ai-test")
def setup_ai_test(request: Request) -> dict:
    return tx(request, lambda c, o: setup.run_test(c, o, request.app.state.settings))


@router.put("/setup/licence")
def setup_licence(body: S.LicenceIn, request: Request) -> dict:
    return tx(request, lambda c, o: setup.set_licence(c, o, body.choice))


# ---- Book Hunter: catalogue search and rights-checked downloads into the library -------------

def _bh(request: Request, fn: Callable):
    """Run a Book Hunter action if the feature is switched on (Setup tab or BOOK_HUNTER_ENABLED)."""
    eff = _eff(request)
    book_jobs.require_enabled(eff)
    return tx(request, lambda c, o: fn(c, o, eff))


@router.get("/book-hunter/status")
def book_hunter_status(request: Request) -> dict:
    eff = _eff(request)
    doab = book_catalogue.info(eff)
    return {"enabled": eff.book_hunter_enabled, "allow_noncommercial": eff.book_hunter_allow_noncommercial,
            "allow_no_derivatives": eff.book_hunter_allow_no_derivatives,
            "max_file_mb": min(eff.book_hunter_max_file_bytes, eff.max_upload_bytes) // 1_000_000,
            "results_per_provider": eff.book_hunter_max_results_per_provider,
            "providers": [{"name": p, "label": book_providers.LABELS[p], "search": True,
                           "downloads": p in book_rights.DOWNLOAD_HOSTS,
                           "note": {"open_library": "Catalogue and availability only; never downloads",
                                    "google_books": ("API key set" if book_jobs.google_key(eff) else
                                                     "No API key (add one in Setup); Google's shared free quota "
                                                     "is often used up"),
                                    "internet_archive": f"Downloads need explicit rights and a publication year up to "
                                                        f"{book_rights.IA_PUBLIC_DOMAIN_YEAR}",
                                    "doab": ((f"Searched from DOAB's public list kept here ({doab['books']} books, "
                                              f"fetched {(doab['fetched_at'] or '')[:10]}). ") if doab["available"] else
                                             "DOAB's list has not been downloaded yet. ") +
                                            "Files are added by you: the sites refuse programs"}[p]}
                          for p in book_providers.PROVIDERS],
            "other_catalogues": book_providers.OTHER_CATALOGUES,
            "rules": "Only results marked eligible are downloaded. Free, preview, borrow or 'open access' wording is "
                     "not a licence. Files are kept privately in your library for your own research."}


@router.get("/book-hunter/catalogues")
def book_catalogues(request: Request) -> dict:
    return _bh(request, lambda c, o, eff: {"doab": book_catalogue.status(c, o, eff)})


@router.post("/book-hunter/catalogues/doab/refresh", status_code=202)
def book_catalogue_refresh(request: Request) -> dict:
    """Download DOAB's public (CC0) book list and rebuild the local search index. Runs in the background."""
    return _bh(request, lambda c, o, eff: book_catalogue.request_refresh(c, o))


@router.post("/book-hunter/catalogues/doab/refresh/cancel")
def book_catalogue_cancel(request: Request) -> dict:
    return _bh(request, lambda c, o, eff: book_catalogue.cancel_refresh(c, o))


@router.post("/book-hunter/results/{rid}/attach", status_code=202)
def book_result_attach(rid: str, request: Request, file: UploadFile = File(...)) -> dict:
    """Add a file you saved yourself for a result whose licence is accepted (sites that refuse programs)."""
    eff = _eff(request)
    book_jobs.require_enabled(eff)
    data = _read_upload(request, file)
    return tx(request, lambda c, o: book_jobs.attach_file(c, eff, o, rid, file.filename or "", data))


@router.post("/book-hunter/searches", status_code=202)
def book_search_create(body: S.BookSearchIn, request: Request) -> dict:
    return _bh(request, lambda c, o, eff: book_jobs.create_search(c, o, body.model_dump(), eff))


@router.get("/book-hunter/searches")
def book_search_list(request: Request) -> list[dict]:
    return _bh(request, lambda c, o, eff: book_jobs.list_searches(c, o))


@router.get("/book-hunter/searches/{sid}")
def book_search_get(sid: str, request: Request) -> dict:
    return _bh(request, lambda c, o, eff: book_jobs.get_search(c, o, sid))


@router.post("/book-hunter/searches/{sid}/cancel")
def book_search_cancel(sid: str, request: Request) -> dict:
    return _bh(request, lambda c, o, eff: book_jobs.cancel_search(c, o, sid))


@router.delete("/book-hunter/searches/{sid}")
def book_search_delete(sid: str, request: Request) -> dict:
    return _bh(request, lambda c, o, eff: book_jobs.delete_search(c, o, sid))


@router.get("/book-hunter/searches/{sid}/results")
def book_search_results(sid: str, request: Request, text: str = "", eligibility: str = "", provider: str = "",
                        language: str = "", format: str = "", year_from: int | None = None,
                        year_to: int | None = None, downloaded: str = "", sort: str = "relevance", page: int = 1,
                        page_size: int = 50) -> dict:
    if len(text) > 200:
        raise invalid("Filter text is too long", "text")
    return _bh(request, lambda c, o, eff: book_jobs.results(
        c, o, sid, text=text, eligibility=eligibility, provider=provider, language=language[:20], fmt=format[:10],
        year_from=year_from, year_to=year_to, downloaded=downloaded, sort=sort, page=page, page_size=page_size))


@router.post("/book-hunter/results/{rid}/download", status_code=202)
def book_result_download(rid: str, request: Request) -> dict:
    return _bh(request, lambda c, o, eff: book_jobs.request_download(c, o, rid))


@router.post("/book-hunter/searches/{sid}/download-all", status_code=202)
def book_search_download_all(sid: str, request: Request) -> dict:
    return _bh(request, lambda c, o, eff: book_jobs.download_all(c, o, sid))


@router.get("/book-hunter/downloads")
def book_download_list(request: Request, search_id: str | None = None) -> dict:
    return _bh(request, lambda c, o, eff: book_jobs.list_downloads(c, o, search_id))


@router.get("/book-hunter/downloads/{did}")
def book_download_get(did: str, request: Request) -> dict:
    return _bh(request, lambda c, o, eff: book_jobs.get_download(c, o, did))


@router.post("/book-hunter/downloads/{did}/cancel")
def book_download_cancel(did: str, request: Request) -> dict:
    return _bh(request, lambda c, o, eff: book_jobs.cancel_download(c, o, did))


@router.post("/book-hunter/downloads/{did}/retry", status_code=202)
def book_download_retry(did: str, request: Request) -> dict:
    return _bh(request, lambda c, o, eff: book_jobs.retry_download(c, o, did))


# ---- the owner's book list: every wanted title and where it stands --------------------------------

@router.get("/book-list")
def book_list_get(request: Request) -> dict:
    return tx(request, book_list.listing)


@router.post("/book-list/import")
def book_list_import(body: S.BookListImportIn, request: Request) -> dict:
    return tx(request, lambda c, o: book_list.import_items(c, o, body.items, body.replace))


@router.post("/book-list/items", status_code=201)
def book_list_add(body: S.BookListItemIn, request: Request) -> dict:
    return tx(request, lambda c, o: book_list.add_item(c, o, body.category, body.title, body.status, body.note, body.buy_from))


@router.patch("/book-list/items/{item_id}")
def book_list_update(item_id: str, body: S.BookListItemPatch, request: Request) -> dict:
    return tx(request, lambda c, o: book_list.update_item(c, o, item_id, body.model_dump()))


@router.delete("/book-list/items/{item_id}")
def book_list_delete(item_id: str, request: Request) -> dict:
    return tx(request, lambda c, o: book_list.delete_item(c, o, item_id))


@router.post("/ask")
def ask_library(body: S.AskIn, request: Request) -> dict:
    """Answer from the owner's own books, citing passages. Both AI calls pass the policy and budget."""
    return tx(request, lambda c, o: library_qa.ask(c, o, body.question, body.language,
                                                   body.provider or setup.active_provider(c, o), body.source_ids, body.expand))


@router.get("/ask/history")
def ask_history(request: Request) -> list[dict]:
    return tx(request, library_qa.history)


@router.put("/sources/{sid}/metadata")
def source_metadata(sid: str, body: S.SourceMetadataIn, request: Request) -> dict:
    return tx(request, lambda c, o: knowledge.set_metadata(c, o, sid, body.model_dump(exclude_none=True)))


@router.get("/ai/batches/estimate")
def batch_estimate(source_id: str, request: Request, provider: str | None = None) -> dict:
    return tx(request, lambda c, o: ai_batches.estimate(c, o, source_id, provider or setup.active_provider(c, o)))


@router.post("/ai/batches", status_code=201)
def batch_create(body: S.BatchIn, request: Request) -> dict:
    b = tx(request, lambda c, o: ai_batches.create(c, o, body.source_id, body.provider or setup.active_provider(c, o)))
    ai_batches.start(request.app.state.settings, b["id"])
    return tx(request, lambda c, o: ai_batches.get(c, o, b["id"]))


@router.get("/ai/batches")
def batch_list(request: Request, source_id: str | None = None) -> list[dict]:
    return tx(request, lambda c, o: ai_batches.list_batches(c, o, source_id))


@router.get("/ai/batches/{bid}")
def batch_get(bid: str, request: Request) -> dict:
    return tx(request, lambda c, o: ai_batches.get(c, o, bid))


@router.post("/ai/batches/{bid}/stop")
def batch_stop(bid: str, request: Request) -> dict:
    return tx(request, lambda c, o: ai_batches.stop(c, o, bid))


@router.post("/ai/batches/{bid}/resume")
def batch_resume(bid: str, request: Request) -> dict:
    b = tx(request, lambda c, o: ai_batches.resume(c, o, bid))
    ai_batches.start(request.app.state.settings, b["id"])
    return tx(request, lambda c, o: ai_batches.get(c, o, bid))


@router.get("/ai/batches/{bid}/proposals")
def batch_proposals(bid: str, request: Request) -> dict:
    return tx(request, lambda c, o: ai_batches.proposals(c, o, bid))


@router.post("/ai/batches/{bid}/accept-all")
def batch_accept_all(bid: str, body: S.AcceptAllIn, request: Request) -> dict:
    return tx(request, lambda c, o: ai_batches.accept_all(c, o, bid, body.kinds))


@router.get("/ai/status")
def ai_status(request: Request) -> dict:
    return tx(request, ai_gateway.status)


@router.put("/ai/policy")
def ai_policy(body: S.AiPolicyIn, request: Request) -> dict:
    return tx(request, lambda c, o: ai_gateway.set_policy(c, o, body.allow_automated, body.allowed_purposes,
                                                          body.monthly_budget, body.currency))


@router.get("/ai/passages")
def ai_passages(source_id: str, request: Request) -> list[dict]:
    return tx(request, lambda c, o: ai_gateway.passages(c, o, source_id))


@router.post("/ai/requests", status_code=201)
def ai_prepare(body: S.AiRequestIn, request: Request) -> dict:
    return tx(request, lambda c, o: ai_gateway.prepare(c, o, body.purpose, body.source_id, body.chunk_id, body.provider))


@router.post("/ai/requests/chart", status_code=201)
def ai_prepare_chart(body: S.AiChartRequestIn, request: Request) -> dict:
    kundali = charts.calculate(body.birth.model_dump())
    return tx(request, lambda c, o: ai_gateway.prepare_chart(c, o, kundali, body.language, body.provider))


@router.get("/ai/requests")
def ai_list(request: Request) -> list[dict]:
    return tx(request, ai_gateway.list_requests)


@router.get("/ai/requests/{rid}")
def ai_get(rid: str, request: Request) -> dict:
    return tx(request, lambda c, o: ai_gateway.get(c, o, rid))


@router.post("/ai/requests/{rid}/answer")
def ai_answer(rid: str, body: S.AiAnswerIn, request: Request) -> dict:
    return tx(request, lambda c, o: ai_gateway.answer(c, o, rid, body.text))


@router.post("/ai/requests/{rid}/send")
def ai_send(rid: str, request: Request) -> dict:
    return tx(request, lambda c, o: ai_gateway.send(c, o, rid))


@router.post("/ai/requests/{rid}/cancel")
def ai_cancel(rid: str, request: Request) -> dict:
    return tx(request, lambda c, o: ai_gateway.cancel(c, o, rid))


@router.post("/ai/requests/{rid}/proposals/{index}/accept", status_code=201)
def ai_accept(rid: str, index: int, request: Request) -> dict:
    return tx(request, lambda c, o: ai_gateway.accept(c, o, rid, index))


@router.delete("/ai/requests/{rid}")
def ai_delete(rid: str, request: Request) -> dict:
    return tx(request, lambda c, o: ai_gateway.delete(c, o, rid))


@router.post("/numerology")
def numerology_numbers(body: S.NumerologyIn) -> dict:
    """Name and birth-date numbers by a stated letter table. Nothing is stored or logged."""
    if body.name is None and body.birth_date is None:
        raise invalid("Give a name, a birth date, or both", "name")
    out: dict = {"category": "CALCULATED FACT",
                 "evidence_note": "These are sums by a stated convention. Numerology has no agreed standard; the meanings "
                                  "shown with the numbers are the tradition's, not proven.",
                 "stored": False}
    try:
        if body.name is not None:
            out["name"] = numerology.name_numbers(body.name, body.system)
        if body.birth_date is not None:
            out["birth"] = numerology.birth_numbers(body.birth_date)
            out["lo_shu"] = numerology.lo_shu(body.birth_date, body.lo_shu_add_moolank_bhagyank)
        out["further"] = numerology.further_numbers(body.birth_date, out.get("name"), date.today())
    except ValueError as exc:
        raise invalid(str(exc), "name") from exc
    return i18n_tabs.localize_numerology(out, body.language)


@router.post("/simulations/savings/range")
def simulate_savings_range(body: S.SavingsRangeIn) -> dict:
    return simulation.savings_range(body.inputs, body.ranges, body.runs, body.seed)


@router.get("/readings/questions/{kind}")
def reading_questions(kind: Literal["palm", "face"], lang: Literal["en", "hi", "hinglish"] = "hinglish") -> dict:
    return {"kind": kind, "questions": readings.questions(kind, lang), "boundary": readings.pick(readings.BOUNDARY, lang)}


@router.post("/readings/mind")
def reading_mind(body: S.MindPlainIn) -> dict:
    try:
        return {"traits": readings.mind_plain(body.means, body.language), "boundary": psychology.BOUNDARY}
    except ValueError as exc:
        raise invalid(str(exc), "means") from exc


@router.post("/readings/{kind}")
def reading_result(kind: Literal["palm", "face"], body: S.ReadingIn) -> dict:
    try:
        return readings.reading(kind, body.answers, body.language)
    except ValueError as exc:
        raise invalid(str(exc), "answers") from exc


@router.get("/readings/number/{n}")
def reading_number(n: int, lang: Literal["en", "hi", "hinglish"] = "hinglish") -> dict:
    if n not in readings.NUMBERS:
        raise invalid("Number must be 1 to 9", "n")
    return readings.number_meaning(n, lang)


@router.get("/readings/kundali")
def reading_kundali(lagna: str | None = None, rashi: str | None = None, nakshatra: str | None = None,
                    lang: Literal["en", "hi", "hinglish"] = "hinglish") -> dict:
    try:
        return readings.kundali_meaning(lagna, rashi, nakshatra, lang)
    except ValueError as exc:
        raise invalid(str(exc)) from exc


@router.post("/backtest")
def personal_backtest(body: S.BacktestIn) -> dict:
    """The person's own dated events against the dasha periods the tradition links with them. Nothing is stored."""
    from services import backtest
    return backtest.run(body.birth.model_dump(), [e.model_dump() for e in body.events], lang=body.language)


@router.post("/backtest/group")
def group_backtest_run(request: Request, shuffles: int = 200, seed: int = 1) -> dict:
    """The personal backtest's rule pooled over personas who consented to research use, with a shuffled-birth control."""
    from services import group_backtest
    return tx(request, lambda conn, owner: group_backtest.run(conn, owner, shuffles=shuffles, seed=seed))


@router.post("/muhurta/find")
def muhurta_find(body: S.MuhurtaFindIn) -> dict:
    from services import muhurta_finder
    return muhurta_finder.find(body.start, body.days, body.timezone, body.latitude, body.longitude, body.birth_nakshatra, body.birth_rashi, body.from_time)


@router.post("/kp")
def kp_chart(req: S.KPRequest) -> dict:
    return advanced.kp_chart(req.birth.model_dump(), req.kp_ayanamsha)


@router.post("/kp/horary")
def kp_horary(req: S.HoraryRequest) -> dict:
    return advanced.kp_horary(req.model_dump())


@router.get("/kp/divisions")
def kp_divisions() -> dict:
    from astrology_engine import kp
    return {"divisions": kp.divisions(), "count": 249}


@router.post("/charts/analysis")
def chart_analysis(req: S.BirthInput) -> dict:
    return advanced.chart_analysis(req.model_dump())


@router.post("/charts/extras")
def chart_extras(req: S.BirthInput) -> dict:
    return advanced.vedic_extras(req.model_dump())


@router.post("/western")
def western_chart(req: S.WesternRequest) -> dict:
    return advanced.western_chart(req.birth.model_dump(), req.house_system)


@router.post("/western/synastry")
def western_synastry(req: S.SynastryRequest) -> dict:
    return advanced.synastry(req.a.model_dump(), req.b.model_dump())


@router.post("/western/progressions")
def western_progressions(req: S.ProgressionRequest) -> dict:
    return advanced.progressions(req.birth.model_dump(), req.target_date)


@router.post("/varshaphal")
def varshaphal(req: S.VarshaphalRequest) -> dict:
    body = req.model_dump()
    for k in ("latitude", "longitude", "timezone"):
        if body[k] is None:
            body.pop(k)
    return charts.varshaphal(body)


@router.post("/transits/calendar")
def transit_calendar(req: S.TransitCalendarRequest) -> dict:
    return charts.transit_calendar(req.model_dump())


@router.get("/reports/{rid}/csv")
def get_report_csv(rid: str, request: Request) -> Response:
    """Every table and value of the stored report as one long-format CSV file."""
    report = tx(request, lambda c, o: reporting.get(c, o, rid))
    return Response(reporting.export_csv(report), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="report-{report["id"][:8]}.csv"', "Cache-Control": "no-store"})


@router.post("/dasha/running")
def dasha_running(req: S.DashaRunningRequest) -> dict:
    return charts.running_dasha(req.model_dump())


@router.post("/transits")
def transits(req: S.TransitRequest) -> dict:
    return charts.transits(req.model_dump())


# ---- personas -------------------------------------------------------------

def _birth(p: S.PersonaVersionIn) -> dict | None:
    return p.birth.model_dump(mode="json") if p.birth else None


@router.post("/personas", status_code=201)
def create_persona(p: S.PersonaIn, request: Request) -> dict:
    return tx(request, lambda c, o: persona.create(
        c, o, p.alias, p.context, _birth(p), p.consent_store_profile, p.profile_of,
        p.third_party_authorized, p.authorization_note))


@router.get("/personas")
def list_personas(request: Request) -> list[dict]:
    return tx(request, persona.list_all)


@router.get("/personas/{pid}")
def get_persona(pid: str, request: Request) -> dict:
    return tx(request, lambda c, o: {**persona.get(c, o, pid), "is_minor": twin.is_minor(c, o, pid)})


@router.post("/personas/{pid}/versions", status_code=201)
def add_persona_version(pid: str, p: S.PersonaVersionIn, request: Request) -> dict:
    return tx(request, lambda c, o: persona.add_version(c, o, pid, p.alias, p.context, _birth(p)))


@router.post("/personas/{pid}/consents", status_code=201)
def grant_consent(pid: str, body: S.ConsentIn, request: Request) -> dict:
    return tx(request, lambda c, o: persona.grant_consent(c, o, pid, body.purpose))


@router.post("/personas/{pid}/consents/{cid}/revoke")
def revoke_consent(pid: str, cid: str, request: Request) -> dict:
    return tx(request, lambda c, o: persona.revoke_consent(c, o, pid, cid))


@router.get("/personas/{pid}/export")
def export_persona(pid: str, request: Request) -> dict:
    return tx(request, lambda c, o: persona.export(c, o, pid))


@router.delete("/personas/{pid}")
def delete_persona(pid: str, request: Request) -> dict:
    return tx(request, lambda c, o: persona.delete(c, o, pid))


# ---- rules ----------------------------------------------------------------

@router.get("/rules/vocabulary")
def rule_vocabulary() -> dict:
    return rules.vocabulary()


@router.post("/rules", status_code=201)
def create_rule(body: S.RuleIn, request: Request) -> dict:
    return tx(request, lambda c, o: rules.create(c, o, **body.model_dump()))


@router.get("/rules")
def list_rules(request: Request) -> list[dict]:
    return tx(request, rules.list_rules)


@router.get("/rules/conflicts")
def rule_conflicts(request: Request) -> dict:
    return tx(request, rules.conflicts)


@router.post("/rules/evaluate")
def evaluate_rules(body: S.RuleEvaluateIn, request: Request) -> dict:
    return tx(request, lambda c, o: rules.evaluate(c, o, body.birth.model_dump(), body.rule_keys,
                                                   body.include_candidates))


@router.get("/rules/{key}")
def get_rule(key: str, request: Request) -> dict:
    return tx(request, lambda c, o: rules.get(c, o, key))


@router.post("/rules/{key}/versions", status_code=201)
def add_rule_version(key: str, body: S.RuleVersionIn, request: Request) -> dict:
    return tx(request, lambda c, o: rules.add_version(c, o, key, **body.model_dump()))


@router.post("/rules/{key}/versions/{version_no}/review")
def review_rule(key: str, version_no: int, body: S.RuleReviewIn, request: Request) -> dict:
    return tx(request, lambda c, o: rules.review(c, o, key, version_no, body.decision, body.note))


@router.post("/rules/{key}/rollback")
def rollback_rule(key: str, body: S.RollbackIn, request: Request) -> dict:
    return tx(request, lambda c, o: rules.rollback(c, o, key, body.to_version, body.note))


@router.delete("/rules/{key}")
def delete_rule(key: str, request: Request) -> dict:
    return tx(request, lambda c, o: rules.delete(c, o, key))


@router.post("/charts/uncertainty")
def chart_uncertainty(body: S.UncertaintyIn, request: Request) -> dict:
    return tx(request, lambda c, o: rules.uncertainty(c, o, body.birth.model_dump(), body.step_minutes,
                                                      body.time_unknown))


# ---- digital twin ---------------------------------------------------------

TWIN_BODIES = {"events": S.LifeEventIn, "goals": S.GoalIn, "facts": S.FactIn}


def _twin_routes(kind: str, model) -> None:
    """Register the five routes for one kind of twin record. The body type is attached to each
    handler explicitly because annotations in this module are strings and `model` is a local."""
    base = f"/personas/{{pid}}/{kind}"

    def add(pid: str, body, request: Request) -> dict:
        return tx(request, lambda c, o: twin.add(c, o, pid, kind, body.model_dump()))

    def listing(pid: str, request: Request, include_history: bool = False) -> list[dict]:
        return tx(request, lambda c, o: twin.list_records(c, o, pid, kind, include_history))

    def correct(pid: str, rid: str, body, request: Request) -> dict:
        return tx(request, lambda c, o: twin.correct(c, o, pid, kind, rid, body.model_dump()))

    def retract(pid: str, rid: str, body: S.RetractIn, request: Request) -> dict:
        return tx(request, lambda c, o: twin.retract(c, o, pid, kind, rid, body.reason))

    def remove(pid: str, rid: str, request: Request) -> dict:
        return tx(request, lambda c, o: twin.delete(c, o, pid, kind, rid))

    for fn in (add, correct):
        fn.__annotations__["body"] = model
    for fn in (add, listing, correct, retract, remove):
        fn.__annotations__ = {k: (Request if v == "Request" else S.RetractIn if v == "S.RetractIn" else
                                  {"str": str, "bool": bool, "dict": dict, "list[dict]": list[dict]}.get(v, v))
                              for k, v in fn.__annotations__.items()}
    router.post(base, status_code=201, name=f"add_{kind}")(add)
    router.get(base, name=f"list_{kind}")(listing)
    router.post(base + "/{rid}/correct", status_code=201, name=f"correct_{kind}")(correct)
    router.post(base + "/{rid}/retract", name=f"retract_{kind}")(retract)
    router.delete(base + "/{rid}", name=f"delete_{kind}")(remove)


for _kind, _model in TWIN_BODIES.items():
    _twin_routes(_kind, _model)


@router.get("/personas/{pid}/as-of")
def persona_as_of(pid: str, request: Request, recorded: str | None = None, valid: str | None = None) -> dict:
    return tx(request, lambda c, o: twin.as_of(c, o, pid, recorded, valid))


@router.get("/personas/{pid}/timeline")
def persona_timeline(pid: str, request: Request) -> dict:
    return tx(request, lambda c, o: twin.timeline(c, o, pid))


@router.get("/personas/{pid}/completeness")
def persona_completeness(pid: str, request: Request) -> dict:
    return tx(request, lambda c, o: twin.completeness(c, o, pid))


@router.get("/twin/vocabulary")
def twin_vocabulary() -> dict:
    return {"domains": twin.DOMAINS, "date_precisions": twin.PRECISIONS, "evidence_states": twin.EVIDENCE,
            "goal_statuses": twin.GOAL_STATUS}


# ---- knowledge ------------------------------------------------------------

def _run_inline(request: Request, job: dict) -> dict:
    """Run a freshly created job now and answer with the stored source, or its failure."""
    settings = request.app.state.settings
    done = job if job.get("idempotent_replay") else ingestion.run_job(settings, job["id"])
    if done["status"] != "succeeded":
        status = 500 if done["error_code"] in ("internal_error", "index_inconsistent") else 422
        raise ApiError(status, done["error_code"] or "ingestion_failed",
                       done["error_message"] or "Ingestion did not finish", field="file",
                       retryable=bool(done["retryable"]))
    if done["duplicate"]:
        return {"id": done["source_id"], "duplicate": True, "job_id": done["id"]}
    src = tx(request, lambda c, o: knowledge.get_source(c, o, done["source_id"]))
    version = next(v for v in src["versions"] if v["version_id"] == done["source_version_id"])
    return {"id": src["id"], "version_id": version["version_id"], "version_no": version["version_no"],
            "duplicate": False, "sha256": version["sha256"], "coverage": version["coverage"],
            "status": "indexed; content is not fact-checked or reviewed",
            "raw_file_retained": version["raw_object_retained"], "job_id": done["id"]}


def _eff(request: Request):
    """Server settings with the owner's Setup-tab switches applied (upload size, media, URL sources)."""
    conn = db.connect(request.app.state.settings.db_path)
    try:
        return runtime.effective(conn, request.app.state.settings)
    finally:
        conn.close()


def _read_upload(request: Request, file: UploadFile) -> bytes:
    return file.file.read(_eff(request).max_upload_bytes + 1)


@router.post("/sources", status_code=201)
def upload_source(request: Request, file: UploadFile = File(...), title: str = Form(...),
                  classification: str = Form("unreviewed"), retain_original: bool = Form(False),
                  rights_note: str = Form("")) -> dict:
    """Upload and ingest in one request (waits for the job). For large files use /ingestion-jobs/upload."""
    s, data = _eff(request), _read_upload(request, file)
    job = tx(request, lambda c, o: ingestion.create_upload_job(
        c, s, o, file.filename or "", data, title, classification,
        retain_original=retain_original, rights_note=rights_note))
    return _run_inline(request, job)


@router.post("/sources/{sid}/versions", status_code=201)
def upload_source_version(sid: str, request: Request, file: UploadFile = File(...),
                          retain_original: bool = Form(False), rights_note: str = Form("")) -> dict:
    """Add a new version of an existing source. Search switches to it; older versions are kept."""
    s, data = _eff(request), _read_upload(request, file)

    def create(c, o):
        src = knowledge.get_source(c, o, sid)
        return ingestion.create_upload_job(
            c, s, o, file.filename or "", data, src["title"], src["classification"],
            retain_original=retain_original, rights_note=rights_note, target_source_id=sid)
    return _run_inline(request, tx(request, create))


@router.get("/sources")
def list_sources(request: Request, cursor: str | None = None, page_size: int | None = None):
    """Newest first. With `page_size` or `cursor`: {"items", "next_cursor"} (keyset paging); without: a plain list."""
    if cursor or page_size is not None:
        return tx(request, lambda c, o: knowledge.page_sources(c, o, 50 if page_size is None else page_size, cursor))
    return tx(request, knowledge.list_sources)


@router.get("/sources/{sid}")
def get_source(sid: str, request: Request) -> dict:
    return tx(request, lambda c, o: knowledge.get_source(c, o, sid))


@router.get("/sources/{sid}/original")
def download_original(sid: str, request: Request) -> FileResponse:
    s = request.app.state.settings
    path, name, media = tx(request, lambda c, o: ingestion.original_path(c, s, o, sid))
    return FileResponse(path, filename=name, media_type=media or "application/octet-stream")


@router.delete("/sources/{sid}")
def delete_source(sid: str, request: Request) -> dict:
    s = request.app.state.settings

    def remove(c, o):
        out = knowledge.delete_source(c, o, sid)
        ingestion.delete_objects(c, s, out.pop("object_ids"))
        return out
    return tx(request, remove)


# ---- ingestion jobs -------------------------------------------------------

@router.post("/ingestion-jobs/upload", status_code=202)
def queue_upload(request: Request, file: UploadFile = File(...), title: str = Form(...),
                 classification: str = Form("unreviewed"), retain_original: bool = Form(False),
                 rights_note: str = Form(""),
                 idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict:
    """Queue an upload and return at once; poll GET /ingestion-jobs/{id}."""
    s, data = _eff(request), _read_upload(request, file)
    return tx(request, lambda c, o: ingestion.create_upload_job(
        c, s, o, file.filename or "", data, title, classification, retain_original=retain_original,
        rights_note=rights_note, idempotency_key=idempotency_key))


@router.post("/ingestion-jobs/url", status_code=202)
def queue_url(body: S.UrlJobIn, request: Request,
              idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict:
    s = _eff(request)
    return tx(request, lambda c, o: ingestion.create_url_job(
        c, s, o, body.url, body.title, body.classification, idempotency_key))


@router.get("/ingestion-jobs")
def list_jobs(request: Request, limit: int = 50, cursor: str | None = None, page_size: int | None = None):
    """Newest first. With `page_size` or `cursor`: {"items", "next_cursor"} (keyset paging); without: a plain list."""
    if cursor or page_size is not None:
        return tx(request, lambda c, o: ingestion.page_jobs(c, o, 50 if page_size is None else page_size, cursor))
    return tx(request, lambda c, o: ingestion.list_jobs(c, o, limit))


@router.get("/ingestion-jobs/{jid}")
def get_job(jid: str, request: Request) -> dict:
    return tx(request, lambda c, o: ingestion.get(c, o, jid))


@router.post("/ingestion-jobs/{jid}/retry", status_code=202)
def retry_job(jid: str, request: Request) -> dict:
    return tx(request, lambda c, o: ingestion.retry(c, o, jid))


@router.delete("/ingestion-jobs/{jid}")
def delete_job(jid: str, request: Request) -> dict:
    s = request.app.state.settings
    return tx(request, lambda c, o: ingestion.delete_job(c, s, o, jid))


@router.post("/ingestion-jobs/{jid}/cancel")
def cancel_job(jid: str, request: Request) -> dict:
    s = request.app.state.settings
    return tx(request, lambda c, o: ingestion.cancel(c, s, o, jid))


SEARCH_METHODS = {
    "keyword": "exact-word BM25 (SQLite FTS5)",
    "vector": "character n-gram vector similarity (tolerates spelling and word-form variants; not semantic)",
    "hybrid": "reciprocal-rank fusion of exact-word BM25 and character n-gram vectors (not semantic)",
}


# ---- Vidya modules: matching, Vastu, Lal Kitab, Ratna, psychology, library passages by topic ---------

TOPIC_SUBJECTS = ("jyotish", "lal_kitab", "panchang", "numerology", "palmistry", "face_reading", "vastu", "psychology",
                  "scripture", "ayurveda", "gemology", "yoga", "other")


@router.get("/knowledge/topic")
def knowledge_topic(q: str, request: Request, subject: str = "", title: str = "", limit: int = 6) -> dict:
    """Passages from the owner's own books on a topic, optionally only from books of one subject or whose
    title contains a given text. No AI: the library's own search, filtered."""
    if not 2 <= len(q.strip()) <= 200:
        raise invalid("q must be 2 to 200 characters", "q")
    if subject and subject not in TOPIC_SUBJECTS:
        raise invalid(f"subject must be one of {TOPIC_SUBJECTS}", "subject")
    limit = max(1, min(limit, 12))

    def run(c, o):
        hits = retrieval.search(c, o, q, "hybrid", 50)
        wanted = None
        if subject or title:
            wanted = {s["id"] for s in knowledge.list_sources(c, o)
                      if (not subject or (s.get("metadata") or {}).get("subject") == subject)
                      and (not title or title.casefold() in s["title"].casefold())}
        out = [h for h in hits if wanted is None or h["source_id"] in wanted][:limit]
        return [{k: h[k] for k in ("source_id", "title", "locator", "body", "chunk_id")} | {"body": h["body"][:900]} for h in out]
    hits = tx(request, run)
    return {"query": q, "subject": subject or None, "title_filter": title or None, "results": hits,
            "note": "Passages from your own library, found by the library search; they are quotations, not advice. "
                    "None found means your library has nothing similar yet; add books in Knowledge Studio."}


@router.post("/matching")
def guna_milan(body: S.MatchingIn) -> dict:
    """Ashtakoota Guna Milan of two birth Moons, plus each chart's Mangal Dosha check. Nothing is stored."""
    bride, groom = charts.calculate(body.bride.model_dump()), charts.calculate(body.groom.model_dump())
    moon = lambda k: next(g for g in k["grahas"] if g["name"] == "Chandra")["longitude"]  # noqa: E731
    out = matching.milan(moon(bride), moon(groom))
    out["mangal_dosha"] = {"bride": bride["mangal_dosha"], "groom": groom["mangal_dosha"]}
    out["birth_time_confidence"] = {"bride": bride["birth_time_confidence"], "groom": groom["birth_time_confidence"]}
    out["stored"] = False
    i18n_tabs.localize_matching(out, body.language)
    return out


@router.get("/vastu/catalogue")
def vastu_catalogue() -> dict:
    return vastu.catalogue()


@router.post("/vastu/evaluate")
def vastu_evaluate(body: S.VastuIn) -> dict:
    try:
        return i18n_tabs.localize_vastu(vastu.evaluate(body.layout, body.bearing, [r.model_dump() for r in body.rooms], body.site),
                                        body.language)
    except ValueError as exc:
        raise invalid(str(exc), "rooms") from exc


@router.post("/lal-kitab")
def lal_kitab_chart(body: S.BirthInput) -> dict:
    return lal_kitab.chart(charts.calculate(body.model_dump()))


@router.post("/report")
def meri_report(body: S.MeriReportIn) -> dict:
    """One combined report from whatever the person gives. Nothing is stored; no AI is used."""
    data = body.model_dump()
    if data.get("home") is not None:
        data["home"]["rooms"] = [dict(r) for r in data["home"]["rooms"]]
    return report.build(data)


@router.get("/places")
def places_search(q: str, limit: int = 8, country: str = "") -> dict:
    """Find a birth place by name (English or Hindi): gives latitude, longitude and time zone."""
    if len(q) > 80 or len(country) > 2:
        raise invalid("q is too long", "q")
    return {"results": places.search(q, limit, country.upper()), "total_places": places.count(),
            "attribution": places.ATTRIBUTION}


@router.get("/samudrika/zones")
def samudrika_zones() -> dict:
    return samudrika.zones()


@router.get("/ratna")
def ratna_catalogue(zero_cost_first: bool = False) -> dict:
    return ratna.catalogue(zero_cost_first)


@router.get("/psychology/big-five/items")
def big_five_items(form: Literal["10", "50"] = "10", lang: Literal["en", "hi", "hinglish"] = "en") -> dict:
    return psychology.items(form, lang)


@router.post("/psychology/big-five", status_code=201)
def big_five_save(body: S.BigFiveIn, request: Request) -> dict:
    return tx(request, lambda c, o: psychology.save_result(c, o, body.answers, body.label))


@router.get("/psychology/big-five")
def big_five_results(request: Request) -> list[dict]:
    return tx(request, psychology.results)


@router.delete("/psychology/big-five/{rid}")
def big_five_delete(rid: str, request: Request) -> dict:
    return tx(request, lambda c, o: psychology.delete_result(c, o, rid))


@router.get("/psychology/habits")
def habits_list(request: Request) -> list[dict]:
    return tx(request, psychology.plans)


@router.post("/psychology/habits", status_code=201)
def habits_add(body: S.HabitIn, request: Request) -> dict:
    return tx(request, lambda c, o: psychology.add_plan(c, o, body.cue, body.action, body.area))


@router.patch("/psychology/habits/{pid}")
def habits_update(pid: str, body: S.HabitPatch, request: Request) -> dict:
    return tx(request, lambda c, o: psychology.update_plan(c, o, pid, body.active))


@router.delete("/psychology/habits/{pid}")
def habits_delete(pid: str, request: Request) -> dict:
    return tx(request, lambda c, o: psychology.delete_plan(c, o, pid))


@router.post("/psychology/habits/{pid}/log")
def habits_log(pid: str, body: S.HabitLogIn, request: Request) -> dict:
    return tx(request, lambda c, o: psychology.log(c, o, pid, body.day, body.done, body.reflection))


@router.get("/knowledge/search")
def search(q: str, request: Request, limit: int = 12, strategy: str = "hybrid") -> dict:
    hits = tx(request, lambda c, o: retrieval.search(c, o, q, strategy, limit))
    return {"query": q, "strategy": strategy, "method": SEARCH_METHODS[strategy],
            "searched": "latest version of each of your sources", "results": hits,
            "note": "An empty list means no passage was similar enough; it is not a statement that "
                    "the sources say nothing on the subject."}


@router.get("/knowledge/index")
def index_status(request: Request) -> dict:
    return tx(request, lambda c, o: retrieval.index_status(c))


@router.post("/knowledge/reindex")
def reindex(request: Request) -> dict:
    """Rebuild every vector from the stored passage text."""
    return tx(request, lambda c, o: retrieval.rebuild(c))


# ---- graph ----------------------------------------------------------------

@router.post("/graph/edges", status_code=201)
def add_edge(e: S.EdgeIn, request: Request) -> dict:
    return tx(request, lambda c, o: graph.add_edge(c, o, e.source_id, e.subject, e.predicate,
                                                   e.object, e.locator))


@router.get("/graph/edges")
def list_edges(request: Request) -> list[dict]:
    return tx(request, graph.list_edges)


@router.delete("/graph/edges/{eid}")
def delete_edge(eid: str, request: Request) -> dict:
    return tx(request, lambda c, o: graph.delete_edge(c, o, eid))


@router.get("/graph/ontology")
def graph_ontology() -> dict:
    return ontology.describe()


@router.post("/graph/entities", status_code=201)
def create_entity(body: S.EntityIn, request: Request) -> dict:
    return tx(request, lambda c, o: graph.create_entity(c, o, body.type, body.name, body.aliases))


@router.get("/graph/entities")
def list_entities(request: Request, type: str | None = None, q: str | None = None) -> list[dict]:
    return tx(request, lambda c, o: graph.list_entities(c, o, type, q))


@router.post("/graph/entities/prune-unused")
def prune_entities(request: Request) -> dict:
    return tx(request, graph.delete_unused_entities)


@router.delete("/graph/entities/{eid}")
def delete_entity(eid: str, request: Request) -> dict:
    return tx(request, lambda c, o: graph.delete_entity(c, o, eid))


@router.get("/graph/resolve")
def resolve_entity(name: str, request: Request) -> dict:
    return tx(request, lambda c, o: graph.resolve(c, o, name))


@router.get("/graph/entities/{eid}")
def get_entity(eid: str, request: Request) -> dict:
    return tx(request, lambda c, o: graph.get_entity(c, o, eid))


@router.post("/graph/entities/{eid}/aliases", status_code=201)
def add_alias(eid: str, body: S.AliasIn, request: Request) -> dict:
    return tx(request, lambda c, o: graph.add_alias(c, o, eid, body.alias, body.note))


@router.post("/graph/entities/{eid}/merge")
def merge_entity(eid: str, body: S.MergeIn, request: Request) -> dict:
    return tx(request, lambda c, o: graph.merge_entities(c, o, eid, body.into_id))


@router.get("/graph/entities/{eid}/neighbors")
def entity_neighbors(eid: str, request: Request, depth: int = 1) -> dict:
    return tx(request, lambda c, o: graph.neighbors(c, o, eid, depth))


@router.post("/graph/claims", status_code=201)
def add_claim(body: S.ClaimIn, request: Request) -> dict:
    return tx(request, lambda c, o: graph.add_claim(c, o, **body.model_dump()))


@router.get("/graph/claims")
def list_claims(request: Request, status: str | None = None, entity_id: str | None = None,
                predicate: str | None = None, source_id: str | None = None,
                as_of_recorded: str | None = None, as_of_valid: str | None = None,
                include_superseded: bool = False) -> list[dict]:
    return tx(request, lambda c, o: graph.list_claims(
        c, o, status=status, entity_id=entity_id, predicate=predicate, source_id=source_id,
        as_of_recorded=as_of_recorded, as_of_valid=as_of_valid, include_superseded=include_superseded))


@router.get("/graph/claims/{cid}")
def get_claim(cid: str, request: Request) -> dict:
    return tx(request, lambda c, o: graph.get_claim(c, o, cid))


@router.post("/graph/claims/{cid}/review")
def review_claim(cid: str, body: S.ReviewIn, request: Request) -> dict:
    return tx(request, lambda c, o: graph.review_claim(c, o, cid, body.decision, body.note))


@router.post("/graph/claims/{cid}/supersede", status_code=201)
def supersede_claim(cid: str, body: S.ClaimIn, request: Request) -> dict:
    return tx(request, lambda c, o: graph.supersede_claim(c, o, cid, **body.model_dump()))


@router.delete("/graph/claims/{cid}")
def delete_claim(cid: str, request: Request) -> dict:
    return tx(request, lambda c, o: graph.delete_claim(c, o, cid))


@router.post("/graph/claim-links", status_code=201)
def link_claims(body: S.ClaimLinkIn, request: Request) -> dict:
    return tx(request, lambda c, o: graph.link_claims(c, o, body.from_claim_id, body.to_claim_id,
                                                      body.relation, body.note))


@router.get("/graph/conflicts")
def graph_conflicts(request: Request) -> dict:
    return tx(request, graph.conflicts)


@router.get("/graph/consistency")
def graph_consistency(request: Request) -> dict:
    return tx(request, graph.consistency)


@router.get("/graph/export")
def graph_export(request: Request) -> dict:
    return tx(request, graph.export)


# ---- forecasts ------------------------------------------------------------

@router.post("/forecasts", status_code=201)
def register_forecast(f: S.ForecastIn, request: Request) -> dict:
    return tx(request, lambda c, o: forecasting.register(c, o, **f.model_dump()))


@router.get("/scheduler/tasks")
def scheduler_tasks(request: Request) -> dict:
    running = bool(getattr(request.app.state, "scheduler", None))
    return {"scheduler_thread": "running" if running else "not running (ENABLE_SCHEDULER is off); tasks run "
                                                            "only when started by hand",
            "note": "Tasks run only while this server is running. Nothing is sent outside this computer.",
            "tasks": tx(request, scheduler.list_tasks)}


@router.put("/scheduler/tasks/{kind}")
def scheduler_set(kind: str, body: S.ScheduledTaskIn, request: Request) -> dict:
    return tx(request, lambda c, o: scheduler.set_task(c, o, kind, body.interval_hours, body.enabled))


@router.post("/scheduler/tasks/{kind}/run")
def scheduler_run(kind: str, request: Request) -> dict:
    if kind not in scheduler.KINDS:
        raise not_found("Task kind")
    return tx(request, lambda c, o: scheduler.run_task(c, o, request.app.state.settings, kind, "manual"))


@router.get("/scheduler/tasks/{kind}/runs")
def scheduler_runs(kind: str, request: Request) -> list[dict]:
    return tx(request, lambda c, o: scheduler.history(c, o, kind))


@router.get("/reminders")
def reminders_list(request: Request, include_closed: bool = False) -> list[dict]:
    return tx(request, lambda c, o: scheduler.reminders(c, o, include_closed))


@router.post("/reminders/{rid}/dismiss")
def reminder_dismiss(rid: str, request: Request) -> dict:
    return tx(request, lambda c, o: scheduler.dismiss(c, o, rid))


@router.get("/forecasts")
def list_forecasts(request: Request) -> list[dict]:
    return tx(request, forecasting.list_all)


@router.get("/forecasts/{fid}/snapshot")
def forecast_snapshot(fid: str, request: Request) -> dict:
    """The persona's twin exactly as it stood when this forecast was registered."""
    return tx(request, lambda c, o: twin.forecast_snapshot(c, o, fid))


@router.post("/forecasts/{fid}/revisions", status_code=201)
def revise_forecast(fid: str, f: S.ForecastFields, request: Request) -> dict:
    return tx(request, lambda c, o: forecasting.revise(c, o, fid, **f.model_dump()))


@router.post("/forecasts/{fid}/outcome", status_code=201)
def record_outcome(fid: str, body: S.OutcomeIn, request: Request) -> dict:
    actual = body.actual_date.isoformat() if body.actual_date else None
    return tx(request, lambda c, o: forecasting.resolve(c, o, fid, body.occurred, body.evidence, actual))


@router.post("/forecasts/{fid}/void", status_code=201)
def void_forecast(fid: str, body: S.VoidIn, request: Request) -> dict:
    """Close a forecast as invalid, unverifiable or cancelled. It stays on record and is counted."""
    return tx(request, lambda c, o: forecasting.void(c, o, fid, body.state, body.reason))


@router.post("/forecasts/{fid}/outcome/reviews", status_code=201)
def review_outcome(fid: str, body: S.OutcomeReviewIn, request: Request) -> dict:
    return tx(request, lambda c, o: forecasting.review_outcome(
        c, o, fid, body.verdict, body.basis, body.adjudicator, body.evidence_source_id))


@router.get("/forecasts.csv")
def forecasts_csv(request: Request) -> PlainTextResponse:
    text = tx(request, forecasting.export_csv)
    return PlainTextResponse(text, media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="forecast-registry.csv"'})


# ---- research lab ---------------------------------------------------------

@router.get("/experiments/vocabulary")
def experiment_vocabulary() -> dict:
    return research.vocabulary()


@router.get("/experiments/findings")
def findings_register(request: Request) -> dict:
    return tx(request, research.findings_register)


@router.post("/experiments", status_code=201)
def create_experiment(body: S.ExperimentIn, request: Request) -> dict:
    return tx(request, lambda c, o: research.create(c, o, body.protocol))


@router.get("/experiments")
def list_experiments(request: Request) -> list[dict]:
    return tx(request, research.list_experiments)


@router.get("/experiments/{eid}")
def get_experiment(eid: str, request: Request) -> dict:
    return tx(request, lambda c, o: research.get(c, o, eid))


@router.post("/experiments/{eid}/protocol")
def update_experiment_draft(eid: str, body: S.ExperimentIn, request: Request) -> dict:
    return tx(request, lambda c, o: research.update_draft(c, o, eid, body.protocol))


@router.post("/experiments/{eid}/register")
def register_experiment(eid: str, request: Request) -> dict:
    """Freeze the protocol. After this it cannot be edited or deleted."""
    return tx(request, lambda c, o: research.register(c, o, eid))


@router.post("/experiments/{eid}/enrolments", status_code=201)
def enrol_forecast(eid: str, body: S.EnrolIn, request: Request) -> dict:
    return tx(request, lambda c, o: research.enrol(c, o, eid, body.forecast_id, body.arm, body.case_key))


@router.get("/experiments/{eid}/analysis")
def experiment_analysis(eid: str, request: Request) -> dict:
    return tx(request, lambda c, o: research.analysis(c, o, eid))


@router.post("/experiments/{eid}/conclude")
def conclude_experiment(eid: str, body: S.ConcludeIn, request: Request) -> dict:
    return tx(request, lambda c, o: research.conclude(c, o, eid, body.finding, body.summary))


@router.post("/experiments/{eid}/abandon")
def abandon_experiment(eid: str, body: S.AbandonIn, request: Request) -> dict:
    return tx(request, lambda c, o: research.abandon(c, o, eid, body.reason))


@router.delete("/experiments/{eid}")
def delete_experiment_draft(eid: str, request: Request) -> dict:
    return tx(request, lambda c, o: research.delete_draft(c, o, eid))


# ---- controlled learning --------------------------------------------------

@router.get("/learning/vocabulary")
def learning_vocabulary() -> dict:
    return learning.vocabulary()


@router.get("/learning/summary")
def learning_summary(request: Request) -> dict:
    return tx(request, learning.summary)


@router.post("/feedback", status_code=201)
def add_feedback(body: S.FeedbackIn, request: Request) -> dict:
    return tx(request, lambda c, o: learning.add_feedback(c, o, **body.model_dump()))


@router.get("/feedback")
def list_feedback(request: Request, status: str | None = None, type: str | None = None) -> list[dict]:
    return tx(request, lambda c, o: learning.list_feedback(c, o, status, type))


@router.post("/feedback/{fid}/status")
def set_feedback_status(fid: str, body: S.FeedbackStatusIn, request: Request) -> dict:
    return tx(request, lambda c, o: learning.set_feedback_status(c, o, fid, body.status, body.resolution))


@router.delete("/feedback/{fid}")
def delete_feedback(fid: str, request: Request) -> dict:
    return tx(request, lambda c, o: learning.delete_feedback(c, o, fid))


@router.post("/learning/candidates", status_code=201)
def propose_candidate(body: S.CandidateIn, request: Request) -> dict:
    return tx(request, lambda c, o: learning.propose(c, o, **body.model_dump()))


@router.get("/learning/candidates")
def list_candidates(request: Request, status: str | None = None) -> list[dict]:
    return tx(request, lambda c, o: learning.list_candidates(c, o, status))


@router.post("/learning/candidates/{cid}/evaluation")
def evaluate_candidate(cid: str, body: S.EvaluationIn, request: Request) -> dict:
    return tx(request, lambda c, o: learning.record_evaluation(c, o, cid, **body.model_dump()))


@router.post("/learning/candidates/{cid}/decision")
def decide_candidate(cid: str, body: S.DecisionIn, request: Request) -> dict:
    return tx(request, lambda c, o: learning.decide(c, o, cid, body.decision, body.note,
                                                    body.override_negative_evaluation))


@router.delete("/learning/candidates/{cid}")
def delete_candidate(cid: str, request: Request) -> dict:
    return tx(request, lambda c, o: learning.delete_candidate(c, o, cid))


@router.post("/learning/candidates/{cid}/applied")
def candidate_applied(cid: str, body: S.AppliedIn, request: Request) -> dict:
    return tx(request, lambda c, o: learning.record_applied(c, o, cid, body.reference))


def _simulate(request: Request, result: dict, body) -> dict:
    if body.persona_id and not body.save:
        raise ApiError(422, "invalid_input", "persona_id is only used together with save=true", field="persona_id")
    if body.save:
        result["saved"] = tx(request, lambda c, o: simulation.save(c, o, result, body.persona_id, body.label))
    return result


@router.post("/simulations/savings")
def simulate_savings(body: S.SavingsIn, request: Request) -> dict:
    """Arithmetic on the stated assumptions. Returns no probability and uses no chart input."""
    return _simulate(request, simulation.savings(body.inputs, body.variants), body)


@router.post("/simulations/milestone")
def simulate_milestone(body: S.MilestoneIn, request: Request) -> dict:
    return _simulate(request, simulation.milestone(body.inputs), body)


@router.get("/simulations")
def list_simulations(request: Request) -> list[dict]:
    return tx(request, simulation.list_runs)


@router.get("/simulations/{rid}")
def get_simulation(rid: str, request: Request) -> dict:
    return tx(request, lambda c, o: simulation.get(c, o, rid))


@router.delete("/simulations/{rid}")
def delete_simulation(rid: str, request: Request) -> dict:
    return tx(request, lambda c, o: simulation.delete(c, o, rid))


REPORT_CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"


@router.post("/reports", status_code=201)
def generate_report(body: S.ReportIn, request: Request) -> dict:
    birth = body.birth.model_dump() if body.birth else None
    return tx(request, lambda c, o: reporting.generate(
        c, o, persona_id=body.persona_id, birth=birth, depth=body.depth, language=body.language,
        transit_date=body.transit_date, regenerated_from=body.regenerated_from))


@router.get("/reports")
def list_reports(request: Request) -> list[dict]:
    return tx(request, reporting.list_reports)


@router.get("/reports/{rid}")
def get_report(rid: str, request: Request) -> dict:
    return tx(request, lambda c, o: reporting.get(c, o, rid))


@router.get("/reports/{rid}/html")
def get_report_html(rid: str, request: Request, chart: str = "north") -> HTMLResponse:
    """The stored report as a self-contained printable page (no script). `chart` picks the layout."""
    report = tx(request, lambda c, o: reporting.get(c, o, rid))
    return HTMLResponse(reporting.render_html(report, chart), headers={
        "Content-Security-Policy": REPORT_CSP, "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})


@router.delete("/reports/{rid}")
def delete_report(rid: str, request: Request) -> dict:
    return tx(request, lambda c, o: reporting.delete(c, o, rid))


@router.get("/evaluation/metrics")
def metrics(request: Request) -> dict:
    return tx(request, evaluation.metrics)
