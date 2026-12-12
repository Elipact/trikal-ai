"""The owner's book list: import, statuses, links to library sources, edits, owner scoping.
All titles and texts are invented."""
import json
import pathlib

import pytest

from core import db
from core.errors import ApiError
from services import book_list

ITEMS = [
    {"category": "1. Fictional Jyotish", "title": "The Invented Hora", "status": "stand_in",
     "note": "An 1885 translation stands in for the modern edition.", "sources": ["Invented Hora of"]},
    {"category": "1. Fictional Jyotish", "title": "A Modern Guide", "status": "to_buy", "buy_from": "Fictional Press"},
    {"category": "2. Fictional Vedas", "title": "The Invented Veda", "status": "in_library", "sources": ["Invented Veda, Vol."]},
    {"category": "2. Fictional Vedas", "title": "A Lost Text", "status": "not_found"},
    {"category": "2. Fictional Vedas", "title": "A Doubtful Scan", "status": "unclear", "note": "Editor's death year unknown."},
]


def upload(client, title: str, text: str) -> str:
    return client.post("/api/v1/sources", files={"file": (title[:8] + ".txt", text.encode())}, data={"title": title}).json()["id"]


@pytest.fixture()
def lib(client):
    return {"hora": upload(client, "Invented Hora of the Fictional Sage (1885)", "Invented passage about the hora."),
            "veda1": upload(client, "Invented Veda, Vol. 1", "Invented hymn one."),
            "veda2": upload(client, "Invented Veda, Vol. 2", "Invented hymn two."),
            "other": upload(client, "An Unrelated Invented Book", "Invented passage three.")}


def by_title(client) -> dict:
    return {i["title"]: i for c in client.get("/api/v1/book-list").json()["categories"] for i in c["items"]}


def test_import_groups_counts_and_links_by_title(client, lib):
    assert client.get("/api/v1/book-list").json()["titles"] == 0
    r = client.post("/api/v1/book-list/import", json={"items": ITEMS}).json()
    assert r == {"added": 5, "updated": 0, "removed": 0, "links": 3, "titles": 5}
    out = client.get("/api/v1/book-list").json()
    assert [c["name"] for c in out["categories"]] == ["1. Fictional Jyotish", "2. Fictional Vedas"]
    assert out["totals"] == {"in_library": 1, "stand_in": 1, "available": 0, "to_buy": 1, "unclear": 1, "not_found": 1}
    assert out["categories"][1]["counts"]["in_library"] == 1 and [i["title"] for i in out["categories"][1]["items"]] == \
        ["The Invented Veda", "A Lost Text", "A Doubtful Scan"]
    items = by_title(client)
    assert [s["id"] for s in items["The Invented Hora"]["sources"]] == [lib["hora"]]
    assert {s["id"] for s in items["The Invented Veda"]["sources"]} == {lib["veda1"], lib["veda2"]}
    assert items["A Modern Guide"]["buy_from"] == "Fictional Press" and items["A Modern Guide"]["sources"] == []
    # Importing again updates in place; `replace` drops titles that are no longer listed.
    changed = [dict(ITEMS[0], note="Updated note."), ITEMS[1]]
    r = client.post("/api/v1/book-list/import", json={"items": changed}).json()
    assert (r["added"], r["updated"], r["removed"], r["titles"]) == (0, 2, 0, 5)
    assert by_title(client)["The Invented Hora"]["note"] == "Updated note."
    r = client.post("/api/v1/book-list/import", json={"items": changed, "replace": True}).json()
    assert r["removed"] == 3 and r["titles"] == 2


def test_a_deleted_book_no_longer_counts_as_in_the_library(client, lib):
    client.post("/api/v1/book-list/import", json={"items": ITEMS})
    client.delete(f"/api/v1/sources/{lib['hora']}")
    client.delete(f"/api/v1/sources/{lib['veda1']}")
    items = by_title(client)
    assert items["The Invented Hora"]["status"] == "available" and items["The Invented Hora"]["recorded_status"] == "stand_in"
    assert items["The Invented Veda"]["status"] == "in_library" and len(items["The Invented Veda"]["sources"]) == 1
    assert client.get("/api/v1/book-list").json()["totals"]["available"] == 1


def test_edit_link_add_and_delete(client, lib):
    client.post("/api/v1/book-list/import", json={"items": ITEMS})
    guide = by_title(client)["A Modern Guide"]
    # The owner uploads a bought copy and links it: the title becomes "in the library".
    r = client.patch(f"/api/v1/book-list/items/{guide['id']}", json={"source_ids": [lib["other"]]}).json()
    assert r["status"] == "in_library" and [s["id"] for s in r["sources"]] == [lib["other"]]
    r = client.patch(f"/api/v1/book-list/items/{guide['id']}", json={"status": "to_buy", "note": "Second thoughts.",
                                                                      "buy_from": "Another Press", "source_ids": []}).json()
    assert (r["status"], r["note"], r["buy_from"], r["sources"]) == ("to_buy", "Second thoughts.", "Another Press", [])
    assert client.patch(f"/api/v1/book-list/items/{guide['id']}", json={"status": "owned"}).status_code == 422
    assert client.patch(f"/api/v1/book-list/items/{guide['id']}", json={"source_ids": ["no-such-source"]}).status_code == 404
    assert client.patch("/api/v1/book-list/items/no-such-item", json={"note": "x"}).status_code == 404
    assert client.patch(f"/api/v1/book-list/items/{guide['id']}", json={"surprise": 1}).status_code == 422
    new = client.post("/api/v1/book-list/items", json={"category": "3. Fictional Extras", "title": "  A   New Title "})
    assert new.status_code == 201 and new.json()["title"] == "A New Title" and new.json()["status"] == "to_buy"
    assert client.post("/api/v1/book-list/items", json={"category": "3. Fictional Extras", "title": "A New Title"}).status_code == 422
    assert client.post("/api/v1/book-list/items", json={"category": "", "title": "x"}).status_code == 422
    assert client.delete(f"/api/v1/book-list/items/{new.json()['id']}").json() == {"deleted": new.json()["id"]}
    assert "A New Title" not in by_title(client) and len(client.get("/api/v1/sources").json()) == 4  # books untouched


def test_import_is_validated(client):
    bad = [[{"category": "c", "title": "t", "status": "owned"}], [{"category": "", "title": "t"}], [{"category": "c"}],
           [{"category": "c", "title": "t"}, {"category": "c", "title": "t"}], [{"category": "c", "title": "x" * 301}]]
    for items in bad:
        r = client.post("/api/v1/book-list/import", json={"items": items})
        assert r.status_code == 422, items
    assert client.get("/api/v1/book-list").json()["titles"] == 0  # a failed import changes nothing
    assert client.post("/api/v1/book-list/import", json={"items": [{"category": "c", "title": "t"}] * 1}).status_code == 200
    assert client.post("/api/v1/book-list/import", json={"items": [], "extra": True}).status_code == 422
    # Title beginnings are matched literally, not as patterns.
    client.post("/api/v1/sources", files={"file": ("p.txt", b"Invented passage.")}, data={"title": "Percent Book"})
    r = client.post("/api/v1/book-list/import", json={"items": [{"category": "c", "title": "wild", "sources": ["%", "____", "Per"]}]})
    assert r.json()["links"] == 0


def test_owner_scoping(client, lib):
    client.post("/api/v1/book-list/import", json={"items": ITEMS})
    item = by_title(client)["The Invented Hora"]
    conn = db.connect(client.app.state.settings.db_path)
    other = db.new_id()
    assert book_list.listing(conn, other)["titles"] == 0
    for fn in (lambda: book_list.update_item(conn, other, item["id"], {"note": "x"}),
               lambda: book_list.delete_item(conn, other, item["id"])):
        with pytest.raises(ApiError) as e:
            fn()
        assert e.value.status == 404
    conn.close()


def test_the_repository_list_is_well_formed():
    """docs/book_list.json is the owner's own list as loaded into the app."""
    path = pathlib.Path(__file__).resolve().parents[1] / "docs" / "book_list.json"
    if not path.exists():
        pytest.skip("no list file in this checkout")
    data = json.loads(path.read_text(encoding="utf-8"))
    seen = set()
    for item in data["items"]:
        assert item["status"] in book_list.STATUSES and item["category"] and item["title"]
        assert (item["category"], item["title"]) not in seen
        seen.add((item["category"], item["title"]))
        if item["status"] in book_list.HAVE:
            assert item.get("sources"), item["title"]  # "in the library" must name the library book
        if item["status"] == "to_buy":
            assert not item.get("sources"), item["title"]
    assert len({c for c, _ in seen}) == 17


def test_page_has_the_book_list_card():
    html = (pathlib.Path(__file__).resolve().parents[1] / "apps" / "web" / "index.html").read_text(encoding="utf-8")
    assert html.index('id="askCard"') < html.index('id="blCard"') < html.index('id="libCard"')
    js = html[html.index("// ---- The owner's book list"):html.index("// ---- Book Hunter")]
    assert "innerHTML" not in js and "/api/v1/book-list" in js and 'method:"PATCH"' in js and "aria-live" in html[html.index('id="blCard"'):html.index('id="libCard"')]


def test_shipped_book_list_is_valid_and_every_free_copy_names_a_legal_source(client):
    import json
    import pathlib
    import re
    data = json.loads((pathlib.Path(__file__).resolve().parents[1] / "docs" / "book_list.json").read_text(encoding="utf-8"))
    items = data["items"]
    assert len(items) >= 160
    seen = set()
    for it in items:
        assert it["status"] in ("in_library", "stand_in", "available", "to_buy", "unclear", "not_found"), it
        assert len(it.get("note", "")) <= 1000 and len(it.get("buy_from", "")) <= 200
        assert (it["category"], it["title"]) not in seen
        seen.add((it["category"], it["title"]))
        if it["status"] == "available":
            links = re.findall(r"https://[^\s|]+", it["note"])
            assert links and all(re.match(r"https://(archive\.org|www\.gutenberg\.org)/", u) for u in links), it["title"]
            assert "Public domain" in it["note"]
    r = client.post("/api/v1/book-list/import", json={"items": items})
    assert r.status_code == 200, r.text
    assert r.json()["added"] == len(items)
