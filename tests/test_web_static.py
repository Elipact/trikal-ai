"""Static checks on the single web page: structure a keyboard or screen-reader user depends on.

These read the HTML as text. They do not replace testing with a real screen reader, which has
not been done.
"""
import html.parser
import pathlib
import re

PAGE = (pathlib.Path(__file__).resolve().parents[1] / "apps" / "web" / "index.html").read_text(encoding="utf-8")
MARKUP = PAGE.split("<script>")[0]


class Collector(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements, self.stack = [], []

    def handle_starttag(self, tag, attrs):
        el = {"tag": tag, "attrs": dict(attrs), "inside_label": "label" in self.stack}
        self.elements.append(el)
        if tag not in ("input", "br", "meta", "link", "img", "hr"):
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.stack:
            while self.stack and self.stack.pop() != tag:
                pass


def parsed():
    c = Collector()
    c.feed(MARKUP)
    return c.elements


def test_ids_are_unique():
    ids = [e["attrs"]["id"] for e in parsed() if "id" in e["attrs"]]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    assert not dupes, dupes


def test_every_form_control_has_a_label():
    els = parsed()
    labelled = {e["attrs"].get("for") for e in els if e["tag"] == "label"}
    missing = []
    for e in els:
        if e["tag"] in ("input", "select", "textarea") and e["attrs"].get("type") != "hidden":
            a = e["attrs"]
            if not (a.get("id") in labelled or e["inside_label"] or a.get("aria-label") or a.get("aria-labelledby")):
                missing.append(a.get("id") or str(a))
    assert not missing, missing


def test_tabs_follow_the_tab_pattern():
    els = parsed()
    tabs = [e["attrs"] for e in els if e["attrs"].get("role") == "tab"]
    panels = {e["attrs"]["id"]: e["attrs"] for e in els if e["attrs"].get("role") == "tabpanel"}
    assert len(tabs) == 19 and len(panels) == 19
    assert [t["aria-selected"] for t in tabs].count("true") == 1
    for t in tabs:
        panel = panels[t["aria-controls"]]
        assert panel["aria-labelledby"] == t["id"]
        assert t["tabindex"] == ("0" if t["aria-selected"] == "true" else "-1")     # roving tabindex
    assert any(e["attrs"].get("role") == "tablist" and e["attrs"].get("aria-label") for e in els)
    for key in ("ArrowRight", "ArrowLeft", "Home", "End"):
        assert key in PAGE                                                          # keyboard handler present


def test_page_basics():
    assert '<html lang="hi-Latn">' in PAGE                    # Hinglish: Hindi in Latin script
    assert '<meta name="viewport"' in PAGE and "<title>TRIKAL AI</title>" in PAGE
    assert 'class="skip" href="#content"' in PAGE and 'id="content"' in PAGE
    assert ":focus-visible" in PAGE
    alerts = re.findall(r'class="err"[^>]*>', MARKUP)
    assert alerts and all('role="alert"' in a for a in alerts)
    assert all('role="status"' in a for a in re.findall(r'class="ok"[^>]*>', MARKUP))


def test_no_inline_event_handlers_or_external_resources():
    assert not re.search(r"<[^>]+\son\w+\s*=", MARKUP)
    # Nothing is loaded from elsewhere: no external src=, and no <link href=> to another site.
    assert not re.search(r'src\s*=\s*["\']https?://', PAGE)
    assert not re.search(r'<link[^>]+href\s*=\s*["\']https?://', PAGE)
    # Plain <a> links are allowed only to the published source code (AGPL section 13), opened safely.
    for tag in re.findall(r'<a\s[^>]*href\s*=\s*["\']https?://[^>]*>', PAGE):
        assert "https://github.com/Elipact/trikal-ai" in tag and 'rel="noopener noreferrer"' in tag, tag
    assert "innerHTML" not in PAGE and "eval(" not in PAGE and "document.write" not in PAGE


def _luminance(hex_colour: str) -> float:
    def channel(v: int) -> float:
        c = v / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_text_colours_meet_wcag_aa_contrast_in_both_themes():
    light = dict(re.findall(r"--([\w-]+):(#[0-9a-fA-F]{6})", PAGE.split("@media (prefers-color-scheme: dark)")[0]))
    dark = dict(re.findall(r"--([\w-]+):(#[0-9a-fA-F]{6})", PAGE.split("@media (prefers-color-scheme: dark)")[1].split("}")[0]))
    for theme in (light, dark):
        for fg in ("ink", "muted", "accent", "err", "good"):
            for bg in ("bg", "card"):
                assert _contrast(theme[fg], theme[bg]) >= 4.5, (fg, bg, theme[fg], theme[bg])
        assert _contrast(theme["warn-ink"], theme["warn-bg"]) >= 4.5
        assert _contrast(theme["accent-ink"], theme["accent"]) >= 4.5              # text on primary buttons
