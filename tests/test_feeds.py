"""RSS and Atom feeds: one section per item, HTML in summaries reduced to text, links recorded but not fetched,
plain XML that is not a feed still read as text, entity declarations refused, feed URLs accepted by the fetcher."""
import pytest

from core.errors import ApiError
from services import knowledge as K
from services import safe_fetch

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel><title>Jyotish Notes</title><description>Weekly notes</description>
<item><title>Shani enters Meena</title><link>https://example.org/shani</link>
<pubDate>Sat, 29 Mar 2025 00:00:00 GMT</pubDate>
<description>&lt;p&gt;Saturn &lt;b&gt;changes&lt;/b&gt; sign.&lt;/p&gt;&lt;script&gt;bad()&lt;/script&gt;</description></item>
<item><title>Guru in Mithuna</title><content:encoded><![CDATA[<p>Full text about Jupiter.</p>]]></content:encoded>
<description>short</description></item>
</channel></rss>"""

ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><title>Atom feed</title>
<entry><title>Rahu Ketu axis</title><link href="https://example.org/rahu"/><updated>2026-01-02T00:00:00Z</updated>
<summary>Nodes move backwards.</summary></entry></feed>"""

RDF = b"""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/"
 xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><title>RDF feed</title></channel>
<item><title>Panchang today</title><link>https://example.org/p</link><dc:date>2026-02-03</dc:date>
<description>Tithi and nakshatra.</description></item></rdf:RDF>"""


def test_rss_items_with_html_reduced_and_content_preferred():
    out = dict(K.extract("notes.rss", RSS))
    assert out["feed"] == "Jyotish Notes\nWeekly notes"
    first = out["item 1: Shani enters Meena"]
    assert "Saturn changes sign." in first and "bad()" not in first and "<b>" not in first
    assert "Link: https://example.org/shani" in first and "29 Mar 2025" in first
    assert out["item 2: Guru in Mithuna"].endswith("Full text about Jupiter.")   # content:encoded over description


def test_atom_and_rdf():
    atom = dict(K.extract("a.atom", ATOM))
    assert atom["item 1: Rahu Ketu axis"] == "Rahu Ketu axis\n2026-01-02T00:00:00Z\nLink: https://example.org/rahu\nNodes move backwards."
    rdf = dict(K.extract("feed.xml", RDF))                    # .xml that is a feed is read as a feed
    assert "Tithi and nakshatra." in rdf["item 1: Panchang today"] and "2026-02-03" in rdf["item 1: Panchang today"]


def test_plain_xml_stays_plain_text():
    assert K.extract("data.xml", b"<grahas><g>Surya</g></grahas>") == [("text", "<grahas><g>Surya</g></grahas>")]


@pytest.mark.parametrize("data,code", [
    (b'<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY x "y">]><rss><channel><item><title>&x;</title></item></channel></rss>', "corrupt"),
    (b"<rss><channel><title>Empty</title></channel></rss>", "no_text"),
    (b"<html><body>not a feed</body></html>", "content_mismatch"),
])
def test_bad_feeds(data, code):
    with pytest.raises(ApiError) as e:
        K.extract("x.rss", data)
    assert e.value.code == code


def test_feed_limit(monkeypatch):
    monkeypatch.setattr(K, "MAX_FEED_ITEMS", 1)
    with pytest.raises(ApiError) as e:
        K.extract("notes.rss", RSS)
    assert e.value.code == "too_large"


def test_fetcher_accepts_feed_types():
    for ct, suffix in {"application/rss+xml": ".rss", "application/atom+xml": ".atom", "text/xml": ".xml"}.items():
        assert safe_fetch.ALLOWED_TYPES[ct] == suffix
    assert ".rss" in K.SUPPORTED and ".atom" in K.SUPPORTED
