"""The download-rights gate. Default answer: no automatic download.

A result is ``eligible`` only when the catalogue record carries explicit evidence of public domain,
CC0, a Creative Commons licence this deployment accepts, or an Open Government Licence. Access
wording ("free", "preview", "full view", "open access", "borrow") is never a licence. A restrictive
statement wins over any open-sounding one.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass

from services import safe_fetch

ELIGIBLE, REVIEW, NOT_AVAILABLE, RESTRICTED = "eligible", "review_required", "not_available", "restricted"
STATES = (ELIGIBLE, REVIEW, NOT_AVAILABLE, RESTRICTED)

# Internet Archive licence fields are typed by whoever uploaded the item, so on their own they do
# not prove anything. An IA item also needs a stated publication year up to this one (US public
# domain by age; the owner still has to consider the law where they live).
IA_PUBLIC_DOMAIN_YEAR = 1929

# Hosts a provider's files may be downloaded from (every redirect hop is checked too). DOAB is not
# here: OAPEN and publisher sites put files behind a "not a bot" check, which is never worked around;
# the owner saves such a file in a browser and attaches it.
DOWNLOAD_HOSTS: dict[str, frozenset[str]] = {
    "internet_archive": frozenset({"archive.org"}),
    "google_books": frozenset({"books.google.com", "books.googleusercontent.com"}),
}

_RESTRICTIVE = ("all rights reserved", "in copyright", "in-copyright", "copyrighted", "not public domain",
                "not in the public domain", "non-public domain", "restricted use", "rights reserved",
                "no reuse", "not licensed", "no licence granted", "no license granted", "permission required")
_UNCERTAIN = ("no known copyright", "copyright status unknown", "copyright undetermined", "possibly in copyright",
              "may be in copyright", "rights unknown", "unknown rights")
_PUBLIC_DOMAIN = ("public domain", "public-domain", "publicdomain/mark/", "publicdomain/zero/", "cc0", "cc zero",
                  "not_in_copyright")
_ACCESS_ONLY = ("open access", "free ebook", "free e-book", "full view", "preview", "borrow", "lend", "free to read",
                "available online", "free")
_CC_URL = re.compile(r"creativecommons\.org/licenses/((?:by)(?:-(?:nc|sa|nd)){0,2})/(\d(?:\.\d)?)", re.I)
_CC_TEXT = re.compile(r"\bcc[\s_-]*by((?:[\s_-]*(?:nc|sa|nd)){0,2})(?:[\s_-]*(\d\.\d))?\b", re.I)
_OGL = re.compile(r"open government licen[cs]e", re.I)


@dataclass(frozen=True)
class Decision:
    state: str
    licence_name: str | None
    licence_url: str | None
    reason: str

    @property
    def eligible(self) -> bool:
        return self.state == ELIGIBLE


def _text(*values: object) -> str:
    parts: list[str] = []
    for v in values:
        if v is None:
            continue
        if isinstance(v, (list, tuple, set)):
            parts.append(_text(*v))
        else:
            parts.append(str(v))
    raw = html.unescape(" | ".join(p for p in parts if p and p.strip()))
    return re.sub(r"\s+", " ", raw).strip()


def _cc(code: str, version: str | None, allow_nc: bool, allow_nd: bool, how: str) -> Decision:
    code = code.lower().strip("-")
    name = "CC " + code.upper() + (f" {version}" if version else "")
    url = f"https://creativecommons.org/licenses/{code}/{version}/" if version else None
    if "nd" in code.split("-") and not allow_nd:
        return Decision(REVIEW, name, url, "A no-derivatives licence; switch on 'allow CC no-derivatives books' in "
                                          "Setup if you keep the copy for your own study and share no changed version")
    if "nc" in code.split("-") and not allow_nc:
        return Decision(REVIEW, name, url, "A non-commercial licence; switch on 'allow CC non-commercial books' "
                                          "in Setup if your use is non-commercial")
    return Decision(ELIGIBLE, name, url, f"Explicit Creative Commons licence ({how})")


def evaluate(*values: object, allow_nc: bool = False, allow_nd: bool = False) -> Decision:
    """Decide from rights text/URLs the catalogue supplied. Never guesses."""
    text = _text(*values)
    low = text.casefold()
    if not text:
        return Decision(REVIEW, None, None, "The catalogue gives no rights statement")
    if any(m in low for m in _RESTRICTIVE):
        return Decision(RESTRICTED, None, None, "The catalogue states the book is in copyright or restricted")
    if any(m in low for m in _UNCERTAIN):
        return Decision(REVIEW, None, None, "The catalogue says the copyright status is unknown")
    if any(m in low for m in _PUBLIC_DOMAIN):
        is_cc0 = "publicdomain/zero/" in low or "cc0" in low or "cc zero" in low
        return Decision(ELIGIBLE, "CC0" if is_cc0 else "Public domain",
                        "https://creativecommons.org/publicdomain/zero/1.0/" if is_cc0 else
                        ("https://creativecommons.org/publicdomain/mark/1.0/" if "publicdomain/mark/" in low else None),
                        "Explicit public-domain or CC0 statement in the catalogue record")
    m = _CC_URL.search(text)
    if m:
        return _cc(m.group(1), m.group(2), allow_nc, allow_nd, "licence URL")
    m = _CC_TEXT.search(text)
    if m:
        code = "by" + re.sub(r"[\s_]+", "-", (m.group(1) or "").lower()).replace("--", "-")
        code = "-".join(p for p in code.split("-") if p)
        return _cc(code, m.group(2), allow_nc, allow_nd, "licence name")
    if _OGL.search(text):
        return Decision(ELIGIBLE, "Open Government Licence", None, "Explicit Open Government Licence statement")
    if any(m in low for m in _ACCESS_ONLY):
        return Decision(REVIEW, None, None, "Access wording (free, open access, preview or borrow) is not a licence")
    return Decision(REVIEW, None, None, "The rights statement is not one this app can accept automatically")


def year_of(value: object) -> int | None:
    m = re.search(r"(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)", str(value or ""))
    return int(m.group(1)) if m else None


def safe_download_url(url: str | None, provider: str) -> str | None:
    """The https URL to fetch, if it is on the provider's allow-list; otherwise None.
    Google Books advertises http links on its own host; those are upgraded to https."""
    if not url:
        return None
    try:
        target = safe_fetch.parse_url(url)
    except safe_fetch.FetchError:
        return None
    hosts = DOWNLOAD_HOSTS.get(provider, frozenset())
    if not safe_fetch.host_allowed(target.host, hosts):
        return None
    if target.scheme == "http" and provider != "google_books":
        return None
    return f"https://{target.host}{target.path}"
