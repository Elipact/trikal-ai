"""Phase 17: display-language dictionary for the web page (Hinglish source, English and Hindi)."""
import importlib.util
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / "apps" / "web"
spec = importlib.util.spec_from_file_location("i18n_extract", ROOT / "scripts" / "i18n_extract.py")
X = importlib.util.module_from_spec(spec)
spec.loader.exec_module(X)

D = json.loads((WEB / "i18n.json").read_text(encoding="utf-8"))
PAGE = (WEB / "index.html").read_text(encoding="utf-8")
DEVANAGARI = re.compile("[\u0900-\u097F]")


def test_every_literal_string_of_the_page_is_translated_or_deliberately_skipped():
    assert X.missing() == []


def test_no_stale_keys():
    on_page = set(X.extract(PAGE))
    stale = sorted(k for k in D["strings"] if k not in on_page)
    assert stale == []


def test_each_entry_has_hindi_and_keeps_edge_whitespace():
    assert len(D["strings"]) >= 650
    for key, value in D["strings"].items():
        assert isinstance(value, list) and len(value) == 2, key
        en, hi = value
        assert en is None or (isinstance(en, str) and en.strip()), key
        assert isinstance(hi, str) and hi.strip(), key
        for t in (en, hi):
            if t is None:
                continue
            # a translation may drop the leading space only when it begins with closing punctuation
            assert (key[0] == " ") == (t[0] == " ") or t[0] in ".,;", ("leading space", key)
            assert (key[-1] == " ") == (t[-1] == " "), ("trailing space", key)


def test_hindi_is_devanagari_for_prose():
    # Technical words (Brier, hash, JSON ...) may stay in Latin script, but a sentence must not.
    for key, (_, hi) in D["strings"].items():
        if len(key) >= 40:
            assert DEVANAGARI.search(hi), key


def test_translations_keep_numbers_and_safety_wording():
    for key, (en, hi) in D["strings"].items():
        for t in (en, hi):
            if t is not None:
                assert re.findall(r"\d+(?:\.\d+)?", t) == re.findall(r"\d+(?:\.\d+)?", key), key
    en, hi = D["strings"]["Yeh sirf ganit hai: \"agar yeh ank sach rahein to itna banega\". Koi probability ya "
                          "bhavishyavani nahi, aur kundali ka koi istemal nahi. Yeh vittiya salah nahi hai."]
    assert "not financial advice" in en and "वित्तीय सलाह नहीं" in hi


def test_dictionary_is_served_and_page_has_the_switch(client):
    r = client.get("/i18n.json")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    assert r.json()["strings"].keys() == D["strings"].keys()
    assert 'id="uiLang"' in PAGE and 'for="uiLang"' in PAGE
    for value in ("hinglish", "en", "hi"):
        assert f'<option value="{value}">' in PAGE
    # the translator never touches scripts, styles, text areas or marked data
    assert 'closest("script,style,textarea,[data-no-i18n]")' in PAGE
