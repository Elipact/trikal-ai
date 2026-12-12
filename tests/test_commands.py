"""Spec §34 command routes: every listed command is present, resolves to a real page section, and states honestly
what is not built."""
import pathlib
import re

import pytest

from services import commands

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = (ROOT / "MASTER_SPEC.md").read_text(encoding="utf-8")
PAGE = (ROOT / "apps" / "web" / "index.html").read_text(encoding="utf-8")


def _spec_commands() -> list[str]:
    line = next(x for x in SPEC.splitlines() if "these command routes" in x)
    return re.findall(r"`(/[a-z-]+)`", line)


def test_every_spec_command_is_listed_and_points_to_a_real_tab():
    spec = _spec_commands()
    assert len(spec) >= 40
    assert set(spec) <= set(commands.COMMANDS)
    tabs = set(re.findall(r'data-tab="([a-z]+)"', PAGE))
    for name, (tab, state, what, note, _aliases, _d) in commands.COMMANDS.items():
        assert tab in tabs, name
        assert state in ("available", "partial", "unavailable") and what
        if state != "available":
            assert note, f"{name} must say what is missing"


def test_list_route_counts_states(client):
    d = client.get("/api/v1/commands").json()
    assert sum(d["counts"].values()) == len(d["commands"]) == len(commands.COMMANDS)
    by = {c["command"]: c for c in d["commands"]}
    assert by["/expert-council"]["state"] == "unavailable"
    assert by["/delete-persona"]["destructive"] is True
    # URL sources are off by default, and the command says how to turn them on
    assert by["/analyze-url"]["state"] == "unavailable" and "Setup" in by["/analyze-url"]["note"]


@pytest.mark.parametrize("text, command", [
    ("/kundali", "/kundali"), ("kundali", "/kundali"), ("  /PANCHANG ", "/panchang"),
    ("meri janam kundali banao", "/kundali"), ("aaj ka din", "/panchang"),
    ("gun milan karna hai", "/milan"), ("poori report chahiye", "/full-analysis"),
    ("/help", "/help"), ("youtube playlist se seekho", "/learn-playlist"),
])
def test_resolve(client, text, command):
    r = client.get("/api/v1/commands/resolve", params={"q": text}).json()
    assert r["found"] and r["command"] == command


def test_unknown_text_and_limits(client):
    r = client.get("/api/v1/commands/resolve", params={"q": "xyzzy"}).json()
    assert r["found"] is False and r["suggestions"] == []
    assert client.get("/api/v1/commands/resolve", params={"q": "a" * 201}).status_code == 422
    assert client.get("/api/v1/commands/resolve", params={"q": ""}).json()["found"] is False


def test_every_description_and_note_has_hinglish_and_hindi():
    from services.commands_i18n import TEXT
    texts = {w for (_t, _s, w, _n, _a, _d) in commands.COMMANDS.values()}
    texts |= {n for (_t, _s, _w, n, _a, _d) in commands.COMMANDS.values() if n}
    texts.add("Switched off. Turn on 'Add sources from web pages' in Setup.")
    missing = sorted(t for t in texts if t not in TEXT)
    assert missing == []
    assert not set(TEXT) - texts, "stale translations"
    for hinglish, hindi in TEXT.values():
        assert hinglish and re.search("[\u0900-\u097F]", hindi)


def test_language_parameter(client):
    hi = client.get("/api/v1/commands/resolve", params={"q": "/kundali", "lang": "hi"}).json()
    assert hi["what"].startswith("जन्म कुंडली")
    hg = client.get("/api/v1/commands", params={"lang": "hinglish"}).json()
    assert next(c for c in hg["commands"] if c["command"] == "/kundali")["what"].startswith("Janm kundali")
    assert client.get("/api/v1/commands", params={"lang": "fr"}).status_code == 422


def test_partly_typed_command_suggests_by_prefix(client):
    r = client.get("/api/v1/commands/resolve", params={"q": "/re"}).json()
    assert r["found"] is False and r["suggestions"] and all(s.startswith("/re") for s in r["suggestions"])
    r = client.get("/api/v1/commands/resolve", params={"q": "/"}).json()
    assert r["found"] is False and r["suggestions"][0] == "/start"
    r = client.get("/api/v1/commands/resolve", params={"q": "/kund"}).json()
    assert r["suggestions"] == ["/kundali"]


def test_questions_go_to_the_chat_with_a_section_hint(client):
    r = client.get("/api/v1/commands/resolve", params={"q": "meri shaadi kab hogi"}).json()
    assert r["found"] is False and r["ask_chat"] is True and r["suggestions"] == ["/milan"]
    r = client.get("/api/v1/commands/resolve", params={"q": "मेरी नौकरी कब लगेगी?"}).json()
    assert r["ask_chat"] is True
