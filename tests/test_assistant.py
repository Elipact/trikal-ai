"""Chat assistant. No request reaches Anthropic: the provider gets a scripted fake client. Checks that tools run
on the app's own engines, that gates (policy, purpose, budget, persona consent) hold, that changes wait for the
owner's confirmation, and that history replays correctly."""
import copy
import json
from types import SimpleNamespace as NS

import pytest

from services import ai_gateway as G
from services import ai_providers as P
from services import assistant as A

DELHI_BIRTH = {"birth_date": "1990-05-15", "birth_time": "10:30", "place": "Delhi"}


class Script:
    """Returns the scripted responses in order and records every request."""

    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def create(self, **kw):
        self.calls.append(copy.deepcopy(kw))        # the caller keeps appending to the same list
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def stream(self, **kw):
        """Like the SDK's stream helper: a context manager with `text_stream` and `get_final_message()`.
        A response whose text contains "|" is streamed in those pieces; an exception is raised mid-stream
        after the first piece when the scripted item is ("partial", exc)."""
        self.calls.append(copy.deepcopy(kw))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        broken = None
        if isinstance(r, tuple):
            r, broken = r

        class _S:
            def __enter__(s):
                return s

            def __exit__(s, *a):
                return False

            @property
            def text_stream(s):
                for b in r.content:
                    if b.type == "text":
                        for i, piece in enumerate(b.text.split("|")):
                            yield piece
                            if broken is not None and i == 0:
                                raise broken

            def get_final_message(s):
                for b in r.content:
                    if b.type == "text":
                        b.text = b.text.replace("|", "")
                return r
        return _S()


def usage(i=2000, o=300):
    return NS(input_tokens=i, output_tokens=o, iterations=None, cache_read_input_tokens=0,
              cache_creation_input_tokens=0)


def text(t):
    return NS(content=[NS(type="thinking", thinking="", signature="s"), NS(type="text", text=t)],
              stop_reason="end_turn", model="claude-opus-5-5", usage=usage(), stop_details=None)


def tools(*calls):
    blocks = [NS(type="tool_use", id=f"tu{i}", name=n, input=inp) for i, (n, inp) in enumerate(calls)]
    return NS(content=[NS(type="text", text="Dekhta hoon."), *blocks], stop_reason="tool_use",
              model="claude-opus-5-5", usage=usage(), stop_details=None)


@pytest.fixture()
def fake(monkeypatch):
    def install(*responses):
        s = Script(responses)
        monkeypatch.setitem(G.PROVIDERS, "claude", P.ClaudeProvider(client=NS(beta=NS(messages=s))))
        return s
    return install


def allow(client, budget=5.0, purposes=("assistant_chat",)):
    r = client.put("/api/v1/ai/policy", json={"allow_automated": True, "allowed_purposes": list(purposes),
                                              "monthly_budget": budget, "currency": "USD"})
    assert r.status_code == 200, r.text


def new_chat(client, **kw):
    r = client.post("/api/v1/assistant/chats", json=kw)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def say(client, cid, t):
    return client.post(f"/api/v1/assistant/chats/{cid}/messages", json={"text": t})


def tool_result(call, i=0):
    msgs = call["messages"]
    return next(b for b in msgs[-1]["content"] if b["type"] == "tool_result")


def test_without_ai_the_chat_answers_in_simple_mode_and_sends_nothing(client, fake):
    s = fake(text("x"))
    st = client.get("/api/v1/assistant/status").json()
    assert st["ready"] is False and st["mode"] == "simple" and any("assistant_chat" in m for m in st["missing"])
    hi = client.get("/api/v1/assistant/status", params={"lang": "hi"}).json()
    assert any("सेटअप" in m for m in hi["missing"])
    cid = new_chat(client, language="hinglish")
    r = say(client, cid, "Meri kundali batao 15 May 1990 subah 10:30 Patna")
    assert r.status_code == 200, r.text
    chat = r.json()
    assert chat["mode"] == "simple" and chat["cost_of_this_message"] == 0
    reply = chat["messages"][-1]
    assert "Lagna:" in reply["display_text"] and "Saral mode" in reply["display_text"]
    assert reply["tool_log"][0]["tool"] == "birth_chart"
    assert s.calls == []                                  # nothing went to the provider
    allow(client, purposes=("chart_explanation",))        # another purpose is not enough
    assert say(client, cid, "namaste").json()["mode"] == "simple"
    allow(client)
    assert client.get("/api/v1/assistant/status").json()["ready"] is True


@pytest.mark.parametrize("message, lang, must", [
    ("15/05/1990 shaam 6:15 Darbhanga", "hinglish", ["Lagna:", "Chandra rashi"]),
    ("मेरी कुंडली 15 मई 1990 सुबह 10:30 पटना", "hi", ["लग्न:", "चंद्र राशि"]),
    ("kundali 15 May 1990", "en", ["birth time", "birth place"]),
    ("Panchang Patna 2026-12-12", "en", ["Panchang for Patna", "Tithi: Shukla Tritiya"]),
    ("ank: Ravi Kumar, 15 May 1990", "hinglish", ["Moolank 6", "Bhagyank 3", "Naamank 6"]),
    ("ghar ka vastu", "hinglish", ["/vastu"]),
])
def test_simple_mode_answers(client, message, lang, must):
    cid = new_chat(client, language=lang)
    reply = say(client, cid, message).json()["messages"][-1]["display_text"]
    for m in must:
        assert m in reply, reply


def test_simple_mode_turns_are_not_replayed_to_the_model(client, fake):
    cid = new_chat(client)
    say(client, cid, "Panchang Patna")
    allow(client)
    s = fake(text("Haan."))
    say(client, cid, "namaste")
    replay = s.calls[0]["messages"]
    assert len(replay) == 1 and replay[0]["role"] == "user" and "namaste" in replay[0]["content"]


def test_chart_question_runs_the_engine_and_answers(client, fake):
    allow(client)
    s = fake(tools(("birth_chart", {"who": {"birth": DELHI_BIRTH}})), text("Aapka Lagna Karka hai."))
    cid = new_chat(client, language="hinglish")
    r = say(client, cid, "Meri kundali batao: 15 May 1990, 10:30 subah, Delhi")
    assert r.status_code == 200, r.text
    chat = r.json()
    assert [m["role"] for m in chat["messages"]] == ["user", "assistant"]
    last = chat["messages"][-1]
    assert last["display_text"] == "Aapka Lagna Karka hai."
    assert last["tool_log"][0]["tool"] == "birth_chart" and last["tool_log"][0]["ok"]
    assert chat["cost_of_this_message"] > 0
    # the second request carried the engine's result back to the model
    res = tool_result(s.calls[1])
    assert '"lagna"' in res["content"] and "Karka" in res["content"] and not res.get("is_error")
    # the request used the stated model, tools and system prompt; the app note carries today's date
    first = s.calls[0]
    assert first["model"] == "claude-opus-5-5" and first["tools"] == A.TOOLS and "never compute" in first["system"].lower()
    assert "today is" in first["messages"][-1]["content"]
    # the spend is in the shared ledger
    assert client.get("/api/v1/ai/status").json()["spent_this_month"] > 0


def test_history_replays_with_tool_turns_and_title(client, fake):
    allow(client)
    s = fake(tools(("find_place", {"query": "Patna"})), text("Patna mil gaya."), text("Theek hai."))
    cid = new_chat(client)
    say(client, cid, "Patna kahan hai")
    say(client, cid, "dhanyavaad")
    replay = s.calls[2]["messages"]
    assert [m["role"] for m in replay] == ["user", "assistant", "user", "assistant", "user"]
    assert any(b.get("type") == "tool_use" for b in replay[1]["content"])
    assert client.get("/api/v1/assistant/chats").json()[0]["title"] == "Patna kahan hai"


def test_persona_details_need_external_providers_consent(client, fake):
    allow(client)
    pid = client.post("/api/v1/personas", json={"alias": "Kalpanik", "consent_store_profile": True, "birth": {
        "birth_date": "1990-05-15", "birth_time": "10:30:00", "timezone": "Asia/Kolkata",
        "latitude": 28.6, "longitude": 77.2}}).json()["id"]
    s = fake(tools(("birth_chart", {"who": {"persona_id": pid}})), text("Sahmati chahiye."))
    cid = new_chat(client, persona_id=pid)
    chat = say(client, cid, "iski kundali").json()
    res = tool_result(s.calls[1])
    assert res["is_error"] and "consent_required" in res["content"] and "10:30" not in res["content"]
    assert chat["messages"][-1]["tool_log"][0]["ok"] is False
    # with consent the persona's stored birth details are used
    assert client.post(f"/api/v1/personas/{pid}/consents", json={"purpose": "external_providers"}).status_code == 201
    s = fake(tools(("birth_chart", {"who": {"persona_id": pid}})), text("Lagna Karka."))
    say(client, cid, "ab batao")
    res = tool_result(s.calls[1])
    assert not res.get("is_error") and "Karka" in res["content"]
    assert "Kalpanik" in s.calls[0]["messages"][-1]["content"]     # the chosen persona is named to the model


def test_changes_wait_for_confirmation(client, fake):
    allow(client)
    pid = client.post("/api/v1/personas", json={"alias": "Kalpanik", "consent_store_profile": True}).json()["id"]
    s = fake(tools(("propose_persona_change", {"kind": "add_event", "persona_id": pid, "summary": "Naukri shuru 2015-07-01",
                    "data": {"title": "Pehli naukri", "domain": "career", "date_start": "2015-07-01"}})),
             text("Confirm dabaiye."))
    cid = new_chat(client)
    chat = say(client, cid, "2015 July 1 ko meri pehli naukri lagi, ise jod do").json()
    prop = chat["proposals"][0]
    assert prop["status"] == "pending"
    assert client.get(f"/api/v1/personas/{pid}/events").json() == []      # nothing changed yet
    r = client.post(f"/api/v1/assistant/proposals/{prop['id']}/confirm")
    assert r.status_code == 200 and r.json()["status"] == "done"
    events = client.get(f"/api/v1/personas/{pid}/events").json()
    assert [e["title"] for e in events] == ["Pehli naukri"]
    assert client.post(f"/api/v1/assistant/proposals/{prop['id']}/confirm").status_code == 409


def test_new_persona_proposal_and_reject(client, fake):
    allow(client)
    fake(tools(("propose_persona_change", {"kind": "create_persona", "summary": "Naya persona Ravi",
                                           "data": {"alias": "Ravi", "birth": DELHI_BIRTH}}),
               ("propose_persona_change", {"kind": "create_persona", "summary": "Doosra", "data": {"alias": "X"}})),
         text("Confirm karein."))
    cid = new_chat(client)
    props = say(client, cid, "Ravi ka profile banao").json()["proposals"]
    assert client.post(f"/api/v1/assistant/proposals/{props[1]['id']}/reject").json()["status"] == "rejected"
    done = client.post(f"/api/v1/assistant/proposals/{props[0]['id']}/confirm").json()
    assert done["status"] == "done"
    ps = client.get("/api/v1/personas").json()
    assert [p["alias"] for p in ps] == ["Ravi"]
    latest = client.get(f"/api/v1/personas/{ps[0]['id']}").json()["versions"][-1]
    assert '"latitude"' in str(latest) or "latitude" in str(latest)


def test_bad_tool_input_is_reported_to_the_model_not_crashing(client, fake):
    allow(client)
    s = fake(tools(("birth_chart", {"who": {"birth": {"birth_date": "1990-05-15", "birth_time": "10:30"}}}),
                   ("panchang", {"date": "kal"}), ("no_such_tool", {})), text("Jagah batayein."))
    cid = new_chat(client)
    chat = say(client, cid, "kundali").json()
    results = [b for b in s.calls[1]["messages"][-1]["content"] if b["type"] == "tool_result"]
    assert len(results) == 3 and all(r["is_error"] for r in results)
    assert "place" in results[0]["content"].lower()
    assert chat["messages"][-1]["display_text"] == "Jagah batayein."


def test_budget_and_provider_errors_become_notes(client, fake):
    allow(client, budget=0.05)        # less than one step's worst-case estimate
    fake(text("never sent"))
    cid = new_chat(client)
    chat = say(client, cid, "namaste").json()
    assert chat["messages"][-1]["display_text"].startswith("⚠️ Monthly AI budget reached")
    allow(client)
    s = fake(RuntimeError("network down"), text("Haan."))
    chat = say(client, cid, "phir se").json()
    assert "could not be reached" in chat["messages"][-1]["display_text"]
    say(client, cid, "ek aur baar")
    replay = s.calls[-1]["messages"]
    assert all(isinstance(m["content"], (str, list)) for m in replay)        # app notes are never replayed
    assert not any("could not be reached" in str(m["content"]) for m in replay)


def test_tools_cover_the_main_engines(client):
    """Each tool returns real engine output for fictional input (no model involved)."""
    import sqlite3
    from core import db
    conn = db.connect(client.app.state.settings.db_path)
    try:
        owner = db.local_owner_id(conn)
        chat = A.create_chat(conn, owner)
        who = {"birth": DELHI_BIRTH}
        run = lambda n, i: A.run_tool(conn, owner, chat, n, i, client.app.state.settings)[0]  # noqa: E731
        assert run("birth_chart", {"who": who})["lagna"]["rashi"]
        assert "yogas" in run("chart_analysis", {"who": who})
        d = run("dasha_timeline", {"who": who, "from_date": "2026-01-01", "to_date": "2027-12-31"})
        assert d["periods"] and d["periods"][0]["antardashas"]
        assert "saturn_now" in run("transits", {"who": who, "date": "2026-12-12"})
        assert run("panchang", {"date": "2026-12-12", "place": "Patna"})["tithi"]
        m = run("kundali_matching", {"bride": who, "groom": {"birth": {**DELHI_BIRTH, "birth_date": "1988-02-01"}}})
        assert 0 <= m["total"] <= 36
        assert run("numerology", {"name": "Ravi Kumar", "birth_date": "1990-05-15"})["birth"]
        assert run("open_app_section", {"command": "vastu"})["command"] == "/vastu"
        assert run("search_library", {"query": "saturn"})["passages"] == []
        assert run("list_personas", {})["personas"] == []
    finally:
        conn.close()
    assert isinstance(sqlite3, object)


def events(client, cid, t):
    """POST to the streaming route and parse the server-sent events."""
    r = client.post(f"/api/v1/assistant/chats/{cid}/messages/stream", json={"text": t})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/event-stream")
    out = []
    for frame in r.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in frame.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_streaming_sends_text_pieces_then_tools_then_the_stored_chat(client, fake):
    allow(client)
    s = fake(tools(("birth_chart", {"who": {"birth": DELHI_BIRTH}})), text("Aapka |Lagna |Karka hai."))
    cid = new_chat(client)
    evs = events(client, cid, "Meri kundali: 15 May 1990, 10:30, Delhi")
    kinds = [k for k, _ in evs]
    assert kinds[-1] == "done" and "tool" in kinds
    assert kinds.index("tool") < len(kinds) - 1
    pieces = [d["delta"] for k, d in evs if k == "text"]
    assert pieces[-3:] == ["Aapka ", "Lagna ", "Karka hai."]       # the answer arrived in pieces
    tool = next(d for k, d in evs if k == "tool")
    assert tool["tool"] == "birth_chart" and tool["ok"]
    chat = evs[-1][1]["chat"]
    assert chat["messages"][-1]["display_text"] == "Aapka Lagna Karka hai."
    assert chat["cost_of_this_message"] > 0
    assert len(s.calls) == 2 and s.calls[0]["fallbacks"] == "default"
    # the stored chat is the same one the plain route returns
    assert client.get(f"/api/v1/assistant/chats/{cid}").json()["messages"][-1]["display_text"] == "Aapka Lagna Karka hai."


def test_streaming_failure_mid_answer_becomes_a_note_not_an_answer(client, fake):
    allow(client)
    fake(("partial", RuntimeError("connection reset")), text("x"))
    cid = new_chat(client)
    evs = events(client, cid, "namaste")
    assert evs[-1][0] == "done"
    last = evs[-1][1]["chat"]["messages"][-1]
    assert "could not be reached" in last["display_text"]       # the half-streamed text was not stored


def test_streaming_checks_before_it_starts_and_works_in_simple_mode(client, fake):
    r = client.post("/api/v1/assistant/chats/nope/messages/stream", json={"text": "hi"})
    assert r.status_code == 404
    s = fake(text("never"))
    cid = new_chat(client)
    r = client.post(f"/api/v1/assistant/chats/{cid}/messages/stream", json={"text": "   "})
    assert r.status_code == 422
    evs = events(client, cid, "Mera moolank batao 15/05/1990")
    assert [k for k, _ in evs] == ["done"] and evs[0][1]["chat"]["mode"] == "simple"
    assert s.calls == []
