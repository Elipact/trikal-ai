"""List the literal user-visible strings of apps/web/index.html.

Used by tests/test_i18n.py to check that apps/web/i18n.json covers the page. It finds static
text, translatable attributes and JavaScript string literals that look like prose. Strings built
at run time from data are not literals and are outside its reach.

    python scripts/i18n_extract.py            # prints strings missing from i18n.json
"""
import json
import pathlib
import re
import sys
from html.parser import HTMLParser

WEB = pathlib.Path(__file__).resolve().parents[1] / "apps" / "web"


def unescape(raw: str) -> str:
    """A JavaScript double-quoted literal's body -> the string shown at run time."""
    try:
        return json.loads('"' + raw + '"')
    except ValueError:
        return raw


def extract(src: str) -> list[str]:
    found = {}
    head, _, rest = src.partition("<script>")
    js = rest.rpartition("</script>")[0]

    found = {}


    class P(HTMLParser):
        skip = 0

        def handle_starttag(self, tag, attrs):
            if tag in ("style", "script"):
                self.skip += 1
            for k, v in attrs:
                if k in ("placeholder", "title", "aria-label") and v:
                    found.setdefault(v.strip(), "html")

        def handle_endtag(self, tag):
            if tag in ("style", "script"):
                self.skip -= 1

        def handle_data(self, data):
            if not self.skip and data.strip():
                found.setdefault(" ".join(data.split()), "html")


    P().feed(head)

    for m in re.finditer(r'"((?:[^"\\\n]|\\.)*)"', js):
        s = m.group(1)
        if not re.search(r"[A-Za-z]{3}", s) and not (s != s.strip() and re.search(r"[A-Za-z]{2}", s)):
            continue
        before = js[max(0, m.start() - 40):m.start()]
        if re.search(r"(?<![\w$.])(class|className|type|style|id|htmlFor|role|name|method|value|data-\w+|autocomplete|inputMode|rel|target|href|viewBox|fill|stroke|d|points|xmlns)\s*:\s*$", before):
            continue
        if re.search(r'(\$|getElementById|querySelector(All)?|addEventListener|createElement(NS)?|setAttribute|getAttribute|api|fetch|get|post|del|put|classList\.\w+|closest|matches|startsWith|endsWith|includes|split|join|localStorage\.\w+)\(\s*$', before) and " " not in s.strip():
            continue
        if s.startswith(("/", "#", "http", "application/", "Content-", "tab-", "tabbtn-")) or re.match(r"^\.[\w-]+$", s):
            continue
        if " " not in s.strip() and s == s.strip() and not re.match(r"^[A-Z][a-z]", s.strip()):
            continue
        found.setdefault(unescape(s), "js")
    return sorted(found)


def missing() -> list[str]:
    d = json.loads((WEB / "i18n.json").read_text(encoding="utf-8"))
    known = set(d["strings"]) | set(d["_skip"])
    return [s for s in extract((WEB / "index.html").read_text(encoding="utf-8")) if s not in known]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for s in missing():
        print(json.dumps(s, ensure_ascii=False))
